"""Page pictures for the detectors that read the scanned pages again.

``context`` carries ``{"pdf_path": str, "pages": [1-based page numbers of the chapter]}``. Only
scanned pages (``text_layer.pages_needing_ocr``) are read: computer-made pages have their true text
stored, so a second reading has nothing to add.

A scanned page that is one embedded picture is taken at the picture's own resolution (no resampling
blur); anything else is rendered at ``RENDER_DPI``. pdfium is not thread-safe: every pdfium call
here happens in the calling thread, under one lock.
"""
import logging
from typing import Any, Dict, Iterator, List, Tuple

from app.services.pdfium_lock import PDFIUM_LOCK

logger = logging.getLogger(__name__)

RENDER_DPI = 300  # pages that are not a single picture: a usual scanning resolution for OCR

_pdfium_lock = PDFIUM_LOCK  # pdfium is not thread-safe: every use of it holds this (re-entrant, shared with Docling)


def scanned_pages(context: Dict[str, Any]) -> List[int]:
    """The chapter's pages (``context["pages"]``, default all) that are scanned pictures."""
    from app.services.text_layer import pages_needing_ocr

    pdf_path = (context or {}).get("pdf_path")
    if not pdf_path:
        return []
    pages = context.get("pages")
    if pages is not None and not pages:
        return []
    first, last = (min(pages), max(pages)) if pages else (1, None)
    found = pages_needing_ocr(pdf_path, first, last)
    return [p for p in found if pages is None or p in set(pages)]


def _single_picture(page):
    """The page's only image object, when the page shows nothing else and shows it upright; else ``None``.

    The raw picture ignores the page's /Rotate and the picture's own placement, so a turned,
    flipped or sheared picture is rendered instead, as the page shows it.
    """
    objects = list(page.get_objects())
    if len(objects) != 1 or page.get_rotation() != 0:
        return None
    import pypdfium2.raw as pdfium_c

    picture = objects[0]
    if picture.type != pdfium_c.FPDF_PAGEOBJ_IMAGE:
        return None
    m = picture.get_matrix()
    return picture if m.b == 0 and m.c == 0 and m.a > 0 and m.d > 0 else None


def page_pictures(pdf_path: str, pages: List[int]) -> Iterator[Tuple[int, Any, int]]:
    """``(page, PIL image in RGB, dots per inch)`` for each page, in order, one page in memory at a time.

    pdfium is called only while holding the lock, so callers can run slow OCR between pages.
    """
    import pypdfium2

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
    try:
        for number in pages:
            with _pdfium_lock:
                page = pdf[number - 1]
                try:
                    picture = _single_picture(page)
                    if picture is not None:
                        image = picture.get_bitmap(render=False).to_pil()
                        dpi = round(image.width * 72 / page.get_width())
                    else:
                        image = page.render(scale=RENDER_DPI / 72).to_pil()
                        dpi = RENDER_DPI
                    image = image.convert("RGB")
                finally:
                    page.close()
            yield number, image, dpi
    finally:
        with _pdfium_lock:
            pdf.close()
