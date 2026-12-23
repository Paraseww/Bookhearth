"""Each user has their own Claude: own gateway, own Claude Code folder, own saved choice."""
import os
import stat
import sys

import pytest
from fastapi.testclient import TestClient

from app import deps
from app.accounts import AccountStore
from app.models import BookMetadata, Chapter
from app.services.llm_service import CLAUDE_CODE
from app.user_ai import UserAI

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude.py")
FAKE_CMD = [sys.executable, FAKE]


@pytest.fixture(autouse=True)
def no_shared(monkeypatch, tmp_path):
    """Real per-user gateways, in a folder of this test, with the fake Claude Code program."""
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "system-signed-in"))
    monkeypatch.setattr(deps, "user_ai", UserAI(str(tmp_path / "claude_accounts"), deps.accounts, command=FAKE_CMD))
    yield


def _users(store, *emails):
    return [store.upsert_google_user(f"sub-{e}", e, e.split("@")[0], "", True) for e in emails]


def _sign_in_app(ua, user_id):
    """The fake program counts the app account as signed in when this file exists in its folder."""
    ua.gateway_for(user_id)  # makes the folder
    open(os.path.join(ua.root_dir, user_id, "signed-in"), "w").close()


def test_each_user_has_own_gateway_and_folder(tmp_path):
    accounts = AccountStore(str(tmp_path / "a.db"))
    a, b = _users(accounts, "a@example.com", "b@example.com")
    ua = UserAI(str(tmp_path / "claude_accounts"), accounts)
    ga, gb = ua.gateway_for(a.id), ua.gateway_for(b.id)
    assert ga is not gb and ga.claude_code is not gb.claude_code
    assert ua.gateway_for(a.id) is ga
    folder = os.path.join(str(tmp_path / "claude_accounts"), a.id)
    assert ga.claude_code.app_config_dir() == folder
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700
    assert gb.claude_code.app_config_dir() == os.path.join(str(tmp_path / "claude_accounts"), b.id)


def test_choice_saved_per_user_not_env(tmp_path, isolated_env):
    accounts = AccountStore(str(tmp_path / "a.db"))
    a, b = _users(accounts, "a@example.com", "b@example.com")
    root = str(tmp_path / "claude_accounts")
    ua = UserAI(root, accounts, command=FAKE_CMD)
    _sign_in_app(ua, a.id)
    ua.gateway_for(a.id).use_claude_subscription("app")
    assert accounts.get_ai_settings(a.id)["claude_account"] == "app"
    assert accounts.get_ai_settings(b.id) == {}
    assert not os.path.exists(isolated_env)
    again = UserAI(root, accounts, command=FAKE_CMD).gateway_for(a.id)
    assert again.claude_code.account == "app" and again.is_configured()
    assert again.active_provider_id == CLAUDE_CODE
    assert not UserAI(root, accounts, command=FAKE_CMD).gateway_for(b.id).is_configured()


def test_env_claude_account_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("ECHO_CLAUDE_ACCOUNT", "system")
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "a-real-looking-key-123456")
    accounts = AccountStore(str(tmp_path / "a.db"))
    (a,) = _users(accounts, "a@example.com")
    g = UserAI(str(tmp_path / "claude_accounts"), accounts).gateway_for(a.id)
    assert g.claude_code.account is None
    assert g.active_provider_id == CLAUDE_CODE
    assert g.api_keys == {}


def test_system_account_refused(user_client):
    c = user_client("sys-refused@example.com")
    res = c.post("/api/settings/claude/use", json={"account": "system"})
    assert res.status_code == 400
    assert res.json()["detail"] == "Sign in to your own Claude account."


def test_b_not_connected_gets_409_while_a_works(user_client, sample_pdf, books_db):
    from app.deps import require_ai
    from app.main import app

    app.dependency_overrides.pop(require_ai, None)  # the real gate
    ca = user_client("ready-a@example.com")
    cb = user_client("not-ready-b@example.com")
    a = deps.accounts.upsert_google_user("sub-ready-a@example.com", "ready-a@example.com", "a", "", True)
    _sign_in_app(deps.user_ai, a.id)
    deps.user_ai.gateway_for(a.id).use_claude_subscription("app")
    with open(sample_pdf, "rb") as f:
        data = f.read()
    ok = ca.post("/api/upload", files={"file": ("book.pdf", data, "application/pdf")})
    assert ok.status_code == 200, ok.text
    no = cb.post("/api/upload", files={"file": ("book.pdf", data, "application/pdf")})
    assert no.status_code == 409
    assert no.json()["detail"] == "Choose your AI to use Echo."


class _StubGateway:
    def make_guide(self, *a, **k):
        return {}

    def join_guides(self, *a, **k):
        return {}

    def check_against_guide(self, *a, **k):
        return []

    def cast_quotes(self, *a, **k):
        return {"characters": [], "quotes": []}, {}

    def choose_voice(self, *a, **k):
        return {}, {}


