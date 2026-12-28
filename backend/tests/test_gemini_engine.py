"""Gemini through Google's own program (a fake one in tests)."""
import json
import os
import sys
import threading
import time

import pytest

from app.services.claude_code import AccountRefused, ContentFilterBlocked, UsageLimitReached
from app.services.codex_engine import CodexError
from app.services.gemini_engine import MAX_MESSAGE_BYTES, GeminiEngine, google_link

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_gemini.py")


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    path.mkdir()
    return path


@pytest.fixture
def engine(tmp_path, home):
    eng = GeminiEngine(command=[sys.executable, FAKE], config_dir=str(home), workdir=str(tmp_path / "run"))
    yield eng
    eng.cancel_login()


@pytest.fixture
def signed(engine, home):
    data = home / ".gemini" / "antigravity-cli"
    data.mkdir(parents=True)
    (data / "antigravity-oauth-token").write_text("secret")
    return engine


def test_not_installed():
    eng = GeminiEngine()
    assert eng.status() == {"installed": False, "signed_in": False} and eng.is_ready() is False
    with pytest.raises(CodexError, match="Gemini program is not on this computer"):
        eng.complete("s", "u")


def test_a_signed_in_account_is_ready_whatever_its_plan(signed):
    assert signed.status() == {"installed": True, "signed_in": True} and signed.is_ready()


def test_signed_out_is_seen_without_starting_the_program(engine, home):
    assert engine.status()["signed_in"] is False
    assert not (home / "asked").exists()


def test_a_task_while_signed_out_never_starts_the_program(engine, home):
    """The real one can open Google's page by itself when it is signed out."""
    with pytest.raises(AccountRefused, match="not signed in"):
        engine.complete("s", "u")
    assert not (home / "tasks").exists()


def test_no_internet_does_not_sign_the_reader_out(signed, home):
    assert signed.is_ready()
    (home / "offline").write_text("")
    assert signed.status(force=True)["signed_in"]


def test_the_task_and_its_pictures_travel_in_the_message(signed, home):
    out = json.loads(signed.complete("RULES", "Čapek's “task”", json_mode=True, images=[b"one", b"two"]))
    assert out["prompt"].startswith("RULES\n\nČapek's “task”") and "JSON only" in out["prompt"]
    assert out["images"] == ["one", "two"] and out["model"] == "gemini-helium-low"
    assert not any("RULES" in a for a in out["args"])


def test_it_can_only_answer(signed):
    """Google's program can run commands and use a browser: a book's text must never be able to make it do so."""
    out = json.loads(signed.complete("s", "u"))
    assert set(out["settings"]["permissions"]["deny"]) == {f"{what}(*)" for what in (
        "command", "read_file", "write_file", "read_url", "execute_url", "download_url", "mcp")}
    assert out["settings"]["permissions"]["allow"] == []
    assert out["args"][out["args"].index("--agent") + 1] == "echo-helper"
    assert "tools: []" in out["agent"] and "excludeDefaultComponents: true" in out["agent"]
    assert "--dangerously-skip-permissions" not in out["args"] and "--disable-telemetry" in out["args"]
    assert out["env"] == {"AGY_CLI_DISABLE_AUTO_UPDATE": "true", "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1"}


def test_paid_extra_credits_are_never_spent(signed, home):
    settings = home / ".gemini" / "antigravity-cli" / "settings.json"
    settings.write_text('{"useG1Credits": true, "permissions": {"allow": ["command(*)"]}}')
    out = json.loads(signed.complete("s", "u"))
    assert out["settings"]["useG1Credits"] is False and out["settings"]["permissions"]["allow"] == []
    # One value the program does not know ("agentMode": "default") and it takes its own defaults for the rest.
    assert set(out["settings"]) == {"toolPermission", "historySize", "showFeedbackSurvey", "useG1Credits", "permissions"}


def test_a_question_from_the_program_is_answered_with_no(signed):
    out = json.loads(signed.complete("s", "ASK-ME"))
    assert out["permission"]["result"] == {"outcome": {"outcome": "cancelled"}}


def test_a_key_on_the_computer_is_never_used(signed, monkeypatch):
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "ANTIGRAVITY_API_KEY", "AGY_TOKEN"):
        monkeypatch.setenv(key, "secret")
    assert "secret" not in json.loads(signed.complete("s", "u"))["env"].values()


@pytest.mark.parametrize("prompt", ["u", "FAIL-OTHER"])
def test_nothing_of_the_book_stays_on_the_disk(signed, home, tmp_path, prompt):
    try:
        signed.complete("BOOK TEXT", prompt, images=[b"one"])
    except CodexError:
        pass
    left = [os.path.join(d, f) for root in (home, tmp_path / "run") for d, _s, files in os.walk(root) for f in files]
    assert not [p for p in left if "BOOK TEXT" in open(p, encoding="utf-8").read()]
    assert signed.is_ready()


