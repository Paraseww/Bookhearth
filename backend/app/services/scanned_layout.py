"""Finds where sections start in a scanned book, reading as little as possible.

A scanned page is a picture: chapter detection has no text to look at. Reading
every page with OCR costs about 2 seconds per page, minutes for a whole book.
Finding *where* the text lines are is much cheaper (about 0.1 s per page), and
section openings stand out by layout alone:

- a big heading at the top ("Chapter 1" printed larger than the body text), or
- a short, centred line at the top ("Introduction", or a centred title under
  a small "Chapter 12" label).

An ordinary page starts with a full-width line of text. So every scanned page
gets the cheap line search, and only the likely section openings (plus
contents pages in the front matter) are read with OCR. The text read is used
only to detect chapters; the reader still extracts each chapter properly.
"""
import logging
import statistics
import threading
from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Tuple

from app.services.chapter_detector import is_contents_title
from app.services.pdfium_lock import PDFIUM_LOCK

logger = logging.getLogger(__name__)

# A heading line is at least this much taller than the book's usual line.
BIG_LINE_RATIO = 1.4
# A centred heading is narrower than this share of the text column ...
SHORT_LINE_SHARE = 0.6
# ... and its centre is within this share of the column width from the column centre.
CENTRED_TOLERANCE = 0.06
# Only the first lines of a page can open a section.
TOP_LINES = 3
# Contents pages are looked for in the first pages only, and need this many lines.
FRONT_PAGES = 15
CONTENTS_MIN_LINES = 5
# A front page with at most this share of the usual lines per page is read too: contents
# entries often run full width ("Title ...... 11"), but the page is sparse (and cheap to read).
SPARSE_PAGE_SHARE = 0.6
# Pages with more lines than this define the text column.
COLUMN_MIN_LINES = 5

# Rendering and OCR settings (measured on a 1241 x 1754 px scan).
LAYOUT_SCALE = 0.75  # page render size for the line search
READ_SCALE = 1.0  # page render size for reading text
DETECT_SIDE = 640  # the line search shrinks the image to at most this many pixels
READ_LINES = 5  # lines read at the top of a likely section opening


@dataclass(frozen=True)
class TextLine:
    top: float
    bottom: float
    left: float
    right: float


def group_lines(boxes: Iterable[Tuple[float, float, float, float]]) -> List[TextLine]:
    """Merges ``(top, bottom, left, right)`` text boxes into lines, top to bottom.

    A box that starts above the middle of the current line belongs to it
    (words of one line are often found as separate boxes).
    """
    lines: List[List[float]] = []
    for top, bottom, left, right in sorted(boxes):
        if lines and top < (lines[-1][0] + lines[-1][1]) / 2:
            line = lines[-1]
            line[1], line[2], line[3] = max(line[1], bottom), min(line[2], left), max(line[3], right)
        else:
            lines.append([top, bottom, left, right])
    return [TextLine(*line) for line in lines]


def section_start_pages(layouts: Dict[int, Sequence[TextLine]], front_limit: int = FRONT_PAGES) -> Dict[int, str]:
    """Pages that look like a section opening: page -> ``"big"``, ``"centred"`` or ``"contents"``."""
    heights = [ln.bottom - ln.top for lines in layouts.values() for ln in lines]
    full_pages = [lines for lines in layouts.values() if len(lines) > COLUMN_MIN_LINES]
    if not heights or not full_pages:
        return {}
    usual_height = statistics.median(heights)
    usual_count = statistics.median(len(lines) for lines in full_pages)
    col_left = statistics.median(min(ln.left for ln in lines) for lines in full_pages)
    col_right = statistics.median(max(ln.right for ln in lines) for lines in full_pages)
    col_width = max(1.0, col_right - col_left)
    col_centre = (col_left + col_right) / 2

    def short(ln: TextLine) -> bool:
        return ln.right - ln.left < SHORT_LINE_SHARE * col_width

    found: Dict[int, str] = {}
    for page, lines in sorted(layouts.items()):
        kind = None
        for ln in lines[:TOP_LINES]:
            if ln.bottom - ln.top >= BIG_LINE_RATIO * usual_height:
                kind = "big"
                break
            if short(ln) and abs((ln.left + ln.right) / 2 - col_centre) <= CENTRED_TOLERANCE * col_width:
                kind = "centred"
                break
        if kind is None and page <= front_limit and len(lines) >= CONTENTS_MIN_LINES:
            mostly_short = sum(1 for ln in lines if short(ln)) >= len(lines) / 2
            if mostly_short or len(lines) <= SPARSE_PAGE_SHARE * usual_count:
                kind = "contents"
        if kind:
            found[page] = kind
    return found


