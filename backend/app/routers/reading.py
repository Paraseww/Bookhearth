"""Where the signed-in reader stopped in each of their books, saved on the account (any device, any time).

The reader keeps a copy in the browser and sends it here; each book's copy is merged with the saved one
(``reading_merge.merge``) and the merged copy comes back.
"""
import threading
from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, HTTPException

from app import deps
from app.accounts import User
from app.auth import current_user
from app.services.reading_merge import finished, merge

router = APIRouter()
_lock = threading.Lock()  # read-merge-write of one user's rows is not interleaved with another request's


@router.post("/api/reading/sync")
def sync_reading(body: Dict[str, Any] = Body(...), user: User = Depends(current_user)):  # noqa: B008
    """Merges the browser's copy of every book into the saved one; returns all of the user's books."""
    sent = body.get("books") if isinstance(body.get("books"), dict) else {}
    mine = {meta.book_id for meta in deps.store.list_books(user.id)}
    with _lock:
        saved = deps.accounts.get_reading(user.id)
        out = {}
        for book_id in mine:
            if book_id in sent or book_id in saved:
                merged = merge(saved.get(book_id), sent.get(book_id))
                if book_id in sent:
                    deps.accounts.put_reading(user.id, book_id, merged)
                if finished(merged):
                    deps.accounts.add_finished(user.id, book_id, *deps.store.author_and_words(book_id))
                out[book_id] = merged
    return {"books": out}


@router.put("/api/reading/{book_id}")
def put_reading(book_id: str, data: Dict[str, Any] = Body(...), user: User = Depends(current_user)):  # noqa: B008
    """Merges one book's copy into the saved one and returns the merged copy."""
    if deps.store.owner_of(book_id) != user.id:
        raise HTTPException(status_code=404, detail="Book not found")
    with _lock:
        merged = merge(deps.accounts.get_reading(user.id).get(book_id), data)
        deps.accounts.put_reading(user.id, book_id, merged)
        if finished(merged):
            deps.accounts.add_finished(user.id, book_id, *deps.store.author_and_words(book_id))
    return merged