def test_use_is_counted(signed):
    seen = []
    signed.on_usage = seen.append
    signed.complete("s", "u")
    assert seen == [signed.last_usage] == [{"input_tokens": 40, "cache_read_input_tokens": 60, "output_tokens": 7}]


def test_a_message_google_would_cut_is_never_sent(signed, home):
    """The real one silently drops the end of a message over about 192,000 bytes."""
    with pytest.raises(CodexError, match="too long"):
        signed.complete("s", "“" * (MAX_MESSAGE_BYTES // 3))
    assert not (home / "tasks").exists()
    assert signed.complete("s", "a" * (MAX_MESSAGE_BYTES - 100))


@pytest.mark.parametrize("prompt", ["FAIL-LIMIT", "FAIL-QUOTA"])
def test_a_reached_limit(signed, prompt):
    with pytest.raises(UsageLimitReached, match="Gemini usage limit was reached"):
        signed.complete("s", prompt)


def test_a_used_up_plan_says_when_it_can_be_used_again_and_nothing_is_sent(signed, home):
    (home / "used-up").write_text("")
    with pytest.raises(UsageLimitReached) as e:
        signed.complete("s", "u")
    assert int(e.value.resets_at) == 4070944744
    assert not (home / "tasks").exists()


@pytest.mark.parametrize("prompt,kind,message", [
    ("FAIL-NET", CodexError, "internet connection"),
    ("FAIL-AUTH", AccountRefused, "not signed in"),
    ("FAIL-BANNED", AccountRefused, "Google did not accept"),
    ("FAIL-MODEL", CodexError, "needs an update"),
    ("FAIL-OTHER", CodexError, "Gemini returned an error: something odd"),
    ("END-EARLY", CodexError, "stopped before it answered"),
    ("STOP-refusal", ContentFilterBlocked, "Gemini refused"),
    ("STOP-max_tokens", CodexError, "cut off"),
])
def test_failures_in_plain_words(signed, prompt, kind, message):
    with pytest.raises(kind, match=message):
        signed.complete("s", prompt)


def test_a_sign_in_google_ended_is_told(signed, home):
    (home / "revoked").write_text("")
    with pytest.raises(AccountRefused, match="not signed in"):
        signed.complete("s", "u")


def test_too_slow(signed):
    began = time.time()
    with pytest.raises(CodexError, match="took too long"):
        signed.complete("s", "SLOW", timeout=1.5)
    assert time.time() - began < 10


def test_sign_in_with_the_code_from_googles_page(engine):
    state = engine.start_login()
    assert state["phase"] == "waiting" and state["authorization_url"].startswith("https://accounts.google.com/o/oauth2/")
    assert engine.submit_code(" 4/good-code \n")["phase"] == "succeeded"
    assert engine.is_ready()


def test_a_wrong_code_ends_the_sign_in_and_is_not_repeated(engine):
    engine.start_login()
    state = engine.submit_code("4/wrong-code")
    assert state["phase"] == "failed" and "4/wrong-code" not in state["message"]


@pytest.mark.parametrize("code", ["", "two words here", "4/a\nb-second-line", "x" * 3000])
def test_what_cannot_be_a_code_leaves_the_sign_in_open(engine, code):
    engine.start_login()
    with pytest.raises(CodexError, match="does not look like"):
        engine.submit_code(code)
    assert engine.login_state()["phase"] == "waiting"


def test_a_code_without_a_sign_in(engine):
    with pytest.raises(CodexError, match="Start sign-in again"):
        engine.submit_code("4/good-code")


@pytest.mark.parametrize("broken", [False, True])
def test_sign_out(signed, home, broken):
    if broken:  # the program did not remove its own sign-in
        (home / "logout-broken").write_text("")
    assert signed.logout()["signed_in"] is False
    assert not (home / ".gemini" / "antigravity-cli" / "antigravity-oauth-token").exists()


def test_only_the_companys_own_links():
    good = "https://accounts.google.com/o/oauth2/auth?redirect_uri=https%3A%2F%2Fantigravity.google%2Foauth-callback&state=s"
    assert google_link(good) == good
    for bad in ("http://accounts.google.com/o/oauth2/auth", "https://accounts.google.com.evil.example/o/oauth2/auth",
                "https://evil.example/accounts.google.com", "https://u:p@accounts.google.com/o/oauth2/auth",
                "https://accounts.google.com/Logout", "", None):
        assert google_link(bad) is None


def test_two_who_ask_at_once_share_one_answer(signed, home, monkeypatch):
    """Each question takes the real program about 7 seconds."""
    ask = signed._ask_account

    def slow():
        time.sleep(0.3)
        ask()

    monkeypatch.setattr(signed, "_ask_account", slow)
    said = []
    both = [threading.Thread(target=lambda: said.append(signed.status()["signed_in"])) for _ in range(2)]
    for one in both:
        one.start()
    for one in both:
        one.join()
    assert said == [True, True] and (home / "asked").read_text() == "x"
