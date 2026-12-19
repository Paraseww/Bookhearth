"""Who speaks each quote of one chapter, saved next to the chapter (``<book>_<ch>.cast.json``).

The quote numbers belong to the chapter's narration text, so the file keeps that text's hash: when the text
changes (a fix), the old answer no longer counts and the chapter is read by the narrator until it is cast again.
"""
import hashlib
import json
import os
from typing import Dict, List, Optional

# 2 (2026-12-19): casting got the chapter summary, the guide's genders and exchange blocks (PR #50); a cast
# saved by older casting code is out of date and is cast again when its chapter is opened.
VERSION = 2


def text_hash(paragraphs: List[str]) -> str:
    return hashlib.sha256("\n\n".join(paragraphs).encode("utf-8")).hexdigest()[:16]


def write(path: str, paragraphs: List[str], who: Dict[int, str], skipped: bool = False) -> None:
    """``skipped``: Claude was not asked (a few quotes, no characters in the book yet); cast again later."""
    data = {"version": VERSION, "text": text_hash(paragraphs), "quotes": {str(q): s for q, s in who.items()}}
    if skipped:
        data["skipped"] = True
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def read(path: str, paragraphs: List[str]) -> Optional[Dict[int, str]]:
    """The chapter's ``{quote number: speaker}``, or None when there is none for this text."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("version") != VERSION or data.get("text") != text_hash(paragraphs):
            return None
        return {int(q): str(s) for q, s in (data.get("quotes") or {}).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def was_skipped(path: str) -> bool:
    """True when the chapter was left to the narrator without asking Claude (see ``write``)."""
    try:
        with open(path, encoding="utf-8") as f:
            return bool(json.load(f).get("skipped"))
    except (OSError, ValueError, AttributeError):
        return False
