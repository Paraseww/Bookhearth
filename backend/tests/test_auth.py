"""Google sign-in, sessions and the current_user dependency (Google itself is faked)."""
import pytest
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient

from app import config, deps
from app.auth import SESSION_COOKIE
from app.main import app
from app.routers import auth as auth_router

USERINFO = {"sub": "g-123", "email": "ann@example.com", "name": "Ann", "picture": "http://p/x.png",
            "email_verified": True}


@pytest.fixture
def web(signed_in, monkeypatch):
    monkeypatch.setattr(auth_router, "GOOGLE_CLIENT_ID", "cid")

    seen = {}

    async def redirect(request, redirect_uri, **kw):
        seen["uri"] = redirect_uri
        return RedirectResponse("https://accounts.google.com/o/oauth2/auth?x", status_code=302)

    async def token(request):
        return {"userinfo": dict(USERINFO)}

    monkeypatch.setattr(auth_router.oauth.google, "authorize_redirect", redirect)
    monkeypatch.setattr(auth_router.oauth.google, "authorize_access_token", token)
    with TestClient(app, follow_redirects=False) as c:
        c.seen = seen
        yield c


def test_login_redirects_to_google(web):
    r = web.get("/api/auth/google/login")
    assert r.status_code == 302
    assert r.headers["location"].startswith("https://accounts.google.com/")
    assert web.seen["uri"] == f"{config.PUBLIC_URL}/api/auth/google/callback"


def test_login_not_set_up_redirects_with_notice(web, monkeypatch):
    monkeypatch.setattr(auth_router, "GOOGLE_CLIENT_ID", "")
    r = web.get("/api/auth/google/login")
    assert r.status_code == 302
    assert r.headers["location"] == f"{config.FRONTEND_URL}/?signin=not_set_up"


def test_callback_creates_user_and_cookie(web):
    r = web.get("/api/auth/google/callback")
    assert r.status_code == 302
    assert r.headers["location"] == f"{config.FRONTEND_URL}/"
    cookie = next(h for h in r.headers.get_list("set-cookie") if h.startswith(SESSION_COOKIE + "="))
    assert "httponly" in cookie.lower() and "samesite=lax" in cookie.lower()
    me = web.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert set(body) == {"id", "name", "email", "picture"}
    assert body["name"] == "Ann" and body["email"] == "ann@example.com"


def test_callback_error_redirects_failed(web, monkeypatch):
    r = web.get("/api/auth/google/callback?error=access_denied")
    assert r.status_code == 302 and r.headers["location"] == f"{config.FRONTEND_URL}/?signin=failed"

    async def boom(request):
        raise RuntimeError("exchange failed")

    monkeypatch.setattr(auth_router.oauth.google, "authorize_access_token", boom)
    r = web.get("/api/auth/google/callback")
    assert r.status_code == 302 and r.headers["location"] == f"{config.FRONTEND_URL}/?signin=failed"
    assert web.get("/api/auth/me").status_code == 401


def test_me_401_signed_out(web):
    assert web.get("/api/auth/me").status_code == 401


def test_bad_cookies_401(web):
    web.cookies.set(SESSION_COOKIE, "garbage")
    r = web.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["detail"] == "Sign in to use Echo."

    user = deps.accounts.upsert_google_user("g-exp", "e@example.com", "E", "", True)
    token = deps.accounts.create_session(user.id, now=1.0)  # long expired
    web.cookies.set(SESSION_COOKIE, token)
    assert web.get("/api/auth/me").status_code == 401

    token = deps.accounts.create_session(user.id)
    web.cookies.set(SESSION_COOKIE, token)
    assert web.get("/api/auth/me").status_code == 200
    deps.accounts.delete_session(token)
    r = web.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["detail"] == "Sign in to use Echo."


def test_logout_kills_session(web):
    web.get("/api/auth/google/callback")
    token = web.cookies.get(SESSION_COOKIE)
    r = web.post("/api/auth/logout")
    assert r.status_code == 204
    assert deps.accounts.user_for_token(token) is None
    assert web.get("/api/auth/me").status_code == 401
    assert web.post("/api/auth/logout").status_code == 204  # also when signed out


def test_same_google_account_twice_same_id(web):
    web.get("/api/auth/google/callback")
    first = web.get("/api/auth/me").json()["id"]
    web.cookies.clear()
    web.get("/api/auth/google/callback")
    assert web.get("/api/auth/me").json()["id"] == first


def test_user_client_is_really_signed_in(user_client):
    c = user_client("zed@example.com")
    assert c.get("/api/auth/me").json()["email"] == "zed@example.com"


def test_me_reissues_session_cookie(web):
    web.get("/api/auth/google/callback")
    token = web.cookies.get(SESSION_COOKIE)
    r = web.get("/api/auth/me")
    cookie = next(h for h in r.headers.get_list("set-cookie") if h.startswith(SESSION_COOKIE + "="))
    assert f"{SESSION_COOKIE}={token}" in cookie
    assert "Max-Age=2592000" in cookie
    assert "httponly" in cookie.lower() and "samesite=lax" in cookie.lower() and "Path=/" in cookie
    assert "secure" not in cookie.lower()


def test_me_cookie_secure_when_configured(web, monkeypatch):
    web.get("/api/auth/google/callback")
    monkeypatch.setattr(auth_router, "SECURE_COOKIES", True)
    r = web.get("/api/auth/me")
    cookie = next(h for h in r.headers.get_list("set-cookie") if h.startswith(SESSION_COOKIE + "="))
    assert "secure" in cookie.lower()


def test_login_google_unreachable_redirects_failed(web, monkeypatch):
    async def boom(request, redirect_uri, **kw):
        raise RuntimeError("cannot reach google")

    monkeypatch.setattr(auth_router.oauth.google, "authorize_redirect", boom)
    r = web.get("/api/auth/google/login")
    assert r.status_code == 302 and r.headers["location"] == f"{config.FRONTEND_URL}/?signin=failed"
