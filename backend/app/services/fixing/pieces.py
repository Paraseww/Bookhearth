"""Picture pieces: a cut-out of the real PDF page around a spot, for Claude to compare with the text.

Positions we already have, no block map:

- **scanned pages**: Tesseract's word boxes (``second_reader``, TSV cached) aligned to the chapter
  text (``align``); the piece is widened to the whole Tesseract paragraph (page, block, par).
- **computer-made pages**: pdfium character boxes of the spot's words, found by searching the
  words on the chapter's pages (a repeated phrase is told apart by the words around it); widened to
  neighbouring lines with the same left edge and line spacing.

The piece is padded ``PAD_PT``, rendered at ``SCALE`` x, and saved as a grayscale JPEG. A spot that
runs over a page break gives one piece per page. A page spot gives the whole page (``PAGE_PX`` high).
``piece_for`` returns ``None`` when the spot's words cannot be found.
"""
import io
import re
import logging
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from app.services.finding import second_reader
from app.services.finding.align import _SPLIT, chapter_index, norm, opcodes, read_words, text_words
from app.services.finding.page_pictures import _pdfium_lock, scanned_pages

logger = logging.getLogger(__name__)

PAD_PT = 6
SCALE = 2.0
PAGE_PX = 1000
JPEG_QUALITY = 70
CONTEXT_WORDS = 3  # words either side that tell apart repeated quotes
ANCHOR_WORDS = 8  # a long spot is found by its first and last words
LINE_GAP = 1.6  # a neighbouring line belongs to the paragraph up to this many line pitches away
EDGE_TOL = 0.6  # ... when its left edge is within this many line heights

Box = Tuple[float, float, float, float]  # left, top, right, bottom in points, origin top left

_cache: Dict[Any, Any] = {}  # alignments, newest last
_dpi_cache: Dict[Any, Any] = {}  # page dpis, kept apart so they never evict alignments
_cache_lock = threading.Lock()
_DPI_CACHE_MAX = 16
_CACHE_MAX = 8


def _key(pdf_path: str, pages: List[int]) -> Optional[Tuple[Any, ...]]:
    try:
        stat = os.stat(pdf_path)
    except OSError:
        return None
    return (os.path.abspath(pdf_path), stat.st_size, stat.st_mtime_ns, tuple(pages))


def _alignment(text: str, pdf_path: str, pages: List[int]):
    """``(chapter words, read words, chapter index)`` for the scanned pages; remembered for the last chapters."""
    key = _key(pdf_path, pages)
    full = (key, hash(text)) if key else None
    if full is not None:
        with _cache_lock:
            if full in _cache:
                return _cache[full]
    lines = second_reader.read_lines({"pdf_path": pdf_path, "pages": pages})
    read, chapter = read_words(lines), text_words(text)
    where = chapter_index(opcodes(read, chapter)) if read and chapter else {}
    result = (chapter, read, where)
    if full is not None:
        with _cache_lock:
            while len(_cache) >= _CACHE_MAX:
                _cache.pop(next(iter(_cache)), None)
            _cache[full] = result
    return result


def _chapter_range(chapter, start: int, end: int) -> Tuple[int, int]:
    """Chapter word indices ``[ws, we)`` the span covers; for a point (missing text) ``ws == we``."""
    ws = next((i for i, w in enumerate(chapter) if w.end > start), len(chapter))
    we = next((i for i, w in enumerate(chapter) if w.start >= end), len(chapter))
    return ws, max(ws, we)


def _scanned_boxes(spot, text, pdf_path, pages, dpis) -> Dict[int, List[Box]]:
    """Per page, the boxes (points) of the Tesseract paragraphs holding the spot's words."""
    chapter, read, where = _alignment(text, pdf_path, pages)
    if not chapter or not read:
        return {}
    ws, we = _chapter_range(chapter, spot["start"], spot["end"])
    picked = []
    for n, (b1, b2) in where.items():
        if (b2 > b1 and b1 < max(we, ws + 1) and b2 > ws) or (b2 == b1 and ws <= b1 <= we):
            picked.append(n)
    if not picked:  # a point between words: the words either side
        picked = [n for n, (b1, b2) in where.items() if b2 > b1 and (b2 == ws or b1 == we)]
    if not picked:
        return {}
    wanted = {(read[n].info["page"], read[n].info["block"], read[n].info["par"]) for n in picked}
    out: Dict[int, List[Box]] = {}
    for word in read:
        info = word.info
        if (info["page"], info["block"], info["par"]) in wanted and "box" in info:
            left, top, w, h = info["box"]
            f = 72.0 / dpis[info["page"]]
            out.setdefault(info["page"], []).append((left * f, top * f, (left + w) * f, (top + h) * f))
    return out


