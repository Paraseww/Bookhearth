"""Page evidence: where each chapter word sits on the real page.

For every word of the chapter text (``align.text_words``) ``chapter_layout`` gives a ``PageWord``
(page, paragraph, line, box, size, font, edge) or ``None``. The decisions in ``layout_fix`` rely on
these and on nothing else, so a word without a confident match is simply "no evidence".

- **scanned pages**: Tesseract's words (``pieces._alignment``); its block/par/line numbers give the
  paragraphs and lines, pixels become points with the page's dpi.
- **computer-made pages**: pdfium's words, lines grouped and told into paragraphs with the same
  rules as the picture pieces (``pieces.group_lines`` / ``same_paragraph``), aligned to the chapter
  with ``align.opcodes``; the font is the font of the word's first letter.

A "confident match" is an ``equal`` opcode between the read word and the chapter word.
"""
import ctypes
import statistics
import threading
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from app.services.finding.align import _SPLIT, chapter_index, norm, opcodes, read_words, text_words
from app.services.finding.page_pictures import _pdfium_lock, scanned_pages
from app.services.fixing import pieces
from app.services.fixing.pieces import Box, group_lines, same_paragraph

# A word taller than this many times the median is a heading or a big initial, not body text.
BODY_SIZE_SLACK = 1.12  # = heading_check.BIGGER

_cache: Dict[Any, List[Optional["PageWord"]]] = {}  # layouts, newest last
_CACHE_MAX = 8
_cache_lock = threading.Lock()


@dataclass(frozen=True)
class PageWord:
    """Where one chapter word sits on the real page (frozen: cached layouts are shared)."""

    page: int
    para: Tuple[int, int]  # (page, paragraph number on that page)
    line: Tuple[int, int]  # (page, line number on that page)
    box: Tuple[float, float, float, float]  # left, top, right, bottom in points, origin top left
    size: float  # computer-made pages: the font size; scanned pages: the word's box height (follows its letters, noisy)
    line_size: float  # the line's biggest ``size``, points: compare this with ``body_size``
    font: Optional[str]  # computer-made pages only
    edge: bool  # on the page's first or last text line (on computer-made pages running headers count)


def _scanned(text: str, pdf_path: str, pages: List[int]) -> Dict[int, PageWord]:
    """Chapter word index -> PageWord for the scanned pages (equal words only)."""
    chapter, read, where = pieces._alignment(text, pdf_path, pages)
    if not chapter or not read:
        return {}
    dpis = pieces._page_dpis(pdf_path, pages)
    numbers: Dict[Tuple[Any, ...], int] = {}  # (kind, page, block, par[, line]) -> running number

    def number(kind: str, *key: int) -> int:
        page = key[0]
        full = (kind,) + key
        if full not in numbers:
            numbers[full] = 1 + sum(1 for k in numbers if k[0] == kind and k[1] == page)
        return numbers[full]

    tallest: Dict[Tuple[int, int, int, int], float] = {}
    for word in read:
        i = word.info
        if "box" in i and i.get("page") in dpis:
            k = (i["page"], i["block"], i["par"], i["line"])
            tallest[k] = max(tallest.get(k, 0.0), i["box"][3] * 72.0 / dpis[i["page"]])
    out: Dict[int, PageWord] = {}
    for n, word in enumerate(read):
        b1, b2 = where.get(n, (0, 0))
        info = word.info
        if b2 - b1 != 1 or chapter[b1].norm != word.norm or "box" not in info or info["page"] not in dpis:
            continue  # not an equal word
        page, f = info["page"], 72.0 / dpis[info["page"]]
        left, top, w, h = info["box"]
        out[b1] = PageWord(
            page=page,
            para=(page, number("par", page, info["block"], info["par"])),
            line=(page, number("line", page, info["block"], info["par"], info["line"])),
            box=(left * f, top * f, (left + w) * f, (top + h) * f),
            size=h * f, line_size=tallest[(page, info["block"], info["par"], info["line"])], font=None, edge=bool(info.get("edge")))
    return out


def _char_size(pdfium_c, textpage, index: int) -> float:
    """A letter's real size in points: the font size times the scale of its text matrix.

    Some PDFs write all text at font size 1 and scale it with the matrix ("Men Are from Mars": size 1,
    matrix 11.04), so the font size alone says nothing about which lines are bigger.
    """
    size = pdfium_c.FPDFText_GetFontSize(textpage, index)
    matrix = pdfium_c.FS_MATRIX()
    if pdfium_c.FPDFText_GetMatrix(textpage, index, ctypes.byref(matrix)):
        scale = abs(matrix.a * matrix.d - matrix.b * matrix.c) ** 0.5
        if scale > 0:
            size *= scale
    return size


