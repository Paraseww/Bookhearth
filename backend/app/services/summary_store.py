"""Saved chapter summaries (made once per chapter with Claude), kept to about two minutes of speech.

A summary is saved next to the chapter's text in the cache folder, so it is deleted with the book. It is not tied to
the chapter's text: small fixes never make the reader pay Claude for a new one.
"""
import json
import os
import re
from typing import Any, Dict, Optional

SUMMARY_VERSION = 1
# About two minutes read aloud (~150 words a minute): a summary of about 250 words, then three one-sentence key
# points. Text is never cut (that would drop the ending); a summary far over the target is rewritten shorter once.
SUMMARY_TARGET_WORDS = 250
SHORTEN_ABOVE_WORDS = 400
MAX_POINTS = 3

_SENTENCE_END = re.compile(r"[.!?…][\"'”’)\]]*$")


def summary_path(cache_dir: str, book_id: str, chapter_id: str) -> str:
    return os.path.join(cache_dir, f"{book_id}_{chapter_id}.summary.json")


def read_summary(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != SUMMARY_VERSION or not data.get("quick_summary"):
        return None
    return {
        "quick_summary": str(data["quick_summary"]),
        "key_takeaways": [str(t) for t in data.get("key_takeaways") or []],
        "discussion_question": str(data.get("discussion_question") or ""),
    }


def write_summary(path: str, data: Dict[str, Any]) -> None:
    saved = {
        "version": SUMMARY_VERSION,
        "quick_summary": data.get("quick_summary") or "",
        "key_takeaways": list(data.get("key_takeaways") or []),
        "discussion_question": data.get("discussion_question") or "",
    }
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(saved, f)
    os.replace(tmp, path)


def fit_summary(data: Dict[str, Any]) -> Dict[str, Any]:
    points = [p.strip() for p in data.get("key_takeaways") or [] if p and p.strip()][:MAX_POINTS]
    return {**data, "key_takeaways": points}


def needs_shortening(data: Dict[str, Any]) -> bool:
    return len((data.get("quick_summary") or "").split()) > SHORTEN_ABOVE_WORDS


def spoken_summary(data: Dict[str, Any]) -> str:
    """What the narrator reads: the summary, then "Key points." and each point (the question is left for reading)."""
    parts = [(data.get("quick_summary") or "").strip()]
    points = [p.strip() for p in data.get("key_takeaways") or [] if p and p.strip()]
    if points:
        parts.append("Key points.")
        parts += [p if _SENTENCE_END.search(p) else f"{p}." for p in points]
    return "\n\n".join(p for p in parts if p)
