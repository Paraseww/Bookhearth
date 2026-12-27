"""Favourite books, shown in the reader's profile."""
from types import SimpleNamespace

import pytest
from conftest import TEST_USER

from app import deps
from app.accounts import AccountStore


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    store = AccountStore(str(tmp_path / "accounts.db"))
    monkeypatch.setattr(deps, "accounts", store)
    monkeypatch.setattr(deps.store, "owner_of", lambda book_id: TEST_USER.id if book_id in ("a", "b") else None)
    return store


def _set(client, book, on):
    return client.put(f"/api/profile/favourites/{book}", json={"on": on})


def test_the_newest_favourite_comes_first(client, accounts):
    assert _set(client, "a", True).json()["favourites"] == ["a"]
    assert _set(client, "b", True).json()["favourites"] == ["b", "a"]
    assert client.get("/api/profile").json()["favourites"] == ["b", "a"]


def test_adding_again_keeps_its_place_and_it_can_be_taken_out(client, accounts):
    for book in ("a", "b", "a"):
        _set(client, book, True)
    assert client.get("/api/profile").json()["favourites"] == ["b", "a"]
    assert _set(client, "b", False).json()["favourites"] == ["a"]
    assert _set(client, "b", False).json()["favourites"] == ["a"]


def test_a_book_the_reader_does_not_have_is_refused(user_client, accounts):
    reader = user_client("a@example.com")  # with the real check of whose book it is
    assert _set(reader, "other", True).status_code == 404
    assert reader.get("/api/profile").json()["favourites"] == []


def test_a_favourite_earns_nothing_and_makes_no_profile(client, accounts):
    answer = _set(client, "a", True).json()
    assert answer["new_achievements"] == [] and answer["saved"] is False and answer["books_finished"] == 0


def test_a_removed_book_leaves_the_favourites(client, accounts, monkeypatch):
    _set(client, "a", True)
    _set(client, "b", True)
    monkeypatch.setattr(deps.store, "delete", lambda book_id: True)
    monkeypatch.setattr("app.routers.books.book_agent", SimpleNamespace(stop=lambda book_id: None))
    assert client.delete("/api/books/a").status_code == 204
    assert client.get("/api/profile").json()["favourites"] == ["b"]
