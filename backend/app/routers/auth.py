"""Google sign-in, sign-out and "who am I"."""
import logging

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse

from app import deps
from app.accounts import SESSION_DAYS, User
from app.auth import SESSION_COOKIE, current_user
from app.config import (
    FRONTEND_URL,
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    PUBLIC_URL,
    SECURE_COOKIES,
)

logger = logging.getLogger("echo.auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])

oauth = OAuth()
oauth.register(
    "google",
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=SECURE_COOKIES,
        path="/",
    )


def on_sign_in(user: User) -> None:
    """Hook run after a successful sign-in (before the redirect)."""
    if deps.accounts.first_user_id() == user.id:
        deps.store.claim_unowned(user.id)


def _failed() -> RedirectResponse:
    return RedirectResponse(f"{FRONTEND_URL}/?signin=failed", status_code=302)


@router.get("/google/login")
async def google_login(request: Request):
    if not GOOGLE_CLIENT_ID:
        return RedirectResponse(f"{FRONTEND_URL}/?signin=not_set_up", status_code=302)
    try:
        return await oauth.google.authorize_redirect(request, f"{PUBLIC_URL}/api/auth/google/callback")
    except Exception:
        logger.exception("Could not start Google sign-in")
        return _failed()


@router.get("/google/callback")
async def google_callback(request: Request):
    if request.query_params.get("error"):
        return _failed()
    try:
        token = await oauth.google.authorize_access_token(request)
        info = token["userinfo"]
        user = deps.accounts.upsert_google_user(
            info["sub"],
            info.get("email", ""),
            info.get("name", ""),
            info.get("picture", ""),
            bool(info.get("email_verified", False)),
        )
        on_sign_in(user)
        session_token = deps.accounts.create_session(user.id)
    except Exception:
        logger.exception("Google sign-in failed")
        return _failed()
    response = RedirectResponse(f"{FRONTEND_URL}/", status_code=302)
    _set_session_cookie(response, session_token)
    return response


@router.get("/me")
def me(request: Request, response: Response, user: User = Depends(current_user)):  # noqa: B008
    # Called on every page load: re-issue the cookie so the 30 days slide with use.
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        _set_session_cookie(response, token)
    return {"id": user.id, "name": user.name, "email": user.email, "picture": user.picture}


@router.post("/logout", status_code=204)
def logout(request: Request):
    deps.accounts.delete_session(request.cookies.get(SESSION_COOKIE, ""))
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=SECURE_COOKIES)
    return response
