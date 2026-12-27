"""Where a reader stopped in a book, merged across devices.

One book's reading data: the reader's marks (``marks``), the listening spot (``audio``), the spot on screen
while reading (``here``), when the reader chose "Read again" (``restart``; places saved before it no longer count; no
furthest share is kept), highlights and their removals (``highlights``, ``hl_removed``), chapter
notes (``notes``), marks removed (``removed``, with the time: a removal beats an older copy of
the mark still on another device) and the chapter opened last (``last_chapter``). The same shapes as the
reader keeps in the browser (``frontend/src/lib/reading.ts`` and ``shelf.ts``).
"""
import json
import re
import math
from typing import Any, Dict, List, Optional

MAX_BYTES = 1024 * 1024  # per book (raised from 64 KiB for highlights and notes, 2026-12-05)
MAX_TOMBSTONES = 200
MAX_SNIPPET = 200


MAX_MARKS = 2000  # far more than anyone places; the size cap below trims further
MAX_HIGHLIGHTS = 2000
MAX_HL_TOMBSTONES = 200
MAX_QUOTE = 1000
MAX_NOTE = 5000
MAX_NOTE_CHAPTERS = 1000
MAX_NOTE_BUBBLES = 2000
MAX_CN_TOMBSTONES = 200
HIGHLIGHT_COLORS = ("yellow", "green", "blue", "pink")
_HL_ID = re.compile(r"^[a-z0-9-]{8,40}$")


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
    # Where the spoken word sits in its block (listening spots), so Continue can point at it.
    if isinstance(v.get("word"), int) and not isinstance(v["word"], bool) and 0 <= v["word"] <= 10_000_000:
        spot["word"] = v["word"]
    if v.get("done") is True:  # listened to the chapter's end: Continue goes on to the next chapter
        spot["done"] = True
    return spot


