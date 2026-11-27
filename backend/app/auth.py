"""The signed-in user for a request."""
import re
from typing import Optional

from fastapi import Depends, HTTPException, Request

from app import deps
from app.accounts import User

SESSION_COOKIE = "echo_session"


def current_user(request: Request) -> User:
    """Dependency: the user behind the session cookie, or 401."""
    user = deps.accounts.user_for_token(request.cookies.get(SESSION_COOKIE, ""))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to use Echo.")
    return user


def owns_path_book(request: Request, user: User = Depends(current_user)) -> None:  # noqa: B008
    """Dependency: a ``book_id`` in the path must belong to the signed-in user, else 404."""
    # Book routes must name their path parameter ``book_id``, or this check does not see them.
    book_id = request.path_params.get("book_id")
    if book_id is not None and deps.store.owner_of(book_id) != user.id:
        raise HTTPException(status_code=404, detail="Book not found")


_AUDIO_BOOK = re.compile(r"audio_(?:cinematic_)?([0-9a-f]{16})_")


def audio_book_id(filename: str) -> Optional[str]:
    """The book id inside an audio file name, or ``None`` when it has no valid one."""
    match = _AUDIO_BOOK.match(filename)
    return match.group(1) if match else None


def owns_audio_file(filename: str, user: User = Depends(current_user)) -> None:  # noqa: B008
    """Dependency: an audio file must belong to one of the signed-in user's books, else 404."""
    book_id = audio_book_id(filename)
    if book_id is None or deps.store.owner_of(book_id) != user.id:
        raise HTTPException(status_code=404, detail="Audio file not found")