def _page_dpis(pdf_path: str, pages: List[int]) -> Dict[int, float]:
    from app.services.finding.page_pictures import page_pictures

    key = _key(pdf_path, pages)
    if key is not None:
        with _cache_lock:
            if key in _dpi_cache:
                return _dpi_cache[key]
    dpis = {page: dpi for page, _image, dpi in page_pictures(pdf_path, pages)}
    if key is not None:
        with _cache_lock:
            while len(_dpi_cache) >= _DPI_CACHE_MAX:
                _dpi_cache.pop(next(iter(_dpi_cache)), None)
            _dpi_cache[key] = dpis
    return dpis


# ------------------------------------------------------------------ computer-made pages

def _pdf_words(page) -> List[Tuple[str, Box]]:
    """The page's words, ``(normalised, box in points from the top left)``, in reading order."""
    height = page.get_height()
    textpage = page.get_textpage()
    try:
        content = textpage.get_text_range()
        words = []
        for m in _SPLIT.finditer(content):
            n = norm(m.group())
            if not n:
                continue
            boxes = [textpage.get_charbox(i) for i in range(m.start(), m.end())]
            boxes = [b for b in boxes if b[2] > b[0]]
            if not boxes:
                continue
            words.append((n, (min(b[0] for b in boxes), height - max(b[3] for b in boxes),
                              max(b[2] for b in boxes), height - min(b[1] for b in boxes))))
        return words
    finally:
        textpage.close()


UNREADABLE = "\ufffd"


def _same(page_word: str, chapter_word: str) -> bool:
    """Equal words; a chapter word marked with U+FFFD (it held a glyph the PDF has no letter for) stands
    for any page word with the same first letter that holds its readable letters in order: ``v\ufffd``
    matches the PDF's own ``v8``, ``lam\ufffdp`` matches ``lamp`` or ``lam8p``."""
    if chapter_word.endswith(UNREADABLE):
        stem = chapter_word[:-1]
        if not stem:
            return True  # a spot with no letters at all ("\ufffd\ufffd"): its neighbours place it
        if not page_word.startswith(stem[0]):
            return False
        rest = iter(page_word)
        return all(c in rest for c in stem)  # a subsequence
    return page_word == chapter_word


def _hits(words: List[str], i: int, before: List[str], after: List[str], length: int) -> int:
    """How many of the words around a run starting at ``i`` (``length`` long) match."""
    score = sum(1 for k, w in enumerate(reversed(before)) if i - 1 - k >= 0 and _same(words[i - 1 - k], w))
    return score + sum(1 for k, w in enumerate(after) if i + length + k < len(words) and _same(words[i + length + k], w))


def _place_letterless(words: List[str], before: List[str], after: List[str]) -> Tuple[Optional[int], int]:
    """The page word standing for a spot with no letters, and its score: the words before it plus the best
    of the words after it. The PDF may have lost or added a word right after the spot; that slack costs a point,
    so a page whose words line up exactly wins."""
    best, best_score = None, 0
    for i in range(len(words)):
        score = _hits(words, i, before, [], 1)
        score += max(sum(1 for k, w in enumerate(after) if 0 <= i + 1 + skip + k < len(words)
                         and _same(words[i + 1 + skip + k], w)) - (1 if skip else 0)
                     for skip in (-1, 0, 1))
        if score > best_score:
            best, best_score = i, score
    return best, best_score


def _find_run(words: List[str], run: List[str], before: List[str], after: List[str]) -> Optional[int]:
    """Index in ``words`` where ``run`` starts; with repeats, the one best matching the words around it."""
    best, best_score = None, -1
    for i in range(len(words) - len(run) + 1):
        if not all(_same(words[i + k], w) for k, w in enumerate(run)):
            continue
        score = _hits(words, i, before, after, len(run))
        if score > best_score:
            best, best_score = i, score
    return best


