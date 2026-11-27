"""The signed-in user for a request."""
from fastapi import HTTPException, Request

from app import deps
from app.accounts import User

SESSION_COOKIE = "echo_session"


def current_user(request: Request) -> User:
    """Dependency: the user behind the session cookie, or 401."""
    user = deps.accounts.user_for_token(request.cookies.get(SESSION_COOKIE, ""))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to use Echo.")
    return user
