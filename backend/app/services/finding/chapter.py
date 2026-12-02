"""Finding for a whole chapter: every detector, plus the jumbled-page safety net.

The detectors judge single spots. A scanned page that OCR read out of order (columns, charts,
scripts) fills with spots, and each fix would be a guess. Such a page is better sent whole to the
fixing step with its full-page picture, so it becomes ONE ``layout`` spot (``page`` set, reason
``page: ...``) covering the page's text, with the spots it replaced kept in ``parts``.

A scanned page is **jumbled** when either
- Tesseract's reading and the chapter text disagree heavily on it: at least ``UNMATCHED_SHARE`` of
  the words Tesseract read (at least ``MIN_PAGE_WORDS`` of them) are not matched, in order, to the
  chapter's words; or
- it holds at least ``SPOTS_MIN`` spots.
Computer-made pages are never read by Tesseract, so they are never jumbled.

On the first and last page of the chapter the unmatched words at the start / end of the page are
ignored: a chapter may begin or end mid-page, and the other chapter's words are not a disagreement.
Words on the page's first and last text lines (page numbers, running headers) are ignored too: Echo
drops them on purpose.
"""
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional

from app.services.finding import DEFAULT_DETECTORS, find_all, second_reader
from app.services.finding.align import chapter_index, opcodes, read_words, text_words
from app.services.finding.regions import is_region
from app.services.finding.spots import LAYOUT, Spot

NAME = "jumbled_page"

# Bump when the spots or the jumbled rule change: stored sidecars are then made again.
FIND_VERSION = 6  # 3: unreadable characters (U+FFFD) are spots; 4: their pictures come from the right page; 5: asked twice, placed without letters; 6: spot markers stripped from answers

# Share of a page's Tesseract words that find no place in the chapter text, in order. On the eval
# scans (not jumbled) the share stays under about 10% (a few misread words per page); a page read
# in the wrong order matches only the longest runs, which leaves well over half unmatched. 25% sits
# between, closer to the clean side, because a wrong "jumbled" costs a whole-page picture.
UNMATCHED_SHARE = 0.25
# Pages with fewer Tesseract words than this (a picture page, a chapter's last few lines) are too
# short to judge by share.
MIN_PAGE_WORDS = 30
# A chapter may begin or end mid-page. Unmatched words before / after the first solid run of this
# many matched words (on the chapter's first / last page only) are the neighbouring text, not a
# disagreement. A jumbled page has no such run, so it is never trimmed away.
ANCHOR_RUN = 8
# A page with this many spots is a mess whatever the share says (a region counts its parts).
SPOTS_MIN = 8


def _weight(s: Spot) -> int:
    return max(1, len(s.get("parts") or [])) if is_region(s) else 1


def _anchor(idx: List[int], matched: List[bool]) -> int:
    """How many words at the front of ``idx`` come before its first run of ``ANCHOR_RUN`` matched
    words; 0 when there is no such run."""
    run = 0
    for k, n in enumerate(idx):
        run = run + 1 if matched[n] else 0
        if run >= ANCHOR_RUN:
            return k + 1 - run
    return 0


def page_readings(text: str, lines) -> Dict[int, Dict[str, Any]]:
    """Per page Tesseract read: ``{"words", "unmatched", "start", "end"}``. ``start``/``end`` are
    the chapter text span the page's words stand for (``None`` when none of them found a place).
    ``lines`` is ``second_reader.read_lines`` output."""
    read = read_words(lines)
    chapter = text_words(text)
    if not read or not chapter:
        return {}
    ops = opcodes(read, chapter)
    where = chapter_index(ops)
    matched = [False] * len(read)
    for op, a1, a2, _, _ in ops:
        if op == "equal":
            for n in range(a1, a2):
                matched[n] = True
    by_page: Dict[int, List[int]] = {}
    for n, word in enumerate(read):
        if not word.info.get("edge"):
            by_page.setdefault(word.info["page"], []).append(n)
    first, last = min(by_page, default=0), max(by_page, default=0)
    out: Dict[int, Dict[str, Any]] = {}
    for page, idx in sorted(by_page.items()):
        if page == first:
            idx = idx[_anchor(idx, matched):]
        if page == last:
            idx = idx[:len(idx) - _anchor(idx[::-1], matched)]
        ranges = [where[n] for n in idx if where[n][1] > where[n][0]]
        start = end = None
        if ranges:
            start = chapter[min(r[0] for r in ranges)].start
            end = chapter[max(r[1] for r in ranges) - 1].end
        out[page] = {"words": len(idx), "unmatched": sum(1 for n in idx if not matched[n]),
                     "start": start, "end": end}
    return out


def _boundary(text: str, left: Dict[str, Any], right: Dict[str, Any]) -> int:
    """Where two adjacent jumbled pages meet: midway between where the left one's mapped words end
    and the right one's begin (their fragments can overlap), moved on to the next space."""
    ends = [v for v in (left["end"], right["start"]) if v is not None]
    at = sum(ends) // len(ends)
    gap = re.compile(r"\s").search(text, at)
    return gap.start() if gap else len(text)