def _pdf_page_words(page) -> List[Tuple[str, Box, Optional[str], float]]:
    """``(word, box in points from the top left, font of its first letter, font size in points)`` in reading order."""
    import pypdfium2.raw as pdfium_c

    height = page.get_height()
    textpage = page.get_textpage()
    try:
        content = textpage.get_text_range()
        buf = ctypes.create_string_buffer(128)
        flags = ctypes.c_int()
        words = []
        for m in _SPLIT.finditer(content):
            if not norm(m.group()):
                continue
            found = [(i, textpage.get_charbox(i)) for i in range(m.start(), m.end())]
            found = [(i, b) for i, b in found if b[2] > b[0]]
            if not found:
                continue
            indices, boxes = [i for i, _ in found], [b for _, b in found]
            pdfium_c.FPDFText_GetFontInfo(textpage, indices[0], buf, 128, ctypes.byref(flags))
            font = buf.value.decode("utf-8", "ignore") or None
            fsize = statistics.median(_char_size(pdfium_c, textpage, i) for i in indices)
            words.append((m.group(), (min(b[0] for b in boxes), height - max(b[3] for b in boxes),
                                      max(b[2] for b in boxes), height - min(b[1] for b in boxes)), font, fsize))
        return words
    finally:
        textpage.close()


def _computer_made(text: str, pdf_path: str, pages: List[int]) -> Dict[int, PageWord]:
    """Chapter word index -> PageWord for computer-made pages (equal words only)."""
    import pypdfium2

    lines: List[Tuple[List[Any], Dict[str, Any]]] = []
    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            for number in pages:
                page = pdf[number - 1]
                try:
                    words = _pdf_page_words(page)
                finally:
                    page.close()
                boxes = [b for _, b, _, _ in words]
                groups = group_lines(boxes)
                info = [(min(boxes[i][0] for i in g), min(boxes[i][1] for i in g), max(boxes[i][3] for i in g))
                        for g in groups]
                para = 0
                for k, group in enumerate(groups):
                    if k == 0 or not same_paragraph(info[k - 1], info[k]):
                        para += 1
                    lines.append(([(words[i][0], {"box": boxes[i], "font": words[i][2], "fsize": words[i][3]}) for i in group],
                                  {"page": number, "para": para, "line": k + 1,
                                   "line_size": max(words[i][3] for i in group),
                                   "edge": k in (0, len(groups) - 1)}))
        finally:
            pdf.close()
    chapter, read = text_words(text), read_words(lines)
    if not chapter or not read:
        return {}
    out: Dict[int, PageWord] = {}
    for n, (b1, b2) in chapter_index(opcodes(read, chapter)).items():
        info = read[n].info
        if b2 - b1 != 1 or chapter[b1].norm != read[n].norm or "box" not in info:
            continue
        box = info["box"]
        out[b1] = PageWord(page=info["page"], para=(info["page"], info["para"]), line=(info["page"], info["line"]),
                           box=box, size=info["fsize"], line_size=info["line_size"], font=info.get("font"), edge=info["edge"])
    return out


def chapter_layout(text: str, pdf_path: str, pages: List[int]) -> List[Optional[PageWord]]:
    """One entry per ``text_words(text)`` word: where it sits on the page, ``None`` without a confident match."""
    key = pieces._key(pdf_path, pages)
    full = (key, hash(text)) if key else None
    if full is not None:
        with _cache_lock:
            if full in _cache:
                return _cache[full]
    found: Dict[int, PageWord] = {}
    scanned = set(scanned_pages({"pdf_path": pdf_path, "pages": pages}))
    other = [p for p in pages if p not in scanned]
    if other:
        found.update(_computer_made(text, pdf_path, other))
    if scanned:
        found.update(_scanned(text, pdf_path, sorted(scanned)))
    result: List[Optional[PageWord]] = [found.get(i) for i in range(len(text_words(text)))]
    if full is not None:
        with _cache_lock:
            while len(_cache) >= _CACHE_MAX:
                _cache.pop(next(iter(_cache)), None)
            _cache[full] = result
    return result


def page_columns(layout: List[Optional[PageWord]], page: int) -> Tuple[float, float]:
    """Median left and right edge of the page's lines; ``(0.0, 0.0)`` when the page has no evidence."""
    edges: Dict[Tuple[int, int], List[float]] = {}
    for w in layout:
        if w is not None and w.page == page:
            e = edges.setdefault(w.line, [w.box[0], w.box[2]])
            e[0], e[1] = min(e[0], w.box[0]), max(e[1], w.box[2])
    if not edges:
        return 0.0, 0.0
    return (statistics.median(e[0] for e in edges.values()), statistics.median(e[1] for e in edges.values()))


def body_size(layout: List[Optional[PageWord]]) -> float:
    """Typical line size of the body text, to compare with a word's ``line_size`` (a heading is
    ``BODY_SIZE_SLACK`` or more times bigger). One value per line, not per word: the median of all
    lines, then of the lines not bigger than ``BODY_SIZE_SLACK`` times it (headings are few and
    big; the layout has no heading flag). On computer-made pages ``line_size`` is the real font
    size; on scanned pages it is the tallest word box (descenders and ascenders make it vary a little).
    ``0.0`` without evidence."""
    lines = {w.line: w.line_size for w in layout if w is not None}
    if not lines:
        return 0.0
    sizes = list(lines.values())
    first = statistics.median(sizes)
    return statistics.median([s for s in sizes if s <= first * BODY_SIZE_SLACK] or sizes)
