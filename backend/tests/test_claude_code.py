"""Claude subscription sign-in through the Claude Code program (a fake one in tests)."""
import json
import os
import sys

import pytest

from app.services import claude_code as cc
from app.services.claude_code import ClaudeCodeEngine, ClaudeCodeError, find_sign_in_link, sign_in_link
from app.services.llm_service import CLAUDE_CODE, UniversalAIGateway

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude.py")
GOOD_CODE = "GOODCODE-1234#state"
SYSTEM_EMAIL, APP_EMAIL = "reader@example.com", "second@example.com"
# Captured at import, before the autouse network guard replaces it for each test.
REAL_DISPATCH = UniversalAIGateway._dispatch_completion


@pytest.fixture
def system_state(tmp_path, monkeypatch):
    """Exists = the computer's own Claude Code is signed in (what the terminal uses)."""
    path = tmp_path / "system-signed-in"
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(path))
    return path


@pytest.fixture
def app_state(tmp_path):
    """Exists = the account signed in from inside the app is signed in."""
    return tmp_path / "app-account" / "signed-in"


@pytest.fixture
def engine(tmp_path, system_state):
    eng = ClaudeCodeEngine(
        command=[sys.executable, FAKE], workdir=str(tmp_path / "run"), app_config_dir=str(tmp_path / "app-account")
    )
    yield eng
    eng.cancel_login()


def test_not_installed_when_disabled():
    eng = ClaudeCodeEngine(account="system")
    status = eng.overview()
    assert status["installed"] is False and status["signed_in"] is False
    assert status["system"]["signed_in"] is False and status["app"]["signed_in"] is False
    assert status["install_url"].startswith("https://")
    with pytest.raises(ClaudeCodeError, match="not installed"):
        eng.complete("sys", "user")
    with pytest.raises(ClaudeCodeError, match="not installed"):
        eng.start_login()


def test_only_anthropic_links_are_shown():
    assert sign_in_link("https://claude.ai/oauth/authorize?x=1") == "https://claude.ai/oauth/authorize?x=1"
    assert sign_in_link("https://claude.com/cai/oauth/authorize?code=true") is not None
    assert sign_in_link("https://platform.claude.com/oauth") is not None
    assert sign_in_link("http://claude.ai/oauth") is None
    assert sign_in_link("https://claude.ai.evil.example/oauth") is None
    assert sign_in_link("https://evil.example/claude.ai") is None
    assert sign_in_link("https://user:pw@claude.ai/x") is None
    out = "see https://evil.example/a then \x1b[1mhttps://claude.ai/oauth/authorize?c=1\x1b[0m. done"
    assert find_sign_in_link(out) == "https://claude.ai/oauth/authorize?c=1"
    assert find_sign_in_link("no links here") is None


def test_an_existing_sign_in_is_never_picked_automatically(engine, system_state):
    system_state.write_text("")
    # The computer's account is visible as a choice...
    overview = engine.overview(force=True)
    assert overview["system"] == {"signed_in": True, "plan": "pro", "email": SYSTEM_EMAIL}
    assert overview["app"] == {"signed_in": False, "plan": None, "email": None}
    # ...but nothing is chosen, so nothing can run on it.
    assert overview["selected"] is None and overview["signed_in"] is False and overview["account"] is None
    assert engine.is_ready() is False
    with pytest.raises(ClaudeCodeError, match="Choose which Claude account"):
        engine.complete("s", "u")

    engine.select_account("system")
    status = engine.status()
    assert status["selected"] == "system" and status["signed_in"] is True and status["account"] == SYSTEM_EMAIL
    with pytest.raises(ClaudeCodeError, match="Choose which"):
        engine.select_account("someone-else")