def _widen(entry: Dict[str, Any], readings: Dict[int, Dict[str, Any]], cuts: Dict[int, int],
           chapter_pages: List[int], size: int) -> None:
    """A jumbled page's words barely match, so its mapped span is only a fragment of its text. The
    page's text runs from where the previous page's ends to where the next page's starts (the
    chapter's start / end for its first / last page); a neighbour that was not read leaves that side.
    Next to another jumbled page the two meet at one cut (``cuts[page]`` = where ``page`` ends), so
    spans never overlap or leave a gap. Next to a clean page the clean page's own end/start is used:
    its words are matched, so its text is not pulled in."""
    page = entry["page"]
    before, after = readings.get(page - 1), readings.get(page + 1)
    if page - 1 in cuts:
        entry["start"] = cuts[page - 1]
    elif before and before["end"] is not None:
        entry["start"] = min(entry["start"], before["end"])
    elif page == min(chapter_pages, default=page):
        entry["start"] = 0
    if page in cuts:
        entry["end"] = max(cuts[page], entry["start"])
    elif after and after["start"] is not None:
        entry["end"] = max(entry["end"], after["start"])
    elif page == max(chapter_pages, default=page):
        entry["end"] = size


def jumbled_pages(spots: List[Spot], readings: Dict[int, Dict[str, Any]], chapter_pages: List[int] = (),
                  text: str = "") -> List[Dict[str, Any]]:
    """The ``pages`` entries: one per scanned page read, with whether it is jumbled and why."""
    entries = []
    for page, r in readings.items():
        start, end = r["start"], r["end"]
        entry = {"page": page, "jumbled": False, "reason": "", "start": start or 0, "end": end or 0}
        if start is not None:
            inside = sum(_weight(s) for s in spots if start <= s["start"] <= end)
            share = r["unmatched"] / r["words"] if r["words"] else 0.0
            if r["words"] >= MIN_PAGE_WORDS and share >= UNMATCHED_SHARE:
                entry.update(jumbled=True, reason=f"{share:.0%} of the words Tesseract read are not in the text, in order")
            elif inside >= SPOTS_MIN:
                entry.update(jumbled=True, reason=f"{inside} spots on one page")
        entries.append(entry)
    jumbled = {e["page"]: e for e in entries if e["jumbled"]}
    cuts = {p: _boundary(text, readings[p], readings[p + 1]) for p in jumbled if p + 1 in jumbled}
    for entry in jumbled.values():
        _widen(entry, readings, cuts, list(chapter_pages), len(text))
    return entries


def _page_spots(spots: List[Spot], pages: List[Dict[str, Any]]) -> List[Spot]:
    """``spots`` with each jumbled page's spots replaced by one page spot (spots kept in ``parts``)."""
    spots = list(spots)
    page_spots: List[Spot] = []
    for entry in pages:
        if not entry["jumbled"]:
            continue
        start, end = entry["start"], entry["end"]
        inside = [s for s in spots if start <= s["start"] <= end]
        spots = [s for s in spots if not (start <= s["start"] <= end)]
        parts = [{"start": s["start"], "end": s["end"], "reason": s["reason"]} for s in inside]
        page_spot: Spot = {"start": start, "end": end, "kind": LAYOUT,
                           "detector": NAME, "reason": f"page: {entry['reason']}", "page": entry["page"],
                           "parts": parts}
        page_spots.append(page_spot)
    return sorted(spots + page_spots, key=lambda s: (s["start"], s["end"]))


def find_chapter(text: str, pdf_path: str, pages: List[int]) -> Dict[str, Any]:
    """``{"spots": [...], "pages": [{"page", "jumbled", "reason", "start", "end"}, ...]}``.

    Runs the default detectors, then the safety net above. ``pages`` are the chapter's 1-based PDF pages."""
    context = {"pdf_path": pdf_path, "pages": pages}
    spots = find_all(text, context, DEFAULT_DETECTORS)
    page_entries = jumbled_pages(spots, page_readings(text, second_reader.read_lines(context)), pages, text)
    return {"spots": _page_spots(spots, page_entries), "pages": page_entries}


# ---------------------------------------------------------------- the agent's sidecar
def spots_path(cache_dir: str, book_id: str, chapter_id: str) -> str:
    return os.path.join(cache_dir, f"{book_id}_{chapter_id}.spots.json")


def text_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def read_sidecar(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def page_range(pages: List[int]) -> List[int]:
    return [min(pages), max(pages)] if pages else []


def is_current(sidecar: Optional[Dict[str, Any]], text: str, pages: List[int],
               check_key: Optional[Dict[str, Any]] = None) -> bool:
    """Made by this ``FIND_VERSION`` for this text and this page range (and, when ``check_key`` is
    given, by the summary check with the same guide and rules)."""
    return (bool(sidecar) and sidecar.get("version") == FIND_VERSION and sidecar.get("text_hash") == text_hash(text)
            and sidecar.get("page_range") == page_range(pages)
            and (check_key is None or (sidecar.get("check") or {}).get("key") == check_key))


def write_sidecar(path: str, text: str, pages: List[int], result: Dict[str, Any]) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": FIND_VERSION, "text_hash": text_hash(text), "page_range": page_range(pages), **result}, f)
    os.replace(tmp, path)
