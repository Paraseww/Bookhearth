"""Books finished this year, and the chapters the profile needs from closed books."""
import datetime
from types import SimpleNamespace

import pytest
from conftest import TEST_USER

from app import deps
from app.accounts import AccountStore
from app.store import BookStore


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    store = AccountStore(str(tmp_path / "accounts.db"))
    monkeypatch.setattr(deps, "accounts", store)
    return store


def _finished(accounts, *days):
    with accounts._connect() as con:
        for n, day in enumerate(days):
            at = datetime.datetime.combine(day, datetime.time(12)).timestamp()
            con.execute("INSERT INTO finished_books (user_id, book_id, at) VALUES (?, ?, ?)", (TEST_USER.id, f"b{n}", at))


def test_books_of_this_year_and_of_all_years(client, accounts):
    year = datetime.date.today().year
    _finished(accounts, datetime.date(year - 1, 12, 31), datetime.date(year, 1, 1), datetime.date(year, 1, 2))
    answer = client.get("/api/profile").json()
    assert (answer["books_finished"], answer["books_this_year"]) == (3, 2)


def _chapter(name, kind="chapter", words=1000, number=None):
    return {"id": name, "title": name.upper(), "kind": kind, "word_count": words, "chapter_number": number, "text": "long"}


def test_chapters_of_closed_and_open_books(tmp_path):
    store = BookStore(None, None, upload_dir=str(tmp_path / "uploads"))
    store._records = {
        "closed": {"owner_id": "me", "chapters": [_chapter("a", number=1), _chapter("n", "back", 50)]},
        "open": {"owner_id": "me", "chapters": [_chapter("old")]},
        "other": {"owner_id": "someone", "chapters": [_chapter("x")]},
        "empty": {"owner_id": "me"},
    }
    store.books["open"] = {"chapters": {"c": SimpleNamespace(model_dump=lambda: _chapter("new", words=7))}}
    got = store.shelf_chapters("me")
    assert set(got) == {"closed", "open", "empty"}
    assert got["closed"][0] == {"id": "a", "title": "A", "chapter_number": 1, "kind": "chapter", "word_count": 1000}
    assert got["open"] == [{"id": "new", "title": "NEW", "chapter_number": None, "kind": "chapter", "word_count": 7}]
    assert got["empty"] == []


def test_the_profile_gives_the_chapters(client, accounts, monkeypatch):
    monkeypatch.setattr(deps.store, "shelf_chapters", lambda user_id: {"b": [
        {"id": "a", "title": "A", "chapter_number": None, "kind": "chapter", "word_count": 5}]} if user_id == TEST_USER.id else {})
    assert client.get("/api/profile/chapters").json()["b"][0]["title"] == "A"