def test_sign_in_from_the_app_goes_to_its_own_folder(engine, system_state, app_state):
    state = engine.start_login()
    assert state["phase"] == "waiting"
    assert state["authorization_url"] == "https://claude.ai/oauth/authorize?code=true&client=x"
    # Starting again while waiting returns the same sign-in, not a second one.
    assert engine.start_login()["flow_id"] == state["flow_id"]

    with pytest.raises(ClaudeCodeError, match="does not look like"):
        engine.submit_login_code("bad code with spaces")

    done = engine.submit_login_code(GOOD_CODE)
    assert done["phase"] == "succeeded" and done["authorization_url"] is None
    assert app_state.exists(), "the sign-in is stored in the app's own folder"
    assert not system_state.exists(), "the computer's own sign-in is untouched"
    assert engine.account_status("app") == {"signed_in": True, "plan": "max", "email": APP_EMAIL}
    assert engine.account_status("system", force=True)["signed_in"] is False
    assert engine.start_login()["phase"] == "succeeded"  # already signed in: nothing to do


def test_sign_in_with_wrong_code_fails_cleanly(engine):
    engine.start_login()
    state = engine.submit_login_code("WRONGCODE-9999")
    assert state["phase"] == "failed"
    assert engine.account_status("app", force=True)["signed_in"] is False
    with pytest.raises(ClaudeCodeError, match="no longer available"):
        engine.submit_login_code(GOOD_CODE)


def test_tasks_run_on_the_chosen_account(engine, system_state, app_state):
    system_state.write_text("")
    app_state.parent.mkdir(parents=True, exist_ok=True)
    app_state.write_text("")

    engine.select_account("app")
    assert json.loads(engine.complete("s", "u"))["email"] == APP_EMAIL
    engine.select_account("system")
    assert json.loads(engine.complete("s", "u"))["email"] == SYSTEM_EMAIL


def test_terminal_override_does_not_change_the_account(engine, system_state, tmp_path, monkeypatch):
    """A CLAUDE_CONFIG_DIR set in the server's own environment must not redirect 'system'."""
    system_state.write_text("")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "signed-in").write_text("")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(elsewhere))
    assert engine.account_status("system", force=True)["email"] == SYSTEM_EMAIL


def test_sign_out_only_touches_the_apps_account(engine, system_state, app_state):
    system_state.write_text("")
    app_state.parent.mkdir(parents=True, exist_ok=True)
    app_state.write_text("")
    engine.select_account("app")

    engine.logout()

    assert not app_state.exists()
    assert system_state.exists(), "the terminal's sign-in must survive"
    assert engine.account is None
    assert engine.account_status("system", force=True)["signed_in"] is True


def test_cancel_sign_in(engine):
    engine.start_login()
    assert engine.cancel_login()["phase"] == "cancelled"


def test_complete_sends_task_through_stdin_with_no_tools(engine, system_state):
    system_state.write_text("")
    engine.select_account("system")
    raw = engine.complete("Be brief.", 'Say "hi" & <ok>\nline two', model="sonnet", json_mode=True)
    seen = json.loads(raw)
    args = seen["args"]
    assert args[args.index("--tools") + 1] == "", "all tools must be disabled"
    assert args[args.index("--model") + 1] == "sonnet"
    assert args[args.index("--system-prompt") + 1] == cc.SYSTEM_PROMPT
    assert "--strict-mcp-config" in args and "--no-session-persistence" in args
    # The task text is never on the command line.
    assert not any("Be brief" in a or "line two" in a for a in args)
    assert seen["prompt"].startswith('Be brief.\n\nSay "hi" & <ok>\nline two\n\nReply with JSON only')

    assert "--model" not in json.loads(engine.complete("s", "u", model="default"))["args"]
    with pytest.raises(ClaudeCodeError, match="Unsupported model"):
        engine.complete("s", "u", model="sonnet; rm -rf /")


def test_complete_errors_are_readable(engine, system_state):
    engine.select_account("system")
    with pytest.raises(ClaudeCodeError, match="not signed in"):
        engine.complete("s", "u")
    system_state.write_text("")
    engine.account_status("system", force=True)
    with pytest.raises(ClaudeCodeError, match="usage limit"):
        engine.complete("s", "FAIL-LIMIT")


