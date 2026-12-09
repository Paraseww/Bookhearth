"""Finds pages whose stored text can't be used, so they are read with OCR instead.

Computer-made PDFs store every letter, so Docling reads them directly and fast.
A scanned page stores only a picture; it needs OCR (text recognition), which is
much slower. Some pages store text that is scrambled: the page looks right, but
a font with a broken letter map turns spaces, full stops and commas into rare
letters (``ȱ``, ``ǯ``, ``ǰ``) and other letters into control codes. Those pages
are read from the picture too. Checking each page lets Echo use OCR only where
it is needed.
"""
import logging
import re
from typing import List, Optional, Tuple

import pypdfium2
import pypdfium2.raw as pdfium_c

from app.services.pdfium_lock import PDFIUM_LOCK

logger = logging.getLogger("echo.text_layer")

# Fewer non-space characters than this counts as "no text" (stray page numbers, marks).
MIN_TEXT_CHARS = 20

# Characters no language writes in running text: C1 control codes, and the rare
# Latin Extended-B letters a broken font map produces. Letters that real
# languages use are left out (Pinyin ǎ ǐ ǒ ǔ, Croatian ǅ ǈ ǋ before U+01DD;
# Romanian Ș ș Ț ț at U+0218-U+021B; Azerbaijani Ə ə elsewhere).
SCRAMBLED_CHARS = "\x80-\x9f\u01dd-\u0217\u021c-\u024f"
_SCRAMBLED = re.compile(f"[{SCRAMBLED_CHARS}]")
# This many on one page means its stored text is scrambled (one stray mark is not).
SCRAMBLED_MIN = 3


def is_scrambled_text(text: str) -> bool:
    """True when the text holds enough scrambled characters to need OCR."""
    return len(_SCRAMBLED.findall(text)) >= SCRAMBLED_MIN


def ocr_runs(first_page: int, last_page: int, broken: List[int]) -> List[Tuple[int, int, bool]]:
    """Splits a page range into runs ``(start, end, read_with_full_ocr)``, in order."""
    bad = set(broken)
    runs: List[Tuple[int, int, bool]] = []
    for page in range(first_page, last_page + 1):
        full = page in bad
        if runs and runs[-1][2] == full:
            runs[-1] = (runs[-1][0], page, full)
        else:
            runs.append((page, page, full))
    return runs


def pages_with_broken_text(pdf_path: str, first_page: int = 1, last_page: Optional[int] = None) -> List[int]:
    """1-based page numbers in the range whose stored text is scrambled (see module notes)."""
    with PDFIUM_LOCK:  # pdfium is not thread-safe; Docling may be reading with it in another thread
        try:
            doc = pypdfium2.PdfDocument(pdf_path)
        except (pypdfium2.PdfiumError, OSError) as e:
            logger.warning(f"Could not check {pdf_path} for scrambled text: {e}")
            return []
        try:
            last = min(last_page or len(doc), len(doc))
            found = []
            for number in range(max(1, first_page), last + 1):
                page = doc[number - 1]
                try:
                    textpage = page.get_textpage()
                    try:
                        if is_scrambled_text(textpage.get_text_range()):
                            found.append(number)
                    finally:
                        textpage.close()
                finally:
                    page.close()
            return found
        finally:
            doc.close()


def pages_needing_ocr(pdf_path: str, first_page: int = 1, last_page: Optional[int] = None) -> List[int]:
    """1-based page numbers in the range that have (almost) no text but do contain a picture.

    Blank pages (no text, no picture) are skipped: there is nothing to recognise.
    An unreadable PDF returns ``[]``; extraction then reports its own error.
    """
    with PDFIUM_LOCK:  # pdfium is not thread-safe; Docling may be reading with it in another thread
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
