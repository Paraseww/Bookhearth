"""Where a reader stopped in a book, merged across devices.

One book's reading data: the reader's marks (``marks``), the listening spot (``audio``), the spot on screen
while reading (``here``), the furthest share
of the book reached (``best``), marks removed (``removed``, with the time: a removal beats an older copy of
the mark still on another device) and the chapter opened last (``last_chapter``). The same shapes as the
reader keeps in the browser (``frontend/src/lib/reading.ts`` and ``shelf.ts``).
"""
import json
import math
from typing import Any, Dict, List, Optional

MAX_BYTES = 64 * 1024  # per book
MAX_TOMBSTONES = 200
MAX_SNIPPET = 200


MAX_MARKS = 2000  # far more than anyone places; the size cap below trims further


def _num(v: Any) -> bool:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v) and abs(v) < 1e15  # a number too big for a float is not a real value
    except OverflowError:
        return False


def _spot(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not isinstance(v.get("chapter_id"), str) or not v["chapter_id"]:
        return None
    if not all(_num(v.get(k)) for k in ("para", "percent", "at")):
        return None
    spot = {"chapter_id": v["chapter_id"][:200], "para": max(0, int(v["para"])),
            "snippet": v["snippet"][:MAX_SNIPPET] if isinstance(v.get("snippet"), str) else "",
            "percent": min(100.0, max(0.0, float(v["percent"]))), "at": float(v["at"])}
    if _num(v.get("audio_s")) and v["audio_s"] >= 0:
        spot["audio_s"] = float(v["audio_s"])
    return spot


def _tombstone(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not isinstance(v.get("chapter_id"), str) or not _num(v.get("para")) \
            or not _num(v.get("at")):
        return None
    return {"chapter_id": v["chapter_id"][:200], "para": max(0, int(v["para"])), "at": float(v["at"])}


def _last_chapter(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not isinstance(v.get("chapter_id"), str) or not _num(v.get("at")):
        return None
    out: Dict[str, Any] = {"chapter_id": v["chapter_id"][:200], "at": float(v["at"])}
    for key in ("n", "m"):
        out[key] = int(v[key]) if _num(v.get(key)) else None
    out["title"] = v["title"][:300] if isinstance(v.get("title"), str) else None
    return out


def clean(data: Any) -> Dict[str, Any]:
    """Valid fields only, within the size limits: the oldest tombstones and then the oldest marks go first."""
    data = data if isinstance(data, dict) else {}
    raw_marks = data.get("marks")[-MAX_MARKS * 2:] if isinstance(data.get("marks"), list) else []
    marks = [s for s in (_spot(v) for v in raw_marks) if s]
    marks = sorted(marks, key=lambda s: s["at"])[-MAX_MARKS:]
    raw_removed = data.get("removed")[-MAX_TOMBSTONES * 2:] if isinstance(data.get("removed"), list) else []
    removed = [t for t in (_tombstone(v) for v in raw_removed) if t]
    removed = sorted(removed, key=lambda t: t["at"])[-MAX_TOMBSTONES:]
    out: Dict[str, Any] = {"marks": sorted(marks, key=lambda s: s["at"]),
                           "best": min(100.0, max(0.0, float(data["best"]))) if _num(data.get("best")) else 0.0,
                           "removed": removed}
    audio = _spot(data.get("audio"))
    if audio:
        out["audio"] = audio
    here = _spot(data.get("here"))
    if here:
        out["here"] = here
    last = _last_chapter(data.get("last_chapter"))
    if last:
        out["last_chapter"] = last
    size = len(json.dumps(out))
    while size > MAX_BYTES and (out["removed"] or out["marks"]):
        dropped = (out["removed"] if out["removed"] else out["marks"]).pop(0)
        size -= len(json.dumps(dropped)) + 2  # the item and its separator
    return out


def _newer(a: Optional[Dict], b: Optional[Dict]) -> Optional[Dict]:
    if not a or not b:
        return a or b
    return b if b["at"] > a["at"] else a


def merge(a: Any, b: Any) -> Dict[str, Any]:
    """Two copies of one book's reading data as one: every mark kept (the newest copy of each block's mark),
    unless a newer removal of it exists; the newer listening spot, reading spot (``here``) and last chapter; the furthest share."""
    a, b = clean(a), clean(b)
    removed: Dict[tuple, Dict] = {}
    for t in a["removed"] + b["removed"]:
        key = (t["chapter_id"], t["para"])
        removed[key] = _newer(removed.get(key), t)
    marks: Dict[tuple, Dict] = {}
    for s in a["marks"] + b["marks"]:
        key = (s["chapter_id"], s["para"])
        marks[key] = _newer(marks.get(key), s)
    kept: List[Dict] = [s for key, s in marks.items() if key not in removed or s["at"] > removed[key]["at"]]
    out: Dict[str, Any] = {"marks": kept, "best": max(a["best"], b["best"]), "removed": list(removed.values())}
    audio = _newer(a.get("audio"), b.get("audio"))
    if audio:
        out["audio"] = audio
    here = _newer(a.get("here"), b.get("here"))
    if here:
        out["here"] = here
    last = _newer(a.get("last_chapter"), b.get("last_chapter"))
    if last:
        out["last_chapter"] = last
    return clean(out)