# ---------------------------------------------------------------------------
# Gateway
# ---------------------------------------------------------------------------
@pytest.fixture
def gateway(isolated_env, engine, system_state, monkeypatch):
    # The fake program is local, so the real dispatcher is safe to use here.
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    system_state.write_text("")
    return UniversalAIGateway(env_file=str(isolated_env), claude_code=engine)


def test_gateway_needs_an_explicit_account_choice(gateway, isolated_env):
    assert gateway.is_configured() is False
    first = gateway.get_status()["providers"][0]
    assert first["id"] == CLAUDE_CODE and first["status"] == "sign_in_required"
    assert first["account_summary"] == "Choose an account" and first["connected_account"] is None

    with pytest.raises(ValueError, match="Choose which"):
        gateway.use_claude_subscription("nobody")
    with pytest.raises(ClaudeCodeError, match="not signed in"):
        gateway.use_claude_subscription("app")
    assert gateway.is_configured() is False

    status = gateway.use_claude_subscription("system")
    assert status["active_provider"] == CLAUDE_CODE and status["configured"] is True
    claude = status["providers"][0]
    assert claude["auth_method"] == "cli" and claude["status"] == "connected"
    assert claude["connected_account"] == SYSTEM_EMAIL and claude["account_summary"] == "Pro plan · Active"

    seen = json.loads(gateway._complete("default", "System text.", "User text."))
    assert seen["prompt"].startswith("System text.\n\nUser text.")
    saved = isolated_env.read_text()
    assert "AI_PROVIDER=claude_code" in saved and "ECHO_CLAUDE_ACCOUNT=system" in saved
    assert "KEY" not in saved, "no credential is ever written for the subscription"


def test_gateway_remembers_and_forgets_the_choice(gateway, isolated_env, engine, monkeypatch):
    gateway.use_claude_subscription("system")
    gateway.update_model_config(provider=CLAUDE_CODE, model="haiku")

    # A restart keeps the choice (the .env values are loaded into the environment).
    monkeypatch.setenv("AI_PROVIDER", "claude_code")
    monkeypatch.setenv("AI_MODEL", "haiku")
    monkeypatch.setenv("ECHO_CLAUDE_ACCOUNT", "system")
    engine.select_account(None)
    again = UniversalAIGateway(env_file=str(isolated_env), claude_code=engine)
    assert again.active_provider_id == CLAUDE_CODE and again.active_model == "haiku"
    assert engine.account == "system" and again.is_configured()

    # Choosing the same account again keeps the chosen model.
    assert again.use_claude_subscription("system")["active_model"] == "haiku"

    again.forget_claude_account()
    assert engine.account is None and again.is_configured() is False
    assert "ECHO_CLAUDE_ACCOUNT=\n" in isolated_env.read_text()


def test_gateway_rejects_keys_and_urls_for_subscription(gateway):
    gateway.use_claude_subscription("system")
    with pytest.raises(ValueError, match="no API key"):
        gateway.update_model_config(provider=CLAUDE_CODE, api_key="sk-ant-0123456789abcdef")
    with pytest.raises(ValueError, match="no API key"):
        gateway.update_model_config(provider=CLAUDE_CODE, base_url="https://example.com")
    with pytest.raises(ValueError, match="Unsupported model"):
        gateway.update_model_config(provider=CLAUDE_CODE, model="gpt-6-luna")
    assert gateway.update_model_config(provider=CLAUDE_CODE, model="haiku")["active_model"] == "haiku"


def test_gateway_status_when_missing(isolated_env):
    missing = UniversalAIGateway(env_file=str(isolated_env), claude_code=ClaudeCodeEngine())
    first = missing.get_status()["providers"][0]
    assert first["status"] == "not_installed" and first["installed"] is False
    assert missing.verify_connection(CLAUDE_CODE)["success"] is False


