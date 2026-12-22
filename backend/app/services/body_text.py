"""How big a book's ordinary text is printed, so a picture cut from its pages can be shown with its
letters at the reader's text size.

Measured as the height of the small letters without tails or capitals (a, c, e, m, n, o, r, s, u, v,
w, x, z): about half the font size in any typeface. The font size a PDF states is no help: it can be 1,
with the real size set by the text's scaling (Men Are from Mars, the Quantum book)."""
import logging
import os
import statistics
from functools import lru_cache
from typing import List, Optional

logger = logging.getLogger(__name__)

SMALL_LETTERS = frozenset("acemnorsuvwxz")
MAX_PAGES = 8
"""Pages looked at, from the chapter's start: enough letters, and quick on long chapters."""
MIN_LETTERS = 100
"""Fewer small letters than this (a scan, a picture page): no measure."""


def body_x_height(pdf_path: str, first_page: int, last_page: int) -> Optional[float]:
    """The usual height (points) of the small letters on the pages (1-based), or None."""
    try:
        stamp = os.path.getmtime(pdf_path)
    except OSError:
        return None
    return _measure(pdf_path, stamp, first_page, last_page)


@lru_cache(maxsize=256)
def _measure(pdf_path: str, _stamp: float, first_page: int, last_page: int) -> Optional[float]:
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    heights: List[float] = []
    with _pdfium_lock:
        try:
            pdf = pypdfium2.PdfDocument(pdf_path)
        except Exception as e:  # unreadable file: no measure
            logger.warning(f"Could not open {pdf_path} to measure its text: {e}")
            return None
        try:
            for number in range(max(1, first_page), min(len(pdf), last_page, first_page + MAX_PAGES - 1) + 1):
                page = pdf[number - 1]
                try:
                    textpage = page.get_textpage()
                    try:
                        for i in range(textpage.count_chars()):
                            if textpage.get_text_range(i, 1) in SMALL_LETTERS:
                                _, bottom, _, top = textpage.get_charbox(i)
                                if top > bottom:
                                    heights.append(top - bottom)
                    finally:
                        textpage.close()
                finally:
                    page.close()
        finally:
            pdf.close()
    if len(heights) < MIN_LETTERS:
        return None
    return round(statistics.median(heights), 2)
