"""The summary check: Claude reads the chapter text, piece by piece, against the chapter guide.

The guide is made from the real PDF, so words that do not fit it point at reading mistakes.
Claude answers JSON only, with short quotes, never copied text. A quote that is not found exactly
in its piece is dropped (it was made up or changed). Found quotes become ``summary_check`` spots.

A piece lying entirely inside a jumbled page spot is skipped: that page goes to the fixing step
whole, with its full-page picture. A content-filter block on one piece skips that piece with a note.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.services.claude_code import ContentFilterBlocked
from app.services.finding import finish
from app.services.finding.spots import LAYOUT, WORD, Spot, blocks_with_spans, spot

logger = logging.getLogger(__name__)

NAME = "summary_check"
PIECE_WORDS = 1500  # about this many words per Claude call
PARALLEL = 3  # calls at once
MAX_QUOTE_WORDS = 12

Check = Callable[[Dict[str, Any], str], Tuple[Optional[List[Dict[str, Any]]], Dict[str, Any]]]


def split_pieces(text: str, words: int = 0) -> List[Tuple[int, int]]:
    """``(start, end)`` spans of about ``words`` words each, cut only between blocks."""
    words = words or PIECE_WORDS
    pieces: List[Tuple[int, int]] = []
    start = end = count = 0
    for b_start, b_end, block in blocks_with_spans(text):
        if count == 0:
            start = b_start
        end = b_end
        count += len(block.split())
        if count >= words:
            pieces.append((start, end))
            count = 0
    if count:
        pieces.append((start, end))
    return pieces


def _where(piece: str, quote: str, base: int, taken: List[Spot]) -> int:
    """Index in ``piece`` of ``quote``: the first occurrence no other spot covers, else the first; -1 if absent."""
    first = at = piece.find(quote)
    while at >= 0:
        lo, hi = base + at, base + at + len(quote)
        if not any(t["start"] < hi and lo < t["end"] for t in taken):
            return at
        at = piece.find(quote, at + 1)
    return first


def _quote_spots(items: List[Dict[str, Any]], text: str, start: int, end: int, taken: List[Spot]) -> List[Spot]:
    piece = text[start:end]
    spots: List[Spot] = []
    for item in items:
        quote = str(item.get("quote") or "").strip()
        if not quote or len(quote.split()) > MAX_QUOTE_WORDS:
            continue
        at = _where(piece, quote, start, taken + spots)
        if at < 0:
            continue
        kind = LAYOUT if item.get("kind") == LAYOUT else WORD
        reason = str(item.get("reason") or "").strip() or "does not fit the summary"
        spots.append(spot(start + at, start + at + len(quote), kind, NAME, reason))
    return spots


def run_check(text: str, guide: Dict[str, Any], check: Check, page_spots: List[Spot]) -> Dict[str, Any]:
    """``{"spots", "pieces", "skipped": [notes], "usage"}``. A Claude error other than the
    content filter is raised (the step fails with its message)."""
    from app.services.llm_service import add_usage

    pages = [s for s in page_spots if "page" in s]
    pieces = [p for p in split_pieces(text)
              if not any(s["start"] <= p[0] and p[1] <= s["end"] for s in pages)]
    usage: Dict[str, Any] = {}
    notes: List[str] = []

    abort = threading.Event()

    def one(span: Tuple[int, int]):
        if abort.is_set():
            return "stopped", {}
        try:
            return check(guide, text[span[0]:span[1]])
        except ContentFilterBlocked:
            return "blocked", {}
        except Exception:
            abort.set()  # pieces not started yet make no Claude call
            raise

    spots: List[Spot] = []
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        futures = [pool.submit(one, p) for p in pieces]
        try:
            results = [f.result() for f in futures]
        except Exception:
            for f in futures:
                f.cancel()
            raise
    for n, (span, (items, used)) in enumerate(zip(pieces, results, strict=True), 1):
        add_usage(usage, used)
        if items == "blocked":
            notes.append(f"piece {n}: the AI's content filter blocked it, so it was skipped")
        elif items is None:
            notes.append(f"piece {n}: the AI's answer could not be read, so it was skipped")
        else:
            spots.extend(s for s in _quote_spots(items, text, *span, page_spots)
                         if not any(s["start"] < p["end"] and p["start"] < s["end"] for p in pages))
    return {"spots": spots, "pieces": len(pieces), "skipped": notes, "usage": usage}


def merge(free_spots: List[Spot], claude_spots: List[Spot]) -> List[Spot]:
    """The free detectors' spots and Claude's together, finished; page spots stay as they are."""
    pages = [s for s in free_spots if "page" in s]
    rest = [s for s in free_spots if "page" not in s]
    merged = finish(rest + claude_spots)
    return sorted(merged + pages, key=lambda s: (s["start"], s["end"]))