def test_agent_steps_use_owner_gateway(monkeypatch, sample_pdf, books_db, user_client):
    """Every agent step that calls Claude (guide, find with the summary check, fix, casting) runs on
    the book owner's gateway, never the requester's."""
    from app import config
    from app.services import guide as guide_service
    from app.services import text_layer
    from app.services.finding import chapter as finding_chapter

    a, b = _users(deps.accounts, "owner-a@example.com", "asker-b@example.com")
    seen = []

    def record(user_id):
        seen.append(user_id)
        return _StubGateway()

    monkeypatch.setattr(deps.user_ai, "gateway_for", record)
    text = "Hello there. A short chapter."
    monkeypatch.setattr(guide_service, "build_guide", lambda pdf, pages, title, scanned, make, join, usage: {"ok": True})
    monkeypatch.setattr(guide_service, "write_guide", lambda *a, **k: None)
    monkeypatch.setattr(guide_service, "is_current", lambda *a, **k: False)
    monkeypatch.setattr(guide_service, "read_guide", lambda *a, **k: {"summary": "A chapter.", "names": [], "terms": []})
    monkeypatch.setattr(text_layer, "pages_needing_ocr", lambda *a, **k: [])
    monkeypatch.setattr(deps.docling_service, "get_cached_markdown", lambda *a, **k: text)
    monkeypatch.setattr(config, "SUMMARY_FINDER", True)
    monkeypatch.setattr(deps, "find_chapter", lambda *a, **k: {"spots": [], "pages": []})

    def run_check(text_, guide, check, spots):
        check("piece", guide)  # the gateway method handed in is the one that gets called
        return {"spots": [], "pieces": 1, "skipped": 0, "usage": {}}

    monkeypatch.setattr(deps.summary_check, "run_check", run_check)
    monkeypatch.setattr(deps.book_agent, "write_if_owned", lambda bid, fn: True)

    chapter = Chapter(id="c1", index=0, title="One", start_page=1, end_page=1, word_count=3,
                      estimated_listening_minutes=1.0, preview_text="x", clean_script="Hello there.")
    book_id = "a0a0a0a0a0a0a0a0"
    meta = BookMetadata(book_id=book_id, filename="b.pdf", title="B", total_pages=1, total_chapters=1)
    entry = {"metadata": meta, "chapters": {"c1": chapter}, "file_path": sample_pdf, "cast_cache": {}}
    deps.store.put(book_id, entry, a.id)

    # B asks for A's book: refused before any AI is chosen.
    cb = user_client("asker-b@example.com")
    assert cb.post(f"/api/books/{book_id}/chapters/c1/agent/prepare").status_code == 404
    assert seen == []

    deps._guide_step(book_id, "c1")
    after_guide = len(seen)
    monkeypatch.setattr(finding_chapter, "read_sidecar", lambda *a, **k: None)
    deps._find_step(book_id, "c1")
    after_find = len(seen)
    fixed = []
    monkeypatch.setattr(finding_chapter, "read_sidecar", lambda *a, **k: {
        "version": finding_chapter.FIND_VERSION, "text_hash": finding_chapter.text_hash(text), "spots": []})
    monkeypatch.setattr(deps.fix_step, "read_log", lambda *a, **k: None)
    monkeypatch.setattr(deps.fix_step, "run_fix", lambda **k: fixed.append(k["llm"]))
    deps._fix_step(book_id, "c1")
    deps._voices_step(book_id, "c1")
    assert after_guide >= 1 and after_find > after_guide and fixed and isinstance(fixed[0], _StubGateway)
    assert len(seen) >= after_find + 2
    assert set(seen) == {a.id}


def test_book_without_owner_has_no_ai():
    with pytest.raises(RuntimeError, match="This book has no owner."):
        deps.ai_for_book("f0f0f0f0f0f0f0f0")


@pytest.mark.parametrize("path", ["/api/settings/provider", "/api/settings/api-key",
                                  "/api/settings/account/connect", "/api/settings/account/disconnect"])
def test_key_routes_removed(client, path):
    assert client.post(path, json={}).status_code in (404, 405)


def test_llm_status_needs_sign_in():
    from app.main import app

    assert TestClient(app).get("/api/llm/status").status_code == 401


def test_login_state_is_per_user(user_client):
    ca = user_client("login-a@example.com")
    cb = user_client("login-b@example.com")
    a = deps.accounts.upsert_google_user("sub-login-a@example.com", "login-a@example.com", "a", "", True)
    try:
        started = ca.post("/api/settings/claude/login", json={"confirm": True})
        assert started.status_code == 200, started.text
        assert started.json()["phase"] == "waiting"
        assert ca.get("/api/settings/claude/login").json()["phase"] == "waiting"
        other = cb.get("/api/settings/claude/login")
        assert other.status_code == 200
        assert other.json()["phase"] == "idle"
    finally:
        deps.user_ai.gateway_for(a.id).claude_code.cancel_login()