def group_lines(boxes: List[Box]) -> List[List[int]]:
    """Word indices per line, for word boxes in reading order: a word joins the line before it when
    its middle is within half its height of that line's first word."""
    lines: List[List[int]] = []
    for i, b in enumerate(boxes):
        mid = (b[1] + b[3]) / 2
        if lines and abs(mid - (boxes[lines[-1][0]][1] + boxes[lines[-1][0]][3]) / 2) < (b[3] - b[1]) * 0.5:
            lines[-1].append(i)
        else:
            lines.append([i])
    return lines


def same_paragraph(line_a: Tuple[float, float, float], line_b: Tuple[float, float, float]) -> bool:
    """Whether two lines, each ``(left, top, bottom)``, belong to one paragraph: left edges close
    (a first line may be indented) and tops within ``LINE_GAP`` line pitches."""
    height = max(line_a[2] - line_a[1], 1.0)
    return (abs(line_a[0] - line_b[0]) <= EDGE_TOL * height * 3
            and 0 <= abs(line_b[1] - line_a[1]) <= LINE_GAP * 1.4 * height)


def _paragraph(words: List[Tuple[str, Box]], first: int, last: int) -> List[Box]:
    """Boxes of words ``[first, last]`` widened to whole lines and the paragraph's neighbouring lines."""
    boxes = [b for _, b in words]
    lines = group_lines(boxes)
    info = [(min(boxes[i][0] for i in ln), min(boxes[i][1] for i in ln), max(boxes[i][3] for i in ln)) for ln in lines]
    inside = [k for k, ln in enumerate(lines) if ln[-1] >= first and ln[0] <= last]
    if not inside:
        return []
    lo, hi = inside[0], inside[-1]
    while lo > 0 and same_paragraph(info[lo], info[lo - 1]):
        lo -= 1
    while hi < len(lines) - 1 and same_paragraph(info[hi], info[hi + 1]):
        hi += 1
    return [boxes[i] for k in range(lo, hi + 1) for i in lines[k]]


def _pdf_boxes(spot, text, pdf_path, pages) -> Dict[int, List[Box]]:
    import pypdfium2

    chapter = text_words(text)
    ws, we = _chapter_range(chapter, spot["start"], spot["end"])
    # A word whose token holds U+FFFD keeps a mark, so it can match the PDF's own (mis-mapped) word.
    norms = [w.norm + (UNREADABLE if UNREADABLE in re.match(r"\S*", text[w.start:]).group() else "")
             for w in chapter]
    if we == ws and UNREADABLE in text[spot["start"]:spot["end"]]:
        # Nothing readable in the spot: one page word of any spelling, placed by the words around it.
        head, tail = [UNREADABLE], None
        letterless = True
        around_before, around_after = norms[max(0, ws - CONTEXT_WORDS):ws], norms[ws:ws + CONTEXT_WORDS]
    else:
        letterless = False
    if letterless:
        pass
    elif we > ws:
        run = norms[ws:we]
        head = run[:ANCHOR_WORDS]
        tail = run[-ANCHOR_WORDS:] if len(run) > ANCHOR_WORDS else None
        around_before, around_after = norms[max(0, ws - CONTEXT_WORDS):ws], norms[we:we + CONTEXT_WORDS]
    else:  # missing text: the words either side of the point
        head = norms[max(0, ws - 2):ws] + norms[ws:ws + 2]
        tail = None
        around_before, around_after = norms[max(0, ws - 2 - CONTEXT_WORDS):max(0, ws - 2)], norms[ws + 2:ws + 2 + CONTEXT_WORDS]
    if not head:
        return {}
    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            found = None
            for number in pages:
                page = pdf[number - 1]
                try:
                    words = _pdf_words(page)
                finally:
                    page.close()
                if not words:
                    continue
                plain = [n for n, _ in words]
                if letterless:
                    i, score = _place_letterless(plain, around_before, around_after)
                    if i is None:
                        continue
                    if found is None or score > found[0]:
                        found = (score, number, words, i)
                    continue
                i = _find_run(plain, head, around_before, around_after if tail is None else [])
                if i is None:
                    continue
                score = _hits(plain, i, around_before, around_after if tail is None else [], len(head))
                if found is None or score > found[0]:
                    found = (score, number, words, i)
            if found is None:
                return {}
            _, number, words, i = found
            out: Dict[int, List[Box]] = {}
            last_word = i + len(head) - 1
            if tail is not None:
                plain = [n for n, _ in words]
                j = _find_run(plain[i:], tail, [], around_after)
                if j is not None:
                    last_word = i + j + len(tail) - 1
                else:  # the rest of the spot runs onto the next page
                    last_word = len(words) - 1
                    nxt = pdf[number] if number < len(pdf) and number + 1 in pages else None
                    if nxt is not None:
                        try:
                            more = _pdf_words(nxt)
                        finally:
                            nxt.close()
                        k = _find_run([n for n, _ in more], tail, [], around_after)
                        if k is not None:
                            out[number + 1] = _paragraph(more, 0, k + len(tail) - 1)
            out[number] = _paragraph(words, i, last_word)
            return {p: b for p, b in out.items() if b}
        finally:
            pdf.close()


