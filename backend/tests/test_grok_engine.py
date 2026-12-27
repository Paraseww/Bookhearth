"""Grok through xAI's own program (a fake one in tests)."""
import json
import os
import sys
import time

import pytest

from app.services.claude_code import AccountRefused, ContentFilterBlocked, UsageLimitReached
from app.services.codex_engine import CodexError
from app.services.grok_engine import GrokEngine, grok_link

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_grok.py")


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    path.mkdir()
    return path


@pytest.fixture
def engine(tmp_path, home):
    eng = GrokEngine(command=[sys.executable, FAKE], config_dir=str(home), workdir=str(tmp_path / "run"))
    yield eng
    eng.cancel_login()


@pytest.fixture
def signed(engine, home):
    (home / "auth.json").write_text("SuperGrok")
    return engine


def files_in(folder):
    return [f for _d, _s, files in os.walk(folder) for f in files]


def wait_for(engine, phase):
    end = time.time() + 10
    while engine.login_state()["phase"] != phase and time.time() < end:
        time.sleep(0.02)
    return engine.login_state()


def test_not_installed():
    eng = GrokEngine()
    assert eng.status() == {"installed": False, "signed_in": False, "plan": None} and eng.is_ready() is False
    with pytest.raises(CodexError, match="Grok program is not on this computer"):
        eng.complete("s", "u")


def test_a_paid_plan_is_ready(signed):
    assert signed.status() == {"installed": True, "signed_in": True, "plan": "SuperGrok"} and signed.is_ready()


def test_heavy_is_ready_too(engine, home):
    (home / "auth.json").write_text("SuperGrok Heavy")
    assert engine.is_ready()


def test_a_free_account_is_signed_in_but_never_used(engine, home):
    (home / "auth.json").write_text("Free")
    assert engine.status() == {"installed": True, "signed_in": True, "plan": "Free"}
    assert engine.is_ready() is False


def test_signed_out_is_seen_without_starting_the_program(engine, home):
    assert engine.status()["signed_in"] is False
    assert not (home / "asked").exists()


def test_no_internet_does_not_sign_the_reader_out(signed, home):
    assert signed.is_ready()
    (home / "offline").write_text("")
    assert signed.status(force=True)["plan"] == "SuperGrok"


def test_an_old_answer_is_shown_while_a_new_one_is_fetched(signed, home):
    """Asking the program takes seconds, and Echo looks every few seconds: the screen must not wait for it."""
    signed.status()
    signed._status_at -= 10_000
    (home / "auth.json").touch()
    signed._mark = signed._sign_in_mark()
    asked = (home / "asked").stat().st_size
    began = time.time()
    assert signed.status()["plan"] == "SuperGrok" and time.time() - began < 0.05
    end = time.time() + 10
    while (home / "asked").stat().st_size == asked and time.time() < end:
        time.sleep(0.02)
    assert (home / "asked").stat().st_size == asked + 1


def test_the_task_travels_in_a_file(signed, home):
    out = json.loads(signed.complete("RULES", "Čapek's “task”", json_mode=True))
    assert out["prompt"].startswith("RULES\n\nČapek's “task”") and "JSON only" in out["prompt"]
    assert out["home"] == str(home)
    assert not any("RULES" in a or "Čapek" in a for a in out["args"])
    assert out["args"][out["args"].index("-m") + 1] == "grok-4.7"
    assert out["args"][out["args"].index("--effort") + 1] == "low"


def test_it_can_only_answer(signed):
    """Grok can run commands and search the web: a book's text must never be able to make it do so."""
    out = json.loads(signed.complete("s", "u"))
    args, env = out["args"], out["env"]
    off = set(args[args.index("--disallowed-tools") + 1].split(","))
    assert {"run_terminal_cmd", "read_file", "write", "search_replace", "web_search", "web_fetch", "task", "use_tool",
            "monitor", "scheduler_create", "workflow"} <= off
    assert args[args.index("--permission-mode") + 1] == "dontAsk" and "--allow" not in args
    assert {"--disable-web-search", "--no-subagents", "--no-memory", "--no-plan"} <= set(args)
    # The reader's own Claude and Cursor set-ups on this computer are not Grok's to use here.
    assert all(env[f"GROK_{app}_{what}_ENABLED"] == "0" for app in ("CLAUDE", "CURSOR")
               for what in ("AGENTS", "HOOKS", "MCPS", "RULES", "SKILLS"))
    assert env["GROK_TELEMETRY_ENABLED"] == "0" and env["GROK_DISABLE_AUTOUPDATER"] == "1"