def _tombstone(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not isinstance(v.get("chapter_id"), str) or not _num(v.get("para")) \
            or not _num(v.get("at")):
        return None
    return {"chapter_id": v["chapter_id"][:200], "para": max(0, int(v["para"])), "at": float(v["at"])}


def _place(v: Any) -> Optional[Dict[str, int]]:
    if not isinstance(v, dict) or not _num(v.get("para")) or not _num(v.get("off")) or v["para"] < 0 or v["off"] < 0:
        return None
    return {"para": int(v["para"]), "off": int(v["off"])}


def _hl_id(v: Any) -> Optional[str]:
    return v if isinstance(v, str) and _HL_ID.match(v) else None


def _highlight(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not _hl_id(v.get("id")) or not isinstance(v.get("chapter_id"), str) \
            or not v["chapter_id"] or not _num(v.get("at")) or v.get("color") not in HIGHLIGHT_COLORS \
            or not isinstance(v.get("text"), str):
        return None
    start, end = _place(v.get("from")), _place(v.get("to"))
    if not start or not end:
        return None
    out: Dict[str, Any] = {"id": v["id"], "chapter_id": v["chapter_id"][:200], "from": start, "to": end,
                           "text": v["text"][:MAX_QUOTE], "color": v["color"], "at": float(v["at"])}
    if isinstance(v.get("note"), str) and v["note"]:
        out["note"] = v["note"][:MAX_NOTE]
    return out


def _chapter_note(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not _hl_id(v.get("id")) or not isinstance(v.get("chapter_id"), str) \
            or not v["chapter_id"] or not isinstance(v.get("text"), str) or not v["text"].strip() \
            or not _num(v.get("made")) or not _num(v.get("at")):
        return None
    return {"id": v["id"], "chapter_id": v["chapter_id"][:200], "text": v["text"][:MAX_NOTE],
            "made": float(v["made"]), "at": float(v["at"])}


def _hl_tombstone(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not _hl_id(v.get("id")) or not _num(v.get("at")):
        return None
    return {"id": v["id"], "at": float(v["at"])}


def _notes(v: Any) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(v, dict):
        return out
    for key, note in v.items():
        if isinstance(key, str) and key and len(key) <= 200 and isinstance(note, dict) \
                and isinstance(note.get("text"), str) and _num(note.get("at")):
            out[key] = {"text": note["text"][:MAX_NOTE], "at": float(note["at"])}
    newest = sorted(out.items(), key=lambda kv: kv[1]["at"])[-MAX_NOTE_CHAPTERS:]
    return dict(newest)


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
    raw_hl = data.get("highlights")[-MAX_HIGHLIGHTS * 2:] if isinstance(data.get("highlights"), list) else []
    highlights = sorted([h for h in (_highlight(v) for v in raw_hl) if h], key=lambda h: h["at"])[-MAX_HIGHLIGHTS:]
    raw_hl_removed = data.get("hl_removed")[-MAX_HL_TOMBSTONES * 2:] if isinstance(data.get("hl_removed"), list) else []
    hl_removed = sorted([t for t in (_hl_tombstone(v) for v in raw_hl_removed) if t],
                        key=lambda t: t["at"])[-MAX_HL_TOMBSTONES:]
    raw_cn = data.get("chapter_notes")[-MAX_NOTE_BUBBLES * 2:] if isinstance(data.get("chapter_notes"), list) else []
    chapter_notes = sorted([n for n in (_chapter_note(v) for v in raw_cn) if n],
                           key=lambda n: n["at"])[-MAX_NOTE_BUBBLES:]
    raw_cn_removed = data.get("cn_removed")[-MAX_CN_TOMBSTONES * 2:] if isinstance(data.get("cn_removed"), list) else []
    cn_removed = sorted([t for t in (_hl_tombstone(v) for v in raw_cn_removed) if t],
                        key=lambda t: t["at"])[-MAX_CN_TOMBSTONES:]
    # No furthest point is kept (user, 2026-12-06): one sent by an older Echo is dropped here.
    out: Dict[str, Any] = {"marks": sorted(marks, key=lambda s: s["at"]),
                           "removed": removed, "highlights": highlights, "hl_removed": hl_removed,
                           "notes": _notes(data.get("notes")), "chapter_notes": chapter_notes,
                           "cn_removed": cn_removed}
    if _num(data.get("restart")) and data["restart"] > 0:
        out["restart"] = float(data["restart"])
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
    # Over the cap, the least valuable go first: mark, highlight and note removals, marks, the oldest highlights,
    # the oldest note bubbles, then the oldest legacy chapter notes.
    while size > MAX_BYTES:
        pile = next((out[k] for k in ("removed", "hl_removed", "cn_removed", "marks", "highlights", "chapter_notes")
                     if out[k]), None)
        if pile is None:
            if not out["notes"]:
                break
            oldest = min(out["notes"], key=lambda k: out["notes"][k]["at"])
            size -= len(json.dumps({oldest: out["notes"].pop(oldest)})) + 2
            continue
        dropped = pile.pop(0)
        size -= len(json.dumps(dropped)) + 2  # the item and its separator
    return out


def _newer(a: Optional[Dict], b: Optional[Dict]) -> Optional[Dict]:
    if not a or not b:
        return a or b
    return b if b["at"] > a["at"] else a


def merge(a: Any, b: Any) -> Dict[str, Any]:
    """Two copies of one book's reading data as one: every mark kept (the newest copy of each block's mark),
    unless a newer removal of it exists; the newer listening spot, reading spot (``here``) and last chapter; the furthest share; every highlight
    (newest copy, unless a newer removal exists) and the newest note per chapter."""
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
    # Read again (restart): places saved before it are dropped, so an older copy never brings the old place back
    # (mirrors readingSync.ts).
    restart = max(a.get("restart", 0.0), b.get("restart", 0.0))

    def fresh(x: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return x if x and x["at"] >= restart else None

    out: Dict[str, Any] = {"marks": kept, "removed": list(removed.values())}
    if restart:
        out["restart"] = restart
    audio = _newer(fresh(a.get("audio")), fresh(b.get("audio")))
    if audio:
        out["audio"] = audio
    here = _newer(fresh(a.get("here")), fresh(b.get("here")))
    if here:
        out["here"] = here
    hl_removed: Dict[str, Dict] = {}
    for t in a["hl_removed"] + b["hl_removed"]:
        hl_removed[t["id"]] = _newer(hl_removed.get(t["id"]), t)
    highlights: Dict[str, Dict] = {}
    for h in a["highlights"] + b["highlights"]:
        highlights[h["id"]] = _newer(highlights.get(h["id"]), h)
    out["highlights"] = [h for h in highlights.values()
                         if h["id"] not in hl_removed or h["at"] > hl_removed[h["id"]]["at"]]
    out["hl_removed"] = list(hl_removed.values())
    cn_removed: Dict[str, Dict] = {}
    for t in a["cn_removed"] + b["cn_removed"]:
        cn_removed[t["id"]] = _newer(cn_removed.get(t["id"]), t)
    bubbles: Dict[str, Dict] = {}
    for n in a["chapter_notes"] + b["chapter_notes"]:
        bubbles[n["id"]] = _newer(bubbles.get(n["id"]), n)
    out["chapter_notes"] = [n for n in bubbles.values()
                            if n["id"] not in cn_removed or n["at"] > cn_removed[n["id"]]["at"]]
    out["cn_removed"] = list(cn_removed.values())
    notes = dict(a["notes"])
    for key, note in b["notes"].items():
        notes[key] = _newer(notes.get(key), note)
    out["notes"] = notes
    last = _newer(fresh(a.get("last_chapter")), fresh(b.get("last_chapter")))
    if last:
        out["last_chapter"] = last
    return clean(out)


FINISHED_PERCENT = 99.5  # the same as the shelf's tick (frontend/src/lib/reading.ts)


def finished(data: Dict[str, Any]) -> bool:
    """Did the reader reach the end of the book, reading or listening?"""
    return any((data.get(k) or {}).get("percent", 0) >= FINISHED_PERCENT for k in ("here", "audio"))
