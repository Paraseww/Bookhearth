"""The shared spot type and helpers every finding detector uses."""
import re
from typing import Any, Dict, Iterator, List, NotRequired, Tuple, TypedDict


class Spot(TypedDict):
    """A suspect place in the chapter markdown: ``text[start:end]`` (``end == start`` for missing text).

    ``kind`` is ``"word"`` (a wrong, extra or missing word) or ``"layout"`` (split paragraph,
    broken heading, text moved to the wrong place).
    """

    start: int
    end: int
    kind: str
    detector: str
    reason: str
    parts: NotRequired[List[Dict[str, Any]]]  # a region's member spots: ``{start, end, reason}`` each
    page: NotRequired[int]  # a whole-page spot (``jumbled_page``): the 1-based PDF page


WORD = "word"
LAYOUT = "layout"


def spot(start: int, end: int, kind: str, detector: str, reason: str) -> Spot:
    return {"start": start, "end": end, "kind": kind, "detector": detector, "reason": reason}


def _touches(a: Spot, b: Spot) -> bool:
    if a["start"] == a["end"] or b["start"] == b["end"]:
        return a["start"] <= b["end"] and b["start"] <= a["end"]
    return a["start"] < b["end"] and b["start"] < a["end"]


def combine(spots: List[Spot]) -> List[Spot]:
    """Merge overlapping spots of the same kind into one, in text order."""
    merged: List[Spot] = []
    for s in sorted(spots, key=lambda s: (s["kind"], s["start"], s["end"])):
        last = merged[-1] if merged else None
        if last is not None and last["kind"] == s["kind"] and _touches(last, s):
            last["end"] = max(last["end"], s["end"])
            if s["detector"] not in last["detector"].split("+"):
                last["detector"] += "+" + s["detector"]
            if s["reason"] not in last["reason"]:
                last["reason"] += "; " + s["reason"]
        else:
            merged.append(dict(s))  # type: ignore[arg-type]
    return sorted(merged, key=lambda s: (s["start"], s["end"]))


_BLOCK_GAP = re.compile(r"\n\s*\n")


def blocks_with_spans(text: str) -> Iterator[Tuple[int, int, str]]:
    """``(start, end, block)`` for each block, the same blocks as ``quality_check.split_blocks``."""
    text = text or ""
    pos = 0
    for gap in [*_BLOCK_GAP.finditer(text), None]:
        end = gap.start() if gap else len(text)
        chunk = text[pos:end]
        if chunk.strip():
            start = pos + len(chunk) - len(chunk.lstrip())
            block = chunk.strip()
            yield start, start + len(block), block
        if gap:
            pos = gap.end()