# ------------------------------------------------------------------ pictures

def _jpeg(image) -> bytes:
    buffer = io.BytesIO()
    image.convert("L").save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()


def _render(pdf_path: str, page_number: int, bbox: Optional[Box], height_px: Optional[int] = None):
    """The page (or ``bbox`` of it, points) rendered; ``height_px`` fixes the whole page's pixel height."""
    import pypdfium2

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            page = pdf[page_number - 1]
            try:
                width_pt, height_pt = page.get_size()
                scale = SCALE if height_px is None else height_px / height_pt
                if bbox is None:
                    bbox = (0.0, 0.0, width_pt, height_pt)
                else:
                    bbox = (max(0.0, bbox[0] - PAD_PT), max(0.0, bbox[1] - PAD_PT),
                            min(width_pt, bbox[2] + PAD_PT), min(height_pt, bbox[3] + PAD_PT))
                image = page.render(scale=scale).to_pil()
            finally:
                page.close()
        finally:
            pdf.close()
    crop = tuple(round(v * scale) for v in bbox)
    return bbox, image.crop(crop)


def _piece(pdf_path: str, page: int, boxes: Optional[List[Box]], height_px: Optional[int] = None) -> Dict[str, Any]:
    bbox = None
    if boxes:
        bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    bbox, image = _render(pdf_path, page, bbox, height_px)
    return {"page": page, "bbox": [round(v, 1) for v in bbox], "image": _jpeg(image)}


def piece_for(spot: Dict[str, Any], text: str, pdf_path: str, pages: List[int]) -> Optional[Dict[str, Any]]:
    """``{"page", "bbox": [l, t, r, b] (points, top left origin), "image": JPEG bytes}`` for the spot.

    ``"pieces"`` (every piece, one per page) and ``"images"`` (every JPEG) are always present; the
    top-level keys are the first piece, and a spot over a page break has two. ``None`` when the spot's words cannot be found.
    """
    try:
        if spot.get("page"):
            if spot["page"] not in pages:
                return None
            pieces = [_piece(pdf_path, spot["page"], None, PAGE_PX)]
        elif not 0 <= spot["start"] <= spot["end"] <= len(text):
            return None
        else:
            scanned = set(scanned_pages({"pdf_path": pdf_path, "pages": pages}))
            per_page: Dict[int, List[Box]] = {}
            if scanned:
                per_page = _scanned_boxes(spot, text, pdf_path, sorted(scanned), _page_dpis(pdf_path, sorted(scanned)))
            other = [p for p in pages if p not in scanned]
            if not per_page and other:
                per_page = _pdf_boxes(spot, text, pdf_path, other)
            if not per_page:
                return None
            pieces = [_piece(pdf_path, p, per_page[p]) for p in sorted(per_page)]
    except Exception as e:  # a broken file or page: the fix stays "unsure"
        logger.warning(f"Could not cut a piece for the spot: {e}")
        return None
    first = dict(pieces[0])
    first["pieces"] = pieces
    first["images"] = [p["image"] for p in pieces]
    return first
