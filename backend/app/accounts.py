"""The reader of this computer: their choices and their places in books, kept in a small SQLite file."""

import json
import os
import sqlite3
import time
import uuid
from dataclasses import dataclass

@dataclass(frozen=True)
class User:
    id: str
    name: str


class SeveralReaders(Exception):
    """More than one reader is stored, so Echo can't know whose books to show."""


class AccountStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        with self._connect() as con:
            # Some columns are from the time Echo was a website (Google sign-in); the libraries of that time still open.
            con.execute(
                "CREATE TABLE IF NOT EXISTS users ("
                "id TEXT PRIMARY KEY, google_sub TEXT UNIQUE NOT NULL, email TEXT, name TEXT, "
                "picture TEXT, email_verified INTEGER, created_at REAL, last_seen REAL, ai_settings TEXT)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS reading ("
                "user_id TEXT NOT NULL, book_id TEXT NOT NULL, data TEXT NOT NULL, updated_at REAL, "
                "PRIMARY KEY (user_id, book_id))"
            )
            con.execute("CREATE TABLE IF NOT EXISTS prefs (user_id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        try:
            os.chmod(db_path, 0o600)  # best effort: not every platform has chmod
        except OSError:
            pass

    def _connect(self):
        # A fresh connection per call; `with` commits, closing() releases the file.
        return closing_connection(self.db_path)

    def local_reader(self) -> User:
        """The one reader of this computer: the one already stored, or a new one on a new computer."""
        with self._connect() as con:
            rows = con.execute("SELECT id, name FROM users LIMIT 2").fetchall()
            if len(rows) > 1:
                raise SeveralReaders
            if rows:
                return User(rows[0][0], rows[0][1] or "")
            now = time.time()
            reader = User(uuid.uuid4().hex, "Reader")
            con.execute("INSERT INTO users (id, google_sub, name, created_at, last_seen) VALUES (?, 'local', ?, ?, ?)",
                        (reader.id, reader.name, now, now))
            return reader

    def get_ai_settings(self, user_id: str) -> dict:
        with self._connect() as con:
            row = con.execute("SELECT ai_settings FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or not row[0]:
            return {}
        try:
            data = json.loads(row[0])
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def set_ai_settings(self, user_id: str, settings: dict) -> None:
        with self._connect() as con:
            con.execute("UPDATE users SET ai_settings = ? WHERE id = ?", (json.dumps(settings), user_id))


    # -- the reader's Echo choices (prepare with Claude automatically, character voices) -----------------
    PREF_DEFAULTS = {"ai_auto": True, "character_voices": True}

    def get_prefs(self, user_id: str) -> dict:
        with self._connect() as con:
            row = con.execute("SELECT data FROM prefs WHERE user_id = ?", (user_id,)).fetchone()
        try:
            saved = json.loads(row[0]) if row else {}
        except ValueError:
            saved = {}
        return {k: bool(saved.get(k, v)) for k, v in self.PREF_DEFAULTS.items()}

    def set_prefs(self, user_id: str, changes: dict) -> dict:
        prefs = self.get_prefs(user_id)
        prefs.update({k: bool(v) for k, v in changes.items() if k in self.PREF_DEFAULTS and v is not None})
        with self._connect() as con:
            con.execute("INSERT INTO prefs (user_id, data) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET data = excluded.data",
                        (user_id, json.dumps(prefs)))
        return prefs

    # -- where each reader stopped in each book (marks, listening spot, last chapter) ------------------
    def get_reading(self, user_id: str) -> dict:
        """{book_id: reading data} of one user."""
        with self._connect() as con:
            rows = con.execute("SELECT book_id, data FROM reading WHERE user_id = ?", (user_id,)).fetchall()
        out = {}
        for book_id, data in rows:
            try:
                out[book_id] = json.loads(data)
            except (TypeError, ValueError):
                continue
        return out

    def put_reading(self, user_id: str, book_id: str, data: dict) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT INTO reading (user_id, book_id, data, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, book_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                (user_id, book_id, json.dumps(data), time.time()),
            )

    def delete_reading(self, book_id: str) -> None:
        with self._connect() as con:
            con.execute("DELETE FROM reading WHERE book_id = ?", (book_id,))


class closing_connection:
    """Context manager: open a connection, commit on success, always close."""

    def __init__(self, path: str):
        self._con = sqlite3.connect(path, timeout=10)

    def __enter__(self):
        return self._con

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self._con.commit()
            else:
                self._con.rollback()
        finally:
            self._con.close()
        return False