def test_every_api_route_needs_sign_in():
    import re

    from app.main import app

    assert not app.dependency_overrides
    c = TestClient(app)
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/auth/") or path.startswith("/api/voices"):
            continue
        url = re.sub(r"\{[^}]+\}", "x", path)
        for method in methods:
            res = c.request(method.upper(), url)
            assert res.status_code == 401, f"{method.upper()} {path} -> {res.status_code}"
            checked += 1
    assert checked > 20


def test_computer_sign_in_never_shown(user_client, tmp_path):
    (tmp_path / "system-signed-in").write_text("")  # the computer's own Claude Code is signed in
    body = user_client("no-peek@example.com").get("/api/settings/claude").json()
    assert body["system"] == {"signed_in": False, "plan": None, "email": None}
    assert body["selected"] is None and body["active"] is False


def test_per_user_gateway_refuses_key_providers(tmp_path):
    accounts = AccountStore(str(tmp_path / "a.db"))
    (a,) = _users(accounts, "keys@example.com")
    g = UserAI(str(tmp_path / "claude_accounts"), accounts).gateway_for(a.id)
    for call in (lambda: g.update_model_config("openai", api_key="sk-live-0123456789abcdef"),
                 lambda: g.verify_connection("openai", api_key="sk-live-0123456789abcdef"),
                 lambda: g.set_api_key("sk-live-0123456789abcdef", "openai")):
        with pytest.raises(ValueError, match="Sign in to your own Claude account."):
            call()
    assert g.active_provider_id == CLAUDE_CODE and accounts.get_ai_settings(a.id) == {}


def _engine(tmp_path, user_id):
    from app.services.claude_code import ClaudeCodeEngine

    eng = ClaudeCodeEngine(command=FAKE_CMD, app_config_dir=str(tmp_path / user_id), per_user=True)
    eng.command()  # resolve once, so a test can pretend how it was found
    return eng


def test_per_user_engines_never_share_a_folder_or_a_server_key(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-server-wide-0123456789")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "server-token-0123456789")
    _, env_a = _engine(tmp_path, "ua")._invocation("app")
    _, env_b = _engine(tmp_path, "ub")._invocation("app")
    assert env_a["CLAUDE_CONFIG_DIR"] != env_b["CLAUDE_CONFIG_DIR"]
    for env in (env_a, env_b):
        assert "ANTHROPIC_API_KEY" not in env and "ANTHROPIC_AUTH_TOKEN" not in env


def test_per_user_engine_refuses_the_computer_account(tmp_path):
    from app.services.claude_code import ClaudeCodeError

    with pytest.raises(ClaudeCodeError, match="Sign in to your own Claude account."):
        _engine(tmp_path, "ua")._invocation("system")


def test_per_user_engine_refused_through_wsl(tmp_path):
    """Through wsl.exe the app folder is one fixed path, so users would share one sign-in: refused."""
    from app.services.claude_code import ClaudeCodeError

    for uid in ("ua", "ub"):
        eng = _engine(tmp_path, uid)
        eng._via = "wsl"
        with pytest.raises(ClaudeCodeError, match="not supported when Claude Code runs through WSL"):
            eng._invocation("app")
        with pytest.raises(ClaudeCodeError, match="through WSL"):
            eng.start_login()
        assert eng.account_status("app", force=True)["signed_in"] is False


def test_wsl_login_is_409(user_client, monkeypatch):
    from app.services import claude_code

    monkeypatch.setattr(claude_code.ClaudeCodeEngine, "_resolve", lambda self: (setattr(self, "_via", "wsl"), ["wsl.exe"])[1])
    res = user_client("wsl-user@example.com").post("/api/settings/claude/login", json={"confirm": True})
    assert res.status_code == 409
    assert "through WSL" in res.json()["detail"]


def test_every_claude_call_is_recorded_for_its_user(tmp_path, monkeypatch):
    """The user's engine writes each call into that user's ledger, named by the label around it."""
    from app.services.usage_ledger import UsageLedger, label

    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "system-signed-in"))
    accounts = AccountStore(str(tmp_path / "a.db"))
    (a,) = _users(accounts, "a@example.com")
    ledger = UsageLedger(str(tmp_path / "usage"))
    ua = UserAI(str(tmp_path / "claude_accounts"), accounts, command=FAKE_CMD, ledger=ledger)
    _sign_in_app(ua, a.id)
    gateway = ua.gateway_for(a.id)
    gateway.use_claude_subscription("app")
    with label("b1", "c1", "guide"):
        gateway.claude_code.complete("system", "hello", json_mode=True)
    t = ledger.totals(a.id, book_id="b1")
    assert t["book"]["calls"] == 1 and t["book"]["tokens"] > 0
    assert t["today"]["calls"] == 1
