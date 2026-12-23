"""ChatGPT through OpenAI's own Codex program (a fake one in tests)."""
import json
import os
import sys
import time

import pytest

from app.services.claude_code import ContentFilterBlocked
from app.services.codex_engine import CodexEngine, CodexError, openai_link

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_codex.py")


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    path.mkdir()
    return path


@pytest.fixture
def engine(tmp_path, home):
    eng = CodexEngine(command=[sys.executable, FAKE], config_dir=str(home), workdir=str(tmp_path / "run"))
    yield eng
    eng.cancel_login()


@pytest.fixture
def signed(engine, home):
    (home / "signed-in").write_text("")
    return engine


def wait_for(engine, phase):
    end = time.time() + 10
    while engine.login_state()["phase"] != phase and time.time() < end:
        time.sleep(0.02)
    return engine.login_state()


def test_not_installed():
    eng = CodexEngine()
    assert eng.status()["installed"] is False and eng.is_ready() is False
    with pytest.raises(CodexError, match="not on this computer"):
        eng.complete("s", "u")
    with pytest.raises(CodexError, match="not on this computer"):
        eng.start_login()


def test_answer_is_the_last_message_and_the_task_travels_on_stdin(signed, home):
    out = json.loads(signed.complete("RULES", "Čapek's “task”", model="gpt-6-luna", json_mode=True))
    assert out["prompt"].startswith("RULES\n\nČapek's “task”") and "JSON only" in out["prompt"]
    assert out["home"] == str(home)
    assert not any("RULES" in a or "Čapek" in a for a in out["args"])


def test_model_and_effort_are_always_named(signed):
    args = json.loads(signed.complete("s", "u"))["args"]
    assert args[args.index("-m") + 1] == "gpt-6-luna"
    assert args[args.index("--effort") + 1] == "medium"
    with pytest.raises(CodexError, match="Unsupported model"):
        signed.complete("s", "u", model="--danger")


def test_it_can_only_answer(signed):
    """Codex can run commands, open apps and search the web: a book's text must never be able to make it do so."""
    args = json.loads(signed.complete("s", "u"))["args"]
    off = {args[i + 1] for i, a in enumerate(args) if a == "--disable"}
    assert {"shell_tool", "unified_exec", "apps", "plugins", "hooks", "computer_use", "browser_use", "multi_agent",
            "code_mode_host", "image_generation", "view_image"} <= off
    assert args[args.index("-s") + 1] == "read-only"
    assert args[args.index("--web-search") + 1] == "disabled"
    assert "--ephemeral" in args and "--no-subagents" in args


def test_a_key_on_the_computer_is_never_used(signed, monkeypatch):
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"):
        monkeypatch.setenv(key, "secret")
    assert json.loads(signed.complete("s", "u"))["keys"] == []


def test_pictures_are_sent_and_removed(signed):
    out = json.loads(signed.complete("s", "u", images=[b"one", b"two"]))
    assert out["images"] == ["one", "two"]
    assert not [f for _d, _s, files in os.walk(out["cwd"]) for f in files]


def test_pictures_are_removed_after_a_failure(signed, tmp_path):
    with pytest.raises(CodexError):
        signed.complete("s", "FAIL-OTHER", images=[b"one"])
    assert not [f for _d, _s, files in os.walk(tmp_path / "run") for f in files]


def test_usage_is_counted_like_claudes(signed):
    seen = []
    signed.on_usage = seen.append
    signed.complete("s", "u")
    assert seen == [signed.last_usage]
    assert (seen[0]["input_tokens"], seen[0]["cache_read_input_tokens"], seen[0]["output_tokens"]) == (40, 60, 7)


@pytest.mark.parametrize("prompt,message", [
    ("FAIL-LIMIT", "ChatGPT plan's usage limit was reached"),
    ("FAIL-NET", "internet connection"),
    ("FAIL-AUTH", "not signed in"),
    ("OLD-PROGRAM", "needs an update"),
    ("FAIL-OTHER", "something odd"),
])
def test_failures_in_plain_words(signed, prompt, message):
    with pytest.raises(CodexError, match=message):
        signed.complete("s", prompt)


def test_content_filter(signed):
    with pytest.raises(ContentFilterBlocked):
        signed.complete("s", "FAIL-FILTER")


def test_not_signed_in(engine):
    with pytest.raises(CodexError, match="not signed in"):
        engine.complete("s", "u")


def test_status_counts_only_a_chatgpt_sign_in(engine, home):
    assert engine.status()["signed_in"] is False
    (home / "signed-in").write_text("Logged in using an API key - sk-***")
    assert engine.status(force=True)["signed_in"] is False
    (home / "signed-in").write_text("")
    assert engine.status(force=True)["signed_in"] is True and engine.is_ready()


def test_sign_in_with_the_browser(engine, home):
    state = engine.start_login()
    assert state["phase"] == "waiting" and state["user_code"] is None
    assert state["authorization_url"].startswith("https://auth.openai.com/oauth/authorize?")
    (home / "approve").write_text("")
    assert wait_for(engine, "succeeded")["authorization_url"] is None
    assert engine.is_ready()


def test_sign_in_with_a_code(engine, home):
    state = engine.start_login(device=True)
    assert state["authorization_url"] == "https://auth.openai.com/codex/device" and state["user_code"] == "ABCD-EFGHJ"
    (home / "approve").write_text("")
    assert wait_for(engine, "succeeded")["user_code"] is None


def test_asking_for_a_code_replaces_a_waiting_browser_sign_in(engine):
    first = engine.start_login()
    second = engine.start_login(device=True)
    assert second["flow_id"] != first["flow_id"] and second["user_code"]
    assert engine.start_login(device=True)["flow_id"] == second["flow_id"]


def test_refused_sign_in(engine, home):
    engine.start_login()
    (home / "refuse").write_text("")
    assert "did not complete" in wait_for(engine, "failed")["message"]


def test_cancel_stops_the_program(engine):
    engine.start_login()
    process = engine._flow.process
    assert engine.cancel_login()["phase"] == "cancelled"
    assert process.wait(5) is not None


def test_sign_out(signed):
    assert signed.logout()["signed_in"] is False


def test_only_openai_links():
    assert openai_link("https://auth.openai.com/oauth/authorize?x=1")
    for bad in ("http://auth.openai.com/x", "https://auth.openai.com.evil.example/x", "https://evil.example/auth.openai.com",
                "https://u:p@auth.openai.com/x", "", None):
        assert openai_link(bad) is None
