"""Finds scanned pages: pictures of text with no text stored in the PDF.

Computer-made PDFs store every letter, so Docling reads them directly and fast.
A scanned page stores only a picture; it needs OCR (text recognition), which is
much slower. Checking each page lets Echo use OCR only where it is needed.
"""
import logging
from typing import List, Optional

import pypdfium2
import pypdfium2.raw as pdfium_c

logger = logging.getLogger("echo.text_layer")

# Fewer non-space characters than this counts as "no text" (stray page numbers, marks).
MIN_TEXT_CHARS = 20


def pages_needing_ocr(pdf_path: str, first_page: int = 1, last_page: Optional[int] = None) -> List[int]:
    """1-based page numbers in the range that have (almost) no text but do contain a picture.

    Blank pages (no text, no picture) are skipped: there is nothing to recognise.
    An unreadable PDF returns ``[]``; extraction then reports its own error.
    """
    try:
        doc = pypdfium2.PdfDocument(pdf_path)
    except (pypdfium2.PdfiumError, OSError) as e:
        logger.warning(f"Could not check {pdf_path} for scanned pages: {e}")
        return []
    try:
        last = min(last_page or len(doc), len(doc))
        found = []
        for number in range(max(1, first_page), last + 1):
            page = doc[number - 1]
            try:
                textpage = page.get_textpage()
                try:
                    chars = len("".join(textpage.get_text_range().split()))
                finally:
                    textpage.close()
                if chars < MIN_TEXT_CHARS and _has_picture(page):
                    found.append(number)
            finally:
                page.close()
        return found
    finally:
        doc.close()


def _has_picture(page) -> bool:
    for _ in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
        return True
    return False