def test_a_key_on_the_computer_is_never_used(signed, monkeypatch):
    for key in ("XAI_API_KEY", "GROK_CODE_XAI_API_KEY", "CURSOR_API_KEY", "GROK_AUTH", "GROK_AUTH_PATH"):
        monkeypatch.setenv(key, "secret")
    assert "secret" not in json.loads(signed.complete("s", "u"))["env"].values()


def test_pictures_are_the_only_files_it_may_read(signed):
    out = json.loads(signed.complete("s", "u", images=[b"one", b"two"]))
    args = out["args"]
    assert out["images"] == ["one", "two"]
    assert "read_file" not in args[args.index("--disallowed-tools") + 1].split(",")
    allowed = [args[i + 1] for i, a in enumerate(args) if a == "--allow"]
    assert allowed == ["Read(1.jpg)", "Read(2.jpg)"]
    assert "1.jpg" in out["prompt"] and "2.jpg" in out["prompt"]
    assert "reply holds only the answer" in out["prompt"]  # the real one began with "I'll open 1.jpg…"


@pytest.mark.parametrize("prompt", ["u", "FAIL-OTHER"])
def test_nothing_of_the_book_stays_on_the_disk(signed, home, tmp_path, prompt):
    try:
        signed.complete("BOOK TEXT", prompt, images=[b"one"])
    except CodexError:
        pass
    assert files_in(tmp_path / "run") == []
    left = [os.path.join(d, f) for d, _s, files in os.walk(home) for f in files]
    assert not [p for p in left if "BOOK TEXT" in open(p, encoding="utf-8").read()]
    assert signed.is_ready()


def test_use_is_counted(signed):
    seen = []
    signed.on_usage = seen.append
    signed.complete("s", "u")
    assert seen == [signed.last_usage] == [{"input_tokens": 40, "cache_read_input_tokens": 60, "output_tokens": 7}]


@pytest.mark.parametrize("prompt", ["FAIL-LIMIT", "FAIL-WEEK", "FAIL-CREDITS"])
def test_a_reached_limit(signed, prompt):
    with pytest.raises(UsageLimitReached, match="Grok plan's usage limit was reached"):
        signed.complete("s", prompt)


def test_a_used_up_plan_says_when_it_can_be_used_again_and_nothing_is_sent(signed, home):
    """Some accounts go on past the limit and pay for it: Echo must never cause that."""
    (home / "used-up").write_text("")
    with pytest.raises(UsageLimitReached) as e:
        signed.complete("s", "u")
    assert int(e.value.resets_at) == 4070944744
    assert not (home / "sessions").exists()


@pytest.mark.parametrize("prompt,kind,message", [
    ("FAIL-NET", CodexError, "internet connection"),
    ("FAIL-AUTH", AccountRefused, "not signed in"),
    ("FAIL-PLAN", AccountRefused, "SuperGrok or SuperGrok Heavy"),
    ("OLD-PROGRAM", CodexError, "needs an update"),
    ("FAIL-OTHER", CodexError, "Grok returned an error: something odd"),
    ("STOP-refusal", ContentFilterBlocked, "Grok"),
    ("FAIL-REFUSE", ContentFilterBlocked, "refused"),
    ("STOP-max_tokens", CodexError, "cut off"),
])
def test_failures_in_plain_words(signed, prompt, kind, message):
    with pytest.raises(kind, match=message):
        signed.complete("s", prompt)


def test_sign_in(engine, home):
    state = engine.start_login()
    assert state["phase"] == "waiting" and state["user_code"] == "GT6H-68GQ"
    assert state["authorization_url"] == "https://accounts.x.ai/oauth2/device?user_code=GT6H-68GQ"
    (home / "approve").write_text("SuperGrok")
    assert wait_for(engine, "succeeded")["authorization_url"] is None
    assert engine.is_ready()


def test_a_free_account_finishes_signing_in(engine, home):
    engine.start_login()
    (home / "approve").write_text("Free")
    assert wait_for(engine, "succeeded")["phase"] == "succeeded"
    assert engine.status()["plan"] == "Free"


def test_refused_sign_in_and_sign_out(engine, home):
    engine.start_login()
    (home / "refuse").write_text("")
    assert "did not complete" in wait_for(engine, "failed")["message"]
    (home / "auth.json").write_text("SuperGrok")
    assert engine.logout()["signed_in"] is False


def test_only_the_companys_own_links():
    assert grok_link("https://accounts.x.ai/oauth2/device?user_code=A") and grok_link("https://auth.x.ai/device")
    for bad in ("http://accounts.x.ai/x", "https://accounts.x.ai.evil.example/x", "https://evil.example/accounts.x.ai",
                "https://cursor.com/api/auth/login", "https://u:p@accounts.x.ai/x", "https://evilx.ai/", "", None):
        assert grok_link(bad) is None
