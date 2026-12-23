"""AI use by Echo, per user (2026-12-17): every Claude or ChatGPT call is one JSON line in the user's ledger.

Tokens counted are input + output + cache-creation; cache reads are kept apart (they are cheap). The book, chapter
and step a call was made for come from ``label(...)`` around the work (a context variable, so threads started inside
it without copying the context record blank names; the call is still counted).
"""
import contextlib
import contextvars
import hashlib
import json
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, Optional

CLAUDE = "claude_code"  # lines written before ChatGPT came (2026-12-23) name no AI: they were all Claude's

_LABEL: contextvars.ContextVar[Optional[Dict[str, str]]] = contextvars.ContextVar("echo_usage_label", default=None)


@contextlib.contextmanager
def label(book_id: str = "", chapter_id: str = "", task: str = "") -> Iterator[None]:
    """Claude calls made inside this block are recorded for this book, chapter and step."""
    token = _LABEL.set({"book_id": book_id or "", "chapter_id": chapter_id or "", "task": task or ""})
    try:
        yield
    finally:
        _LABEL.reset(token)


def current_label() -> Dict[str, str]:
    return dict(_LABEL.get() or {"book_id": "", "chapter_id": "", "task": ""})


def _num(usage: Dict[str, Any], key: str) -> int:
    value = usage.get(key)
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _zero() -> Dict[str, int]:
    return {"calls": 0, "tokens": 0, "cache_read": 0}


class UsageLedger:
    def __init__(self, folder: str):
        self.folder = folder
        self._lock = threading.Lock()

    def path(self, user_id: str) -> str:
        safe = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:32]
        return os.path.join(self.folder, f"{safe}.jsonl")

    def record(self, user_id: str, usage: Optional[Dict[str, Any]], *, book_id: Optional[str] = None,
               chapter_id: Optional[str] = None, task: Optional[str] = None, ai: str = CLAUDE,
               at: Optional[datetime] = None) -> None:
        usage = usage or {}
        where = current_label()
        line = {
            "ai": ai,
            "at": (at or datetime.now(timezone.utc)).isoformat(),
            "book_id": book_id if book_id is not None else where["book_id"],
            "chapter_id": chapter_id if chapter_id is not None else where["chapter_id"],
            "task": task if task is not None else where["task"],
            "tokens": _num(usage, "input_tokens") + _num(usage, "output_tokens")
            + _num(usage, "cache_creation_input_tokens"),
            "cache_read": _num(usage, "cache_read_input_tokens"),
            "cost_usd": usage.get("total_cost_usd") if isinstance(usage.get("total_cost_usd"), (int, float)) else None,
        }
        with self._lock:
            os.makedirs(self.folder, exist_ok=True)
            with open(self.path(user_id), "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")

    def totals(self, user_id: str, now: Optional[datetime] = None,
               book_id: Optional[str] = None, ai: Optional[str] = None) -> Dict[str, Dict[str, int]]:
        """Calls and tokens today (since local midnight of ``now``), in the last 7 days, and for ``book_id``;
        with ``ai``, only that AI's."""
        now = now or datetime.now(timezone.utc).astimezone()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = now - timedelta(days=7)
        out = {"today": _zero(), "week": _zero(), "book": _zero()}
        try:
            with open(self.path(user_id), encoding="utf-8") as f:
                lines = f.readlines()
        except OSError:
            return out
        for raw in lines:
            try:
                line = json.loads(raw)
                at = datetime.fromisoformat(line["at"])
            except (ValueError, KeyError, TypeError):
                continue
            if ai and line.get("ai", CLAUDE) != ai:
                continue
            buckets = []
            if at >= day_start:
                buckets.append("today")
            if at >= week_start:
                buckets.append("week")
            if book_id and line.get("book_id") == book_id:
                buckets.append("book")
            for name in buckets:
                out[name]["calls"] += 1
                out[name]["tokens"] += int(line.get("tokens") or 0)
                out[name]["cache_read"] += int(line.get("cache_read") or 0)
        return out
