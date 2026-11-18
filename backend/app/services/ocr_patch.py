"""Replaces scrambled pieces of a page with the OCR text found at the same place.

Some PDFs store a few pieces of a page through a font with a broken letter map
(see ``text_layer``): those pieces come out as rare letters and control codes,
while the rest of the page reads fine. Reading the whole page with OCR loses
more than it gains: OCR reads straight across side-by-side columns, misreads
words, and has no fonts for the heading check. So the page is read normally,
and only each scrambled piece takes the text of the OCR pieces that cover the
same area of the same page.
"""
import logging
from typing import Iterable, List, Tuple

from docling_core.types.doc import DoclingDocument

from app.services.text_layer import _SCRAMBLED

logger = logging.getLogger("echo.ocr_patch")

# An OCR piece belongs to a scrambled piece when they share at least this
# share of the smaller one's area.
MIN_OVERLAP = 0.5

_Box = Tuple[float, float, float, float]  # left, top, right, bottom (bottom-left origin: top > bottom)


def _box(doc: DoclingDocument, prov) -> _Box:
    page = doc.pages.get(prov.page_no)
    box = prov.bbox.to_bottom_left_origin(page.size.height) if page is not None else prov.bbox
    return box.l, box.t, box.r, box.b


def _overlap(a: _Box, b: _Box) -> float:
    """Shared area as a share of the smaller box's area."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[1], b[1]) - max(a[3], b[3])
    if width <= 0 or height <= 0:
        return 0.0
    smaller = min((a[2] - a[0]) * (a[1] - a[3]), (b[2] - b[0]) * (b[1] - b[3]))
    return width * height / smaller if smaller > 0 else 0.0


def is_scrambled_piece(text: str) -> bool:
    """One scrambled character spoils the piece: its other letters may be shifted too."""
    return bool(_SCRAMBLED.search(text))


def patch_scrambled(doc: DoclingDocument, ocr_docs: Iterable[DoclingDocument]) -> int:
    """Gives each scrambled text piece of ``doc`` the OCR text at the same place.

    ``ocr_docs`` are OCR reads of (some of) the same pages, with the PDF's page
    numbers. A piece with no OCR text at its place is left as it is (the
    reader marks it). Returns how many pieces were replaced.
    """
    ocr: List[Tuple[int, _Box, str]] = []
    for odoc in ocr_docs:
        for item in odoc.texts:
            text = (item.text or "").strip()
            if text:
                ocr.extend((p.page_no, _box(odoc, p), text) for p in item.prov)

    replaced = 0
    for item in doc.texts:
        if not item.prov or not is_scrambled_piece(item.text or ""):
            continue
        pieces: List[Tuple[float, float, str]] = []
        for prov in item.prov:
            box = _box(doc, prov)
            for page, obox, text in ocr:
                if page == prov.page_no and _overlap(box, obox) >= MIN_OVERLAP:
                    # Pages in order, then top to bottom (larger top first), then left to right.
                    pieces.append((page * 10000 - obox[1], obox[0], text))
        if not pieces:
            continue
        new = " ".join(text for _, _, text in sorted(pieces))
        item.text = new
        item.orig = new
        replaced += 1
    if replaced:
        logger.info(f"Replaced {replaced} scrambled pieces with OCR text.")
    return replaced
