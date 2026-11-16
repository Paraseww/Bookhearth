"""Claude subscription sign-in through the Claude Code program (a fake one in tests)."""
import json
import os
import sys

import pytest

from app.services import claude_code as cc
from app.services.claude_code import ClaudeCodeEngine, ClaudeCodeError, find_sign_in_link, sign_in_link
from app.services.llm_service import CLAUDE_CODE, UniversalAIGateway

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude.py")
# Captured at import, before the autouse network guard replaces it for each test.
REAL_DISPATCH = UniversalAIGateway._dispatch_completion
GOOD_CODE = "GOODCODE-1234#state"


@pytest.fixture
def state_file(tmp_path, monkeypatch):
    path = tmp_path / "signed-in"
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(path))
    return path


@pytest.fixture
def engine(tmp_path, state_file):
    eng = ClaudeCodeEngine(command=[sys.executable, FAKE], workdir=str(tmp_path / "run"))
    yield eng
    eng.cancel_login()


@pytest.fixture
def signed_in_engine(engine, state_file):
    state_file.write_text("")
    return engine


def test_not_installed_when_disabled():
    eng = ClaudeCodeEngine()
    status = eng.status()
    assert status["installed"] is False and status["signed_in"] is False
    assert status["install_url"].startswith("https://")
    with pytest.raises(ClaudeCodeError, match="not installed"):
        eng.complete("sys", "user")
    with pytest.raises(ClaudeCodeError, match="not installed"):
        eng.start_login()


def test_only_anthropic_links_are_shown():
    assert sign_in_link("https://claude.ai/oauth/authorize?x=1") == "https://claude.ai/oauth/authorize?x=1"
    assert sign_in_link("https://platform.claude.com/oauth") is not None
    assert sign_in_link("http://claude.ai/oauth") is None
    assert sign_in_link("https://claude.ai.evil.example/oauth") is None
    assert sign_in_link("https://evil.example/claude.ai") is None
    assert sign_in_link("https://user:pw@claude.ai/x") is None
    out = "see https://evil.example/a then \x1b[1mhttps://claude.ai/oauth/authorize?c=1\x1b[0m. done"
    assert find_sign_in_link(out) == "https://claude.ai/oauth/authorize?c=1"
    assert find_sign_in_link("no links here") is None


def test_status_reads_plan_and_account(engine, state_file):
    assert engine.status()["signed_in"] is False
    state_file.write_text("")
    status = engine.status(force=True)
    assert status == {"installed": True, "signed_in": True, "plan": "pro", "account": "reader@example.com",
                      "via": "custom", "install_url": cc.INSTALL_URL}


def test_sign_in_flow_with_pasted_code(engine):
    state = engine.start_login()
    assert state["phase"] == "waiting"
    assert state["authorization_url"] == "https://claude.ai/oauth/authorize?code=true&client=x"
    # Starting again while waiting returns the same sign-in, not a second one.
    assert engine.start_login()["flow_id"] == state["flow_id"]

    with pytest.raises(ClaudeCodeError, match="does not look like"):
        engine.submit_login_code("bad code with spaces")

    done = engine.submit_login_code(GOOD_CODE)
    assert done["phase"] == "succeeded" and done["authorization_url"] is None
    assert engine.status()["signed_in"] is True
    assert engine.start_login()["phase"] == "succeeded"  # already signed in: nothing to do


def test_sign_in_with_wrong_code_fails_cleanly(engine):
    engine.start_login()
    state = engine.submit_login_code("WRONGCODE-9999")
    assert state["phase"] == "failed"
    assert engine.status(force=True)["signed_in"] is False
    with pytest.raises(ClaudeCodeError, match="no longer available"):
        engine.submit_login_code(GOOD_CODE)


def test_cancel_and_logout(engine, state_file):
    engine.start_login()
    assert engine.cancel_login()["phase"] == "cancelled"
    state_file.write_text("")
    assert engine.status(force=True)["signed_in"] is True
    assert engine.logout()["signed_in"] is False
    assert not state_file.exists()


def test_complete_sends_task_through_stdin_with_no_tools(signed_in_engine):
    raw = signed_in_engine.complete("Be brief.", 'Say "hi" & <ok>\nline two', model="sonnet", json_mode=True)
    seen = json.loads(raw)
    args = seen["args"]
    assert args[args.index("--tools") + 1] == "", "all tools must be disabled"
    assert args[args.index("--model") + 1] == "sonnet"
    assert args[args.index("--system-prompt") + 1] == cc.SYSTEM_PROMPT
    assert "--strict-mcp-config" in args and "--no-session-persistence" in args
    # The task text is never on the command line.
    assert not any("Be brief" in a or "line two" in a for a in args)
    assert seen["prompt"].startswith('Be brief.\n\nSay "hi" & <ok>\nline two\n\nReply with JSON only')


def test_complete_default_model_and_bad_model(signed_in_engine):
    args = json.loads(signed_in_engine.complete("s", "u", model="default"))["args"]
    assert "--model" not in args
    with pytest.raises(ClaudeCodeError, match="Unsupported model"):
        signed_in_engine.complete("s", "u", model="sonnet; rm -rf /")


