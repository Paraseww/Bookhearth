"""The reader's achievements: what each one needs, and when it was earned. Once earned, one is never taken away.
Their names and stamps are the frontend's (lib/achievements.ts)."""
import time
from typing import Any, Dict, List, Optional

LONG_BOOK_WORDS = 105_000  # 10 hours of Echo's voice (175 words a minute, frontend/src/lib/listenTime.ts)
NIGHT_ENDS = 4  # Night Owl: listening from midnight until 4 in the morning, by this computer's clock

# id: (what is counted, how many)
ACHIEVEMENTS = {
    "book_1": ("books", 1), "book_5": ("books", 5), "book_10": ("books", 10), "book_25": ("books", 25),
    "hour_1": ("hours", 1), "hour_10": ("hours", 10), "hour_50": ("hours", 50), "hour_100": ("hours", 100),
    "night_owl": ("night", 1), "note_taker": ("notes", 10), "long_journey": ("long", 1), "explorer": ("authors", 5),
}
# Avatars to win (frontend/src/lib/profile.ts): avatar -> the achievement that brings it.
REWARDS = {"dragon": "book_5", "whale": "hour_50", "unicorn": "hour_100"}


def _author(name: Optional[str]) -> str:
    key = " ".join((name or "").split()).casefold()
    return "" if key in ("unknown", "unknown author", "various", "various authors", "anonymous") else key


def _notes(reading: Dict[str, Dict[str, Any]]) -> int:
    return sum(len(book.get(k) or ()) for book in reading.values() for k in ("highlights", "notes", "chapter_notes"))


def state(accounts, user_id: str) -> List[Dict[str, Any]]:
    """Every achievement with how far the reader is; the ones reached since the last look are saved as earned."""
    earned = accounts.get_achievements(user_id)
    finished = accounts.get_finished(user_id)
    # When each count went up by one: a book's achievement gets the day that book was finished.
    days: Dict[str, List[float]] = {"books": [], "long": [], "authors": []}
    authors = set()
    for book in finished:
        days["books"].append(book["at"])
        if (book["words"] or 0) >= LONG_BOOK_WORDS:
            days["long"].append(book["at"])
        author = _author(book["author"])
        if author and author not in authors:
            authors.add(author)
            days["authors"].append(book["at"])
    count = {k: len(v) for k, v in days.items()}
    count["hours"] = accounts.get_profile(user_id)["listened_seconds"] / 3600
    count["notes"] = 0 if "note_taker" in earned else _notes(accounts.get_reading(user_id))
    count["night"] = 0
    out = []
    for name, (what, goal) in ACHIEVEMENTS.items():
        if name not in earned and count[what] >= goal:
            at = days[what][goal - 1] if what in days else time.time()
            accounts.earn(user_id, name, at)
            earned[name] = {"at": at, "seen": False}
        mine = earned.get(name)
        out.append({"id": name, "at": mine["at"] if mine else None, "seen": bool(mine and mine["seen"]),
                    "now": goal if mine else count[what], "goal": goal})
    return out


def listened_at(accounts, user_id: str, hour: int) -> None:
    if hour < NIGHT_ENDS:
        accounts.earn(user_id, "night_owl", time.time())


def rewards(states: List[Dict[str, Any]]) -> List[str]:
    earned = {a["id"] for a in states if a["at"] is not None}
    return [avatar for avatar, needs in REWARDS.items() if needs in earned]
