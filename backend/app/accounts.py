"""The reader of this computer: their profile, their choices and their places in books, kept in a small SQLite file."""

import datetime
import json
import os
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Optional

from app.services.achievements import REWARDS

# The animals drawn in the frontend (components/Avatar.tsx); the first one is everybody's until they choose.
AVATARS = ("fox", "owl", "cat", "bear", "rabbit", "penguin", "dog", "panda", "lion", "koala", "frog", "hedgehog")
AVERAGE_DAYS = 7
MAX_NAME = 30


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
            con.execute("CREATE TABLE IF NOT EXISTS profile (user_id TEXT PRIMARY KEY, name TEXT, avatar TEXT, listened REAL)")
            con.execute("CREATE TABLE IF NOT EXISTS finished_books (user_id TEXT NOT NULL, book_id TEXT NOT NULL, at REAL, "
                        "author TEXT, words INTEGER, PRIMARY KEY (user_id, book_id))")
            con.execute("CREATE TABLE IF NOT EXISTS achievements (user_id TEXT NOT NULL, id TEXT NOT NULL, at REAL, "
                        "seen INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, id))")
            con.execute("CREATE TABLE IF NOT EXISTS listened_days (user_id TEXT NOT NULL, day TEXT NOT NULL, seconds REAL NOT NULL, "
                        "PRIMARY KEY (user_id, day))")
            con.execute("CREATE TABLE IF NOT EXISTS favourites (user_id TEXT NOT NULL, book_id TEXT NOT NULL, at REAL, "
                        "PRIMARY KEY (user_id, book_id))")
            have = {row[1] for row in con.execute("PRAGMA table_info(finished_books)")}
            for column in ("author TEXT", "words INTEGER"):  # a file from before achievements
                if column.split()[0] not in have:
                    con.execute(f"ALTER TABLE finished_books ADD COLUMN {column}")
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
            # The first screen asks for several things at once: only the first request makes the reader, the others get it.
            now = time.time()
            con.execute("INSERT OR IGNORE INTO users (id, google_sub, name, created_at, last_seen) VALUES (?, 'local', 'Reader', ?, ?)",
                        (uuid.uuid4().hex, now, now))
            return User(*con.execute("SELECT id, name FROM users WHERE google_sub = 'local'").fetchone())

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

    # -- the reader's profile ---------------------------------------------------------------------------
    def get_profile(self, user_id: str) -> dict:
        with self._connect() as con:
            row = con.execute("SELECT name, avatar, listened FROM profile WHERE user_id = ?", (user_id,)).fetchone()
            finished = con.execute("SELECT COUNT(*) FROM finished_books WHERE user_id = ?", (user_id,)).fetchone()[0]
        name, avatar, listened = row or (None, None, None)
        return {"saved": avatar is not None, "name": name or "", "avatar": avatar if avatar in AVATARS or avatar in REWARDS else AVATARS[0],
                "books_finished": finished, "listened_seconds": listened or 0}

    def set_profile(self, user_id: str, name: Optional[str] = None, avatar: Optional[str] = None) -> dict:
        """Changes what is given; the name may be empty."""
        now = self.get_profile(user_id)
        if name is not None:
            now["name"] = " ".join(name.split())[:MAX_NAME].strip()
        with self._connect() as con:
            con.execute("INSERT INTO profile (user_id, name, avatar) VALUES (?, ?, ?) "
                        "ON CONFLICT(user_id) DO UPDATE SET name = excluded.name, avatar = excluded.avatar",
                        (user_id, now["name"], avatar or now["avatar"]))
        return self.get_profile(user_id)

    def add_listened(self, user_id: str, seconds: float, day: Optional[datetime.date] = None) -> dict:
        """Adds to the total and to the day (today, on this computer's clock)."""
        with self._connect() as con:
            con.execute("INSERT INTO listened_days (user_id, day, seconds) VALUES (?, ?, ?) "
                        "ON CONFLICT(user_id, day) DO UPDATE SET seconds = seconds + excluded.seconds",
                        (user_id, (day or datetime.date.today()).isoformat(), seconds))
            con.execute("INSERT INTO profile (user_id, listened) VALUES (?, ?) "
                        "ON CONFLICT(user_id) DO UPDATE SET listened = COALESCE(listened, 0) + excluded.listened", (user_id, seconds))
        return self.get_profile(user_id)

    def daily_average(self, user_id: str, today: Optional[datetime.date] = None) -> float:
        """Seconds listened per day over the last 7 days, today included; a reader whose days were first counted less
        than a week ago has fewer days."""
        today = today or datetime.date.today()
        with self._connect() as con:
            first = con.execute("SELECT MIN(day) FROM listened_days WHERE user_id = ?", (user_id,)).fetchone()[0]
            if not first:
                return 0
            week_ago = today - datetime.timedelta(days=AVERAGE_DAYS - 1)
            total = con.execute("SELECT SUM(seconds) FROM listened_days WHERE user_id = ? AND day BETWEEN ? AND ?",
                                (user_id, week_ago.isoformat(), today.isoformat())).fetchone()[0]
        days = (today - datetime.date.fromisoformat(first)).days + 1
        return (total or 0) / min(AVERAGE_DAYS, max(1, days))

    def add_finished(self, user_id: str, book_id: str, author: Optional[str] = None, words: Optional[int] = None) -> None:
        """Each book counts once, and stays counted when it is read again or removed (so its author and length are
        kept here too)."""
        with self._connect() as con:
            con.execute("INSERT INTO finished_books (user_id, book_id, at, author, words) VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT(user_id, book_id) DO UPDATE SET author = COALESCE(excluded.author, author), "
                        "words = COALESCE(excluded.words, words)", (user_id, book_id, time.time(), author, words))

    def get_finished(self, user_id: str) -> list:
        """The finished books, the first one first."""
        with self._connect() as con:
            rows = con.execute("SELECT at, author, words FROM finished_books WHERE user_id = ? ORDER BY at", (user_id,)).fetchall()
        return [{"at": at or 0, "author": author, "words": words} for at, author, words in rows]

    # -- favourite books ------------------------------------------------------------------------------------
    def get_favourites(self, user_id: str) -> list:
        """The book ids, the newest favourite first."""
        with self._connect() as con:
            rows = con.execute("SELECT book_id FROM favourites WHERE user_id = ? ORDER BY at DESC, rowid DESC", (user_id,)).fetchall()
        return [book_id for (book_id,) in rows]

    def set_favourite(self, user_id: str, book_id: str, on: bool) -> None:
        with self._connect() as con:
            if on:
                con.execute("INSERT OR IGNORE INTO favourites (user_id, book_id, at) VALUES (?, ?, ?)", (user_id, book_id, time.time()))
            else:
                con.execute("DELETE FROM favourites WHERE user_id = ? AND book_id = ?", (user_id, book_id))

    def forget_favourite(self, book_id: str) -> None:
        """The book was removed from Echo."""
        with self._connect() as con:
            con.execute("DELETE FROM favourites WHERE book_id = ?", (book_id,))

    def finished_this_year(self, user_id: str) -> int:
        year = datetime.date.today().year
        return sum(datetime.date.fromtimestamp(b["at"]).year == year for b in self.get_finished(user_id))

    # -- achievements (services/achievements.py) ----------------------------------------------------------
    def get_achievements(self, user_id: str) -> dict:
        with self._connect() as con:
            rows = con.execute("SELECT id, at, seen FROM achievements WHERE user_id = ?", (user_id,)).fetchall()
        return {name: {"at": at or 0, "seen": bool(seen)} for name, at, seen in rows}

    def earn(self, user_id: str, achievement: str, at: float) -> None:
        with self._connect() as con:
            con.execute("INSERT OR IGNORE INTO achievements (user_id, id, at) VALUES (?, ?, ?)", (user_id, achievement, at))

    def see_achievements(self, user_id: str, ids: list) -> None:
        with self._connect() as con:
            con.executemany("UPDATE achievements SET seen = 1 WHERE user_id = ? AND id = ?", [(user_id, i) for i in ids])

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