def test_complete_errors_are_readable(engine, state_file):
    with pytest.raises(ClaudeCodeError, match="not signed in"):
        engine.complete("s", "u")
    state_file.write_text("")
    engine.status(force=True)
    with pytest.raises(ClaudeCodeError, match="usage limit"):
        engine.complete("s", "FAIL-LIMIT")


# ---------------------------------------------------------------------------
# Gateway
# ---------------------------------------------------------------------------
@pytest.fixture
def gateway(isolated_env, signed_in_engine, monkeypatch):
    # The fake program is local, so the real dispatcher is safe to use here.
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    return UniversalAIGateway(env_file=str(isolated_env), claude_code=signed_in_engine)


def test_gateway_uses_subscription_without_any_key(gateway, isolated_env):
    assert gateway.is_configured() is False  # default provider has no key
    status = gateway.use_claude_subscription()
    assert status["active_provider"] == CLAUDE_CODE and status["configured"] is True
    claude = status["providers"][0]
    assert claude["id"] == CLAUDE_CODE and claude["auth_method"] == "cli"
    assert claude["status"] == "connected" and claude["connected_account"] == "reader@example.com"
    assert claude["account_summary"] == "Pro plan · Active"

    seen = json.loads(gateway._complete("default", "System text.", "User text."))
    assert seen["prompt"].startswith("System text.\n\nUser text.")
    assert "AI_PROVIDER=claude_code" in isolated_env.read_text()
    assert "KEY" not in isolated_env.read_text(), "no credential is ever written for the subscription"

    # A restart keeps the choice.
    os.environ["AI_PROVIDER"] = "claude_code"
    try:
        again = UniversalAIGateway(env_file=str(isolated_env), claude_code=gateway.claude_code)
        assert again.active_provider_id == CLAUDE_CODE and again.is_configured()
    finally:
        os.environ.pop("AI_PROVIDER", None)


def test_gateway_rejects_keys_and_urls_for_subscription(gateway):
    with pytest.raises(ValueError, match="no API key"):
        gateway.update_model_config(provider=CLAUDE_CODE, api_key="sk-ant-0123456789abcdef")
    with pytest.raises(ValueError, match="no API key"):
        gateway.update_model_config(provider=CLAUDE_CODE, base_url="https://example.com")
    with pytest.raises(ValueError, match="Unsupported model"):
        gateway.update_model_config(provider=CLAUDE_CODE, model="gpt-6-luna")
    assert gateway.update_model_config(provider=CLAUDE_CODE, model="haiku")["active_model"] == "haiku"


def test_gateway_status_when_signed_out_or_missing(isolated_env, engine):
    gateway = UniversalAIGateway(env_file=str(isolated_env), claude_code=engine)
    assert gateway.get_status()["providers"][0]["status"] == "sign_in_required"
    missing = UniversalAIGateway(env_file=str(isolated_env), claude_code=ClaudeCodeEngine())
    first = missing.get_status()["providers"][0]
    assert first["status"] == "not_installed" and first["installed"] is False
    assert missing.verify_connection(CLAUDE_CODE)["success"] is False


def test_gateway_verify_connection(gateway):
    res = gateway.verify_connection(CLAUDE_CODE)
    assert res["success"] is True and res["provider"] == CLAUDE_CODE
    assert gateway.verify_connection(CLAUDE_CODE, api_key="sk-ant-0123456789abcdef")["success"] is False


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------
@pytest.fixture
def client(engine, monkeypatch):
    from fastapi.testclient import TestClient

    from app import deps
    from app.main import app

    monkeypatch.setattr(deps.llm_service, "claude_code", engine)
    monkeypatch.setattr(deps.llm_service, "active_provider_id", "gemini")
    return TestClient(app)


def test_sign_in_over_http_activates_claude(client):
    from app import deps

    body = client.get("/api/settings/claude").json()
    assert body["installed"] is True and body["signed_in"] is False and body["active"] is False

    # Writes need a JSON body, so another website cannot trigger them with a plain form post.
    assert client.post("/api/settings/claude/login").status_code == 422
    assert client.post("/api/settings/claude/logout").status_code == 422
    assert client.post("/api/settings/claude/use", json={"confirm": True}).status_code == 409

    started = client.post("/api/settings/claude/login", json={"confirm": True}).json()
    assert started["phase"] == "waiting" and started["authorization_url"].startswith("https://claude.ai/")
    assert client.get("/api/settings/claude/login").json()["phase"] == "waiting"

    assert client.post("/api/settings/claude/login/code", json={"code": "bad code!"}).status_code == 409
    done = client.post("/api/settings/claude/login/code", json={"code": GOOD_CODE}).json()
    assert done["phase"] == "succeeded"

    assert deps.llm_service.active_provider_id == CLAUDE_CODE
    status = client.get("/api/llm/status").json()
    assert status["active_provider"] == CLAUDE_CODE and status["configured"] is True
    assert client.get("/api/settings/claude").json()["active"] is True

    out = client.post("/api/settings/claude/logout", json={"confirm": True}).json()
    assert out["signed_in"] is False
    assert client.get("/api/llm/status").json()["configured"] is False
