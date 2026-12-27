"""Achievements: what earns one, its day, what stays, and the avatars they bring."""
import datetime
import sqlite3
from types import SimpleNamespace

import pytest
from conftest import TEST_USER

from app import deps
from app.accounts import AccountStore
from app.models import BookMetadata, Chapter
from app.services import achievements
from app.store import BookStore

ME = TEST_USER.id


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    store = AccountStore(str(tmp_path / "accounts.db"))
    monkeypatch.setattr(deps, "accounts", store)
    monkeypatch.setattr(achievements, "NIGHT_ENDS", 0)
    return store


def finish(accounts, n, author=None, words=None, at=None):
    accounts.add_finished(ME, f"b{n}", author, words)
    if at is not None:
        with sqlite3.connect(accounts.db_path) as con:
            con.execute("UPDATE finished_books SET at = ? WHERE book_id = ?", (at, f"b{n}"))


def earned(client):
    return {a["id"]: a["at"] for a in client.get("/api/profile/achievements").json()["achievements"] if a["at"] is not None}


def test_nothing_earned_at_first(client, accounts):
    got = client.get("/api/profile/achievements").json()["achievements"]
    assert [a["id"] for a in got] == list(achievements.ACHIEVEMENTS)
    assert all(a["at"] is None and a["now"] == 0 for a in got)


def test_books_bring_their_own_day(client, accounts):
    for n in range(5):
        finish(accounts, n, at=1000.0 + n)
    assert earned(client) == {"book_1": 1000.0, "book_5": 1004.0}


def test_hours(client, accounts):
    accounts.add_listened(ME, 3599)
    assert earned(client) == {}
    accounts.add_listened(ME, 1)
    assert set(earned(client)) == {"hour_1"}
    ten = next(a for a in client.get("/api/profile/achievements").json()["achievements"] if a["id"] == "hour_10")
    assert (ten["now"], ten["goal"], ten["at"]) == (1, 10, None)


def test_five_different_authors(client, accounts):
    for n, author in enumerate(["Mark Twain", " mark  twain ", "Unknown", "Various", None, "", "A", "B", "C"]):
        finish(accounts, n, author)
    assert "explorer" not in earned(client)
    finish(accounts, 20, "D")
    assert "explorer" in earned(client)


def test_a_very_long_book(client, accounts):
    finish(accounts, 1, words=104_999)
    assert "long_journey" not in earned(client)
    finish(accounts, 2, words=105_000)
    assert "long_journey" in earned(client)


def test_ten_notes_stay_earned_when_the_notes_go(client, accounts):
    accounts.put_reading(ME, "a", {"highlights": [{}] * 6, "notes": {"c1": {}}})
    accounts.put_reading(ME, "b", {"chapter_notes": [{}] * 2})
    assert "note_taker" not in earned(client)
    accounts.put_reading(ME, "b", {"chapter_notes": [{}] * 3})
    day = earned(client)["note_taker"]
    accounts.delete_reading("a")
    assert earned(client)["note_taker"] == day


@pytest.mark.parametrize("hour, owl", [(23, False), (0, True), (3, True), (4, False)])
def test_night_owl(client, accounts, monkeypatch, hour, owl):
    monkeypatch.setattr(achievements, "NIGHT_ENDS", 4)
    clock = SimpleNamespace(datetime=SimpleNamespace(now=lambda: datetime.datetime(2026, 12, 28, hour, 10)))
    monkeypatch.setattr("app.routers.profile.datetime", clock)
    client.post("/api/profile/listened", json={"seconds": 15})
    assert ("night_owl" in earned(client)) is owl


def test_a_new_one_is_told_until_it_is_seen(client, accounts):
    finish(accounts, 1)
    assert client.get("/api/profile").json()["new_achievements"] == ["book_1"]
    assert client.get("/api/profile").json()["new_achievements"] == ["book_1"]
    assert client.post("/api/profile/achievements/seen", json={"ids": ["book_1", "nonsense"]}).json()["new_achievements"] == []
    assert "book_1" in earned(client)


def test_an_avatar_to_win_cannot_be_chosen_before(client, accounts):
    assert client.put("/api/profile", json={"avatar": "dragon"}).status_code == 422
    for n in range(5):
        finish(accounts, n)
    assert client.get("/api/profile").json()["rewards"] == ["dragon"]
    assert client.put("/api/profile", json={"avatar": "dragon"}).json()["avatar"] == "dragon"
    assert client.put("/api/profile", json={"avatar": "whale"}).status_code == 422


def test_an_older_file_gets_the_new_columns(tmp_path):
    path = str(tmp_path / "accounts.db")
    with sqlite3.connect(path) as con:
        con.execute("CREATE TABLE finished_books (user_id TEXT NOT NULL, book_id TEXT NOT NULL, at REAL, PRIMARY KEY (user_id, book_id))")
        con.execute("INSERT INTO finished_books VALUES ('u', 'b', 5)")
    store = AccountStore(path)
    assert store.get_finished("u") == [{"at": 5, "author": None, "words": None}]
    store.add_finished("u", "b", "Twain", 9)
    assert store.get_finished("u") == [{"at": 5, "author": "Twain", "words": 9}]


def test_only_real_chapters_make_a_book_long(tmp_path):
    def chapter(n, kind, words):
        return Chapter(id=f"c{n}", index=n, title="t", start_page=1, end_page=1, word_count=words, estimated_listening_minutes=1,
                       preview_text="", kind=kind)
    path = str(tmp_path / "library.json")
    store = BookStore(None, None, str(tmp_path), manifest_path=path)
    meta = BookMetadata(book_id="b", filename="b.pdf", title="B", author="Twain", total_pages=1, total_chapters=2)
    store.put("b", {"metadata": meta, "file_path": "", "chapters": {"c1": chapter(1, "chapter", 100), "c2": chapter(2, "back", 900)}}, ME)
    assert store.author_and_words("b") == ("Twain", 100)
    assert BookStore(None, None, str(tmp_path), manifest_path=path).author_and_words("b") == ("Twain", 100)  # after a restart
    assert store.author_and_words("gone") == (None, None)