# ---------------------------------------------------------------------------
# OCR (RapidOCR, the engine Docling uses; runs locally, no network)
# ---------------------------------------------------------------------------
_engine_lock = threading.Lock()
_engines: Dict[str, object] = {}


def _engine(kind: str):
    """``"detect"``: finds text boxes only, on a shrunk image. ``"read"``: finds and reads text.
    ``"words"``: like ``"read"``, plus each word's own score (``result.word_results``).

    Two separate engines: one RapidOCR object called with different steps
    switched off keeps those settings for later calls.
    """
    with _engine_lock:
        if kind not in _engines:
            from rapidocr import RapidOCR

            params = {
                "detect": {"Det.limit_side_len": DETECT_SIDE, "Det.limit_type": "max"},
                "words": {"Global.return_word_box": True},
            }.get(kind)
            _engines[kind] = RapidOCR(params=params)
        return _engines[kind]


def _render(pdf, page: int, scale: float):
    import numpy as np

    with PDFIUM_LOCK:  # pdfium is not thread-safe; Docling may be reading with it in another thread
        pdf_page = pdf[page - 1]
        try:
            image = pdf_page.render(scale=scale).to_pil().convert("RGB")
        finally:
            pdf_page.close()
    return np.array(image)


def _detect_lines(image) -> List[TextLine]:
    result = _engine("detect")(image, use_det=True, use_cls=False, use_rec=False)
    boxes = result.boxes if result.boxes is not None else []
    return group_lines(
        (float(b[:, 1].min()), float(b[:, 1].max()), float(b[:, 0].min()), float(b[:, 0].max())) for b in boxes
    )


def _read(image) -> List[str]:
    result = _engine("read")(image, use_det=True, use_cls=False, use_rec=True)
    return [t.strip() for t in (result.txts or []) if t and t.strip()]


def ocr_section_lines(pdf_path: str, pages: Sequence[int]) -> Dict[int, List[str]]:
    """Text lines for chapter detection on scanned ``pages`` (1-based).

    Likely section openings get the text of their first lines, contents pages
    their whole text, every other page ``[]``. Returns ``{}`` when OCR is not
    available or fails, so detection falls back as it did before.
    """
    if not pages:
        return {}
    try:
        import pypdfium2

        with PDFIUM_LOCK:
            pdf = pypdfium2.PdfDocument(pdf_path)
    except Exception as e:
        logger.warning(f"Could not open {pdf_path} to find scanned chapter headings: {e}")
        return {}
    try:
        layouts: Dict[int, List[TextLine]] = {}
        for page in pages:
            layouts[page] = _detect_lines(_render(pdf, page, LAYOUT_SCALE))
        starts = section_start_pages(layouts)
        logger.info(f"Scanned pages: {len(starts)} of {len(pages)} look like section openings; reading those.")

        out: Dict[int, List[str]] = {page: [] for page in pages}
        for page, kind in starts.items():
            image = _render(pdf, page, READ_SCALE)
            if kind != "contents":
                lines = layouts[page][:READ_LINES]
                bottom = int(lines[-1].bottom * READ_SCALE / LAYOUT_SCALE) + 8
                out[page] = _read(image[: min(image.shape[0], bottom)])
                if not any(is_contents_title(ln) for ln in out[page]):
                    continue  # a contents page lists the chapters: it is read to its end
            out[page] = _read(image)
        return out
    except Exception as e:  # OCR must never block an upload
        logger.warning(f"OCR for chapter detection failed on {pdf_path}: {e}")
        return {}
    finally:
        with PDFIUM_LOCK:
            pdf.close()