def test_gateway_verify_connection(gateway):
    assert gateway.verify_connection(CLAUDE_CODE)["success"] is False  # nothing chosen yet
    gateway.use_claude_subscription("system")
    res = gateway.verify_connection(CLAUDE_CODE)
    assert res["success"] is True and res["provider"] == CLAUDE_CODE
    assert gateway.verify_connection(CLAUDE_CODE, api_key="sk-ant-0123456789abcdef")["success"] is False


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------
@pytest.fixture
def client(engine, system_state, monkeypatch):
    from fastapi.testclient import TestClient

    from app import deps
    from app.main import app

    system_state.write_text("")  # the computer already has a Claude Code sign-in
    monkeypatch.setattr(deps.llm_service, "claude_code", engine)
    monkeypatch.setattr(deps.llm_service, "active_provider_id", "gemini")
    monkeypatch.setattr(deps.llm_service, "active_model", "gemini-3.8-flash")
    from app.auth import current_user
    from conftest import TEST_USER

    monkeypatch.setitem(app.dependency_overrides, current_user, lambda: TEST_USER)
    return TestClient(app)


def test_http_existing_account_is_offered_not_used(client):
    body = client.get("/api/settings/claude").json()
    assert body["installed"] is True
    assert body["system"] == {"signed_in": True, "plan": "pro", "email": SYSTEM_EMAIL}
    assert body["app"]["signed_in"] is False
    assert body["selected"] is None and body["signed_in"] is False and body["active"] is False
    assert client.get("/api/llm/status").json()["configured"] is False

    # Writes need a JSON body, so another website cannot trigger them with a plain form post.
    for path in ("use", "login", "logout", "forget", "login/cancel"):
        assert client.post(f"/api/settings/claude/{path}").status_code == 422
    assert client.post("/api/settings/claude/use", json={"account": "other"}).status_code == 422
    assert client.post("/api/settings/claude/use", json={"account": "app"}).status_code == 409

    used = client.post("/api/settings/claude/use", json={"account": "system"}).json()
    assert used["selected"] == "system" and used["account"] == SYSTEM_EMAIL and used["active"] is True
    assert client.get("/api/llm/status").json()["configured"] is True

    # "Forget" stops using it without signing the computer's account out.
    forgot = client.post("/api/settings/claude/forget", json={"confirm": True}).json()
    assert forgot["selected"] is None and forgot["active"] is False
    assert forgot["system"]["signed_in"] is True
    # ...and the app no longer counts AI as connected.
    assert client.get("/api/llm/status").json()["configured"] is False


def test_http_sign_in_with_a_different_account(client, system_state):
    from app import deps

    client.post("/api/settings/claude/use", json={"account": "system"})

    started = client.post("/api/settings/claude/login", json={"confirm": True}).json()
    assert started["phase"] == "waiting" and started["authorization_url"].startswith("https://claude.ai/")
    assert client.get("/api/settings/claude/login").json()["phase"] == "waiting"
    assert client.post("/api/settings/claude/login/code", json={"code": "bad code!"}).status_code == 409
    done = client.post("/api/settings/claude/login/code", json={"code": GOOD_CODE}).json()
    assert done["phase"] == "succeeded"

    # The account just signed in is the one in use; both stay available to switch between.
    status = client.get("/api/settings/claude").json()
    assert status["selected"] == "app" and status["account"] == APP_EMAIL and status["plan"] == "max"
    assert status["active"] is True and status["system"]["signed_in"] is True
    assert deps.llm_service.active_provider_id == CLAUDE_CODE

    back = client.post("/api/settings/claude/use", json={"account": "system"}).json()
    assert back["selected"] == "system" and back["account"] == SYSTEM_EMAIL
    client.post("/api/settings/claude/use", json={"account": "app"})

    # Signing out affects only the app's account.
    out = client.post("/api/settings/claude/logout", json={"confirm": True}).json()
    assert out["app"]["signed_in"] is False and out["selected"] is None and out["active"] is False
    assert out["system"]["signed_in"] is True and system_state.exists()
    assert client.get("/api/llm/status").json()["configured"] is False
