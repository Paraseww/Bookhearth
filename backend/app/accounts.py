"""Users and sessions for Echo, kept in a small SQLite file.

Only the SHA-256 of a session token is stored; the raw token lives in the cookie.
"""

import hashlib
import json
import os
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Optional

SESSION_DAYS = 30
_DAY = 86400.0
_SLIDE_AFTER = _DAY  # renew a session at most once a day


@dataclass(frozen=True)
class User:
    id: str
    google_sub: str
    email: str
    name: str
    picture: str
    email_verified: bool


_COLUMNS = "id, google_sub, email, name, picture, email_verified"


def _user(row) -> User:
    return User(row[0], row[1], row[2] or "", row[3] or "", row[4] or "", bool(row[5]))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SeveralReaders(Exception):
    """More than one reader is stored, so Echo can't know whose books to show."""


class AccountStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        with self._connect() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS users ("
                "id TEXT PRIMARY KEY, google_sub TEXT UNIQUE NOT NULL, email TEXT, name TEXT, "
                "picture TEXT, email_verified INTEGER, created_at REAL, last_seen REAL, ai_settings TEXT)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS sessions ("
                "token_hash TEXT PRIMARY KEY, user_id TEXT, created_at REAL, expires_at REAL, renewed_at REAL)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS reading ("
                "user_id TEXT NOT NULL, book_id TEXT NOT NULL, data TEXT NOT NULL, updated_at REAL, "
                "PRIMARY KEY (user_id, book_id))"
            )
            con.execute("CREATE TABLE IF NOT EXISTS prefs (user_id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            con.execute("DELETE FROM sessions WHERE expires_at <= ?", (time.time(),))
        try:
            os.chmod(db_path, 0o600)  # best effort: not every platform has chmod
        except OSError:
            pass

    def _connect(self):
        # A fresh connection per call; `with` commits, closing() releases the file.
        return closing_connection(self.db_path)

    def upsert_google_user(self, sub: str, email: str, name: str, picture: str, email_verified: bool) -> User:
        now = time.time()
        with self._connect() as con:
            row = con.execute("SELECT id FROM users WHERE google_sub = ?", (sub,)).fetchone()
            if row:
                con.execute(
                    "UPDATE users SET email=?, name=?, picture=?, email_verified=?, last_seen=? WHERE id=?",
                    (email, name, picture, int(bool(email_verified)), now, row[0]),
                )
                user_id = row[0]
            else:
                user_id = uuid.uuid4().hex
                con.execute(
                    "INSERT INTO users (id, google_sub, email, name, picture, email_verified, created_at, last_seen) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (user_id, sub, email, name, picture, int(bool(email_verified)), now, now),
                )
            return _user(con.execute(f"SELECT {_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone())

    def get_user(self, user_id: str) -> Optional[User]:
        with self._connect() as con:
            row = con.execute(f"SELECT {_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user(row) if row else None

    def local_reader(self) -> User:
        """The one reader of this computer: the one already stored, or a new one on a new computer."""
        with self._connect() as con:
            rows = con.execute(f"SELECT {_COLUMNS} FROM users LIMIT 2").fetchall()
            if len(rows) > 1:
                raise SeveralReaders
            if rows:
                return _user(rows[0])
            now = time.time()
            reader = User(uuid.uuid4().hex, "local", "", "Reader", "", False)
            con.execute(
                "INSERT INTO users (id, google_sub, email, name, picture, email_verified, created_at, last_seen) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (reader.id, reader.google_sub, reader.email, reader.name, reader.picture, 0, now, now),
            )
            return reader

    def first_user_id(self) -> Optional[str]:
        with self._connect() as con:
            row = con.execute("SELECT id FROM users ORDER BY created_at ASC, rowid ASC LIMIT 1").fetchone()
        return row[0] if row else None

    def create_session(self, user_id: str, now: Optional[float] = None) -> str:
        now = time.time() if now is None else now
        token = secrets.token_urlsafe(32)
        with self._connect() as con:
            con.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, renewed_at) VALUES (?,?,?,?,?)",
                (_hash(token), user_id, now, now + SESSION_DAYS * _DAY, now),
            )
        return token

    def user_for_token(self, token: str, now: Optional[float] = None) -> Optional[User]:
        if not token:
            return None
        now = time.time() if now is None else now
        digest = _hash(token)
        with self._connect() as con:
            row = con.execute(
                "SELECT user_id, expires_at, renewed_at FROM sessions WHERE token_hash = ?", (digest,)
            ).fetchone()
            if not row:
                return None
            user_id, expires_at, renewed_at = row
            if expires_at <= now:
                con.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))
                return None
            if now - renewed_at > _SLIDE_AFTER:
                con.execute(
                    "UPDATE sessions SET expires_at = ?, renewed_at = ? WHERE token_hash = ?",
                    (now + SESSION_DAYS * _DAY, now, digest),
                )
            user_row = con.execute(f"SELECT {_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user(user_row) if user_row else None

    def delete_session(self, token: str) -> None:
        with self._connect() as con:
            con.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token or ""),))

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
