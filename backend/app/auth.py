"""The reader of this computer, and which books are theirs."""
import re
from typing import Optional

from fastapi import Depends, HTTPException, Request

from app import deps
from app.accounts import User


def current_user() -> User:
    """Dependency: the one reader of this computer."""
    return deps.accounts.local_reader()


def owns_path_book(request: Request, user: User = Depends(current_user)) -> None:  # noqa: B008
    """Dependency: a ``book_id`` in the path must belong to the reader, else 404."""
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
    """Dependency: an audio file must belong to one of the reader's books, else 404."""
    book_id = audio_book_id(filename)
    if book_id is None or deps.store.owner_of(book_id) != user.id:
        raise HTTPException(status_code=404, detail="Audio file not found")
