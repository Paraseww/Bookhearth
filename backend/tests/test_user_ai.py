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
    assert no.json()["detail"] == "Connect Claude to use Echo."


class _StubGateway:
    def make_guide(self, *a, **k):
        return {}

    def join_guides(self, *a, **k):
        return {}

    def cast_dialogue_segments(self, text):
        return {"segments": []}


def test_agent_steps_use_owner_gateway(monkeypatch, sample_pdf, books_db):
    from app.services import guide as guide_service
    from app.services import text_layer

    a, b = _users(deps.accounts, "owner-a@example.com", "asker-b@example.com")
    seen = []

    def record(user_id):
        seen.append(user_id)
        return _StubGateway()

    monkeypatch.setattr(deps.user_ai, "gateway_for", record)
    monkeypatch.setattr(guide_service, "build_guide", lambda pdf, pages, title, scanned, make, join, usage: {"ok": True})
    monkeypatch.setattr(guide_service, "write_guide", lambda *a, **k: None)
    monkeypatch.setattr(guide_service, "is_current", lambda *a, **k: False)
    monkeypatch.setattr(text_layer, "pages_needing_ocr", lambda *a, **k: [])
    chapter = Chapter(id="c1", index=0, title="One", start_page=1, end_page=1, word_count=3,
                      estimated_listening_minutes=1.0, preview_text="x", clean_script="Hello there.")
    book_id = "a0a0a0a0a0a0a0a0"
    meta = BookMetadata(book_id=book_id, filename="b.pdf", title="B", total_pages=1, total_chapters=1)
    entry = {"metadata": meta, "chapters": {"c1": chapter}, "file_path": sample_pdf, "cast_cache": {}}
    deps.store.put(book_id, entry, a.id)
    monkeypatch.setattr(deps.book_agent, "write_if_owned", lambda bid, fn: True)
    deps._guide_step(book_id, "c1")
    deps.get_or_create_cast(book_id, entry, chapter)
    assert seen and set(seen) == {a.id}
    assert b.id not in seen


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
