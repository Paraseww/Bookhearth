"""The PDF's own words, page by page, for the completeness guard.

Lines come from pypdfium2's stored text. A word whose characters sit inside a region the chapter shows
as a picture (an equation, figure, table, chart or contents page cut from the page) is left out: the
picture shows it. Running headers and footers are found over the whole book, once per file.
"""
import os
import threading
from typing import Dict, List, Optional, Sequence, Set, Tuple

from app.services.chapter_detector import PageLines
from app.services.completeness import running_lines

Box = Tuple[float, float, float, float]  # left, top, right, bottom in points from the page's top left
Region = Tuple[int, Box]  # (PDF page number, box)

_running_cache: Dict[Tuple[str, int, int], Set[str]] = {}
_cache_lock = threading.Lock()


def _inside(x: float, y: float, boxes: Sequence[Box]) -> bool:
    return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)


def page_lines(pdf_path: str, first: int, last: int, regions: Optional[Sequence[Region]] = None) -> List[PageLines]:
    """``[(page, lines)]`` for pages ``first..last``; characters inside a region of their page are blanked."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    by_page: Dict[int, List[Box]] = {}
    for page_no, box in regions or []:
        by_page.setdefault(page_no, []).append(box)
    out: List[PageLines] = []
    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            for number in range(max(1, first), min(last, len(pdf)) + 1):
                page = pdf[number - 1]
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range()
                    boxes = by_page.get(number)
                    if boxes:
                        text = _blank_words_in(text, textpage, page.get_height(), boxes)
                finally:
                    textpage.close()
                    page.close()
                out.append((number, [ln for ln in text.replace("\r", "").split("\n")]))
        finally:
            pdf.close()
    return out


def _blank_words_in(text: str, textpage, height: float, boxes: Sequence[Box]) -> str:
    """Blanks every word whose middle lies inside a box. Whole words only: a box edge never splits one."""
    chars = list(text)
    count = min(textpage.count_chars(), len(chars))
    i = 0
    while i < count:
        if chars[i].isspace():
            i += 1
            continue
        j = i
        left = top = float("inf")
        right = bottom = float("-inf")
        while j < count and not chars[j].isspace():
            l_, b_, r_, t_ = textpage.get_charbox(j)
            if r_ > l_ or t_ > b_:  # pdfium gives made-up characters an empty box
                left, right = min(left, l_), max(right, r_)
                top, bottom = min(top, height - t_), max(bottom, height - b_)
            j += 1
        if right >= left and _inside((left + right) / 2, (top + bottom) / 2, boxes):
            chars[i:j] = [" "] * (j - i)
        i = j
    return "".join(chars)


def book_running_lines(pdf_path: str) -> Set[str]:
    """Running headers and footers of the whole book (digit-masked), remembered per file."""
    try:
        stat = os.stat(pdf_path)
        key = (os.path.abspath(pdf_path), stat.st_size, stat.st_mtime_ns)
    except OSError:
        return set()
    with _cache_lock:
        if key in _running_cache:
            return _running_cache[key]
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            pages: List[PageLines] = []
            for i in range(len(pdf)):
                page = pdf[i]
                textpage = page.get_textpage()
                try:
                    pages.append((i + 1, textpage.get_text_range().replace("\r", "").split("\n")))
                finally:
                    textpage.close()
                    page.close()
        finally:
            pdf.close()
    found = running_lines(pages)
    with _cache_lock:
        _running_cache[key] = found
    return found
