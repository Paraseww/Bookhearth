import sqlite3

import pytest

from readers import add_reader

from app.accounts import AccountStore, SeveralReaders


def make(tmp_path):
    return AccountStore(str(tmp_path / "accounts.db"))


OLD_LIBRARY = """
CREATE TABLE users (id TEXT PRIMARY KEY, google_sub TEXT UNIQUE NOT NULL, email TEXT, name TEXT, picture TEXT,
    email_verified INTEGER, created_at REAL, last_seen REAL, ai_settings TEXT);
CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id TEXT, created_at REAL, expires_at REAL, renewed_at REAL);
CREATE TABLE reading (user_id TEXT NOT NULL, book_id TEXT NOT NULL, data TEXT NOT NULL, updated_at REAL, PRIMARY KEY (user_id, book_id));
CREATE TABLE prefs (user_id TEXT PRIMARY KEY, data TEXT NOT NULL);
INSERT INTO users VALUES ('u1', '1234', 'me@example.com', 'Me', 'http://pic', 1, 5.0, 6.0, '{"claude_account": "app"}');
INSERT INTO sessions VALUES ('h', 'u1', 5.0, 9e9, 5.0);
INSERT INTO reading VALUES ('u1', 'book-1', '{"best": 71}', 6.0);
INSERT INTO prefs VALUES ('u1', '{"ai_auto": false}');
"""


def test_a_library_from_the_website_time_opens_with_everything_in_it(tmp_path):
    with sqlite3.connect(tmp_path / "accounts.db") as con:
        con.executescript(OLD_LIBRARY)
    store = make(tmp_path)
    reader = store.local_reader()
    assert (reader.id, reader.name) == ("u1", "Me")
    assert store.get_reading("u1") == {"book-1": {"best": 71}}
    assert store.get_ai_settings("u1") == {"claude_account": "app"}
    assert store.get_prefs("u1") == {"ai_auto": False, "character_voices": True}


def test_a_new_pc_gets_its_own_reader(tmp_path):
    store = make(tmp_path)
    reader = store.local_reader()
    assert reader.id
    assert make(tmp_path).local_reader() == reader  # the next start: the same one


def test_several_readers_are_never_guessed_between(tmp_path):
    store = make(tmp_path)
    add_reader(store, "s1"), add_reader(store, "s2")
    with pytest.raises(SeveralReaders):
        store.local_reader()


def test_ai_settings_round_trip_per_user(tmp_path):
    store = make(tmp_path)
    a = add_reader(store, "s1")
    b = add_reader(store, "s2")
    assert store.get_ai_settings(a.id) == {}
    assert store.get_ai_settings("unknown") == {}
    store.set_ai_settings(a.id, {"claude_account": "app", "model": "x"})
    store.set_ai_settings("unknown", {"a": 1})
    assert store.get_ai_settings(a.id) == {"claude_account": "app", "model": "x"}
    assert store.get_ai_settings(b.id) == {}


def test_accounts_db_is_private(tmp_path):
    import os
    import stat

    from app.accounts import AccountStore

    path = tmp_path / "accounts.db"
    AccountStore(str(path))
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
