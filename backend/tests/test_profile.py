"""The reader's profile: name, avatar, books finished and time listened."""
import sqlite3
from types import SimpleNamespace

import pytest
from conftest import TEST_USER

from app import deps
from app.accounts import AccountStore

NEW = {"saved": False, "name": "", "avatar": "fox", "books_finished": 0, "books_this_year": 0, "listened_seconds": 0,
       "new_achievements": [], "rewards": [], "favourites": [], "daily_seconds": 0}


def _spot(percent, at=100.0, **extra):
    return {"chapter_id": "c1", "para": 3, "snippet": "x", "percent": percent, "at": at, **extra}


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    store = AccountStore(str(tmp_path / "accounts.db"))
    monkeypatch.setattr(deps, "accounts", store)
    monkeypatch.setattr("app.services.achievements.NIGHT_ENDS", 0)  # these tests may run at night
    return store


@pytest.fixture
def my_books(monkeypatch):
    """The test reader owns the books "a" and "b"."""
    monkeypatch.setattr(deps.store, "list_books", lambda user_id: [SimpleNamespace(book_id="a"), SimpleNamespace(book_id="b")])
    monkeypatch.setattr(deps.store, "owner_of", lambda book_id: TEST_USER.id)


def test_a_new_reader_has_an_empty_profile(client, accounts):
    assert client.get("/api/profile").json() == NEW


def test_name_and_avatar_are_kept(client, accounts):
    sent = client.put("/api/profile", json={"name": "  Para \n Sewwandi ", "avatar": "owl"})
    assert sent.json() == {**NEW, "saved": True, "name": "Para Sewwandi", "avatar": "owl"}
    assert client.put("/api/profile", json={"avatar": "cat"}).json()["name"] == "Para Sewwandi"
    assert client.get("/api/profile").json()["avatar"] == "cat"


def test_the_name_may_be_left_empty_and_is_never_long(client, accounts):
    assert client.put("/api/profile", json={"name": "  "}).json() == {**NEW, "saved": True}
    assert client.put("/api/profile", json={"name": "x" * 90}).json()["name"] == "x" * 30


def test_an_unknown_avatar_is_refused(client, accounts):
    assert client.put("/api/profile", json={"avatar": "griffin"}).status_code == 422
    assert client.get("/api/profile").json() == NEW


def test_listened_time_adds_up_without_making_a_profile(client, accounts):
    client.post("/api/profile/listened", json={"seconds": 30})
    assert client.post("/api/profile/listened", json={"seconds": 12.5}).json() == {**NEW, "listened_seconds": 42.5, "daily_seconds": 42.5}


@pytest.mark.parametrize("seconds", [0, -5, 4000, "x", None])
def test_impossible_listened_times_are_refused(client, accounts, seconds):
    assert client.post("/api/profile/listened", json={"seconds": seconds}).status_code == 422
    assert client.get("/api/profile").json()["listened_seconds"] == 0


def test_a_finished_book_counts_once_and_stays(client, accounts, my_books):
    client.put("/api/reading/a", json={"here": _spot(80)})
    assert client.get("/api/profile").json()["books_finished"] == 0
    client.put("/api/reading/a", json={"here": _spot(99.5, at=200)})
    client.put("/api/reading/a", json={"here": _spot(100, at=300)})
    client.put("/api/reading/b", json={"audio": _spot(100, done=True)})
    assert client.get("/api/profile").json()["books_finished"] == 2
    client.put("/api/reading/a", json={"restart": 400})  # Read again
    accounts.delete_reading("b")  # the book is removed
    assert client.get("/api/profile").json()["books_finished"] == 2


def test_books_finished_before_the_profile_existed_count(client, accounts, my_books):
    accounts.put_reading(TEST_USER.id, "a", {"here": _spot(100)})
    client.post("/api/reading/sync", json={"books": {}})  # every start of Echo does this
    assert client.get("/api/profile").json()["books_finished"] == 1


def test_a_damaged_profile_starts_again(tmp_path):
    path = str(tmp_path / "accounts.db")
    store = AccountStore(path)
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO profile (user_id, name, avatar, listened) VALUES ('u', NULL, 'griffin', NULL)")
    assert store.get_profile("u") == {k: v for k, v in {**NEW, "saved": True}.items() if k not in ("new_achievements", "rewards", "favourites", "daily_seconds", "books_this_year")}
