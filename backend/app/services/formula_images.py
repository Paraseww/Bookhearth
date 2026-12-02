"""Equations shown as pictures cut from the page.

Docling marks display equations and matrices as ``formula`` items but leaves their text empty (its formula
reader is off), and the PDF's own text for them is often unusable (math fonts with a broken letter map). So
each such formula is cut from the page as a picture and the chapter text gets a marker block:

    <!-- echo:formula <book>_formula_<sha16>.png 11.2 -->

The last part is the equation number printed beside it (may be absent). The reader shows the picture; the
narration says "Equation 11.2." (user's pick, 2026-12-02). Pictures live in the cache folder with the book's
prefix, so deleting the book deletes them.
"""
import hashlib
import io
import logging
import os
import re
import unicodedata
from typing import Any, Callable, Optional, Tuple

logger = logging.getLogger("echo.formulas")

SCALE = 3.0  # render scale (216 dpi): sharp on high-density screens
PAD_PT = 3.0
OVERLAP = 0.5  # a piece this much inside an equation already shown is a copy Docling returned twice
_LABEL = re.compile(r"\((\d+(?:\.\d+)*[^\W\d_]?)\)\s*$")
_MARKER = re.compile(r"^<!-- echo:formula (\S+\.png)(?: (\S+))? -->$")
NAME = re.compile(r"^[0-9a-f]{16}_formula_[0-9a-f]{16}\.png$")


def equation_label(orig: str) -> str:
    """The equation number printed at the end of a formula (``(11.2)`` -> ``11.2``), or ``""``."""
    m = _LABEL.search(orig or "")
    return unicodedata.normalize("NFKC", m.group(1)) if m else ""  # "11.16𝑎" -> "11.16a"


def formula_marker(name: str, label: str) -> str:
    return f"<!-- echo:formula {name} {label} -->" if label else f"<!-- echo:formula {name} -->"


def parse_marker(block: str) -> Optional[Tuple[str, str]]:
    """``(picture name, label)`` of a marker block, else None."""
    m = _MARKER.match(block.strip())
    return (m.group(1), m.group(2) or "") if m else None


def picture_name(book_id: str, png: bytes) -> str:
    return f"{book_id}_formula_{hashlib.sha256(png).hexdigest()[:16]}.png"


def formula_writer(book_id: str, pdf_path: str, page_offset: int, out_dir: str) -> Callable[[Any], Optional[str]]:
    """``write(item)`` for ``structured_markdown``: cuts a formula item's box from the PDF page, saves it and
    returns its marker block, or None when it has no usable box. ``page_offset`` maps Docling's page
    numbers to the PDF's (see ``DoclingService._docling_markdown``)."""

    shown: dict = {}  # page -> boxes (Docling coordinates) of equations already written

    def write(item: Any) -> Optional[str]:
        provs = getattr(item, "prov", None) or []
        if not provs:
            return None
        prov = provs[0]
        if _covered(prov.bbox, shown.get(prov.page_no, [])) >= OVERLAP:
            return None
        try:
            png = _cut(pdf_path, prov.page_no + page_offset, prov.bbox)
        except Exception as e:  # a broken page: leave the equation out, as before
            logger.warning(f"Could not cut an equation from page {prov.page_no + page_offset}: {e}")
            return None
        if png is None:
            return None
        shown.setdefault(prov.page_no, []).append(prov.bbox)
        name = picture_name(book_id, png)
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            tmp = f"{path}.tmp"
            with open(tmp, "wb") as f:
                f.write(png)
            os.replace(tmp, path)
        return formula_marker(name, equation_label(getattr(item, "orig", "") or ""))

    return write


def _covered(box: Any, others: list, steps: int = 20) -> float:
    """Share of ``box`` covered by the union of ``others`` (Docling boxes of one page), on a sample grid."""
    if not others:
        return 0.0
    a = box.to_top_left_origin(page_height=1e6)
    rects = [o.to_top_left_origin(page_height=1e6) for o in others]
    if a.r <= a.l or a.b <= a.t:
        return 0.0
    hits = 0
    for i in range(steps):
        x = a.l + (i + 0.5) * (a.r - a.l) / steps
        for j in range(steps):
            y = a.t + (j + 0.5) * (a.b - a.t) / steps
            hits += any(r.l <= x <= r.r and r.t <= y <= r.b for r in rects)
    return hits / (steps * steps)


def _cut(pdf_path: str, page_number: int, bbox: Any) -> Optional[bytes]:
    """The box (Docling coordinates) of a PDF page (1-based) as a PNG with a transparent background."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            if not 1 <= page_number <= len(pdf):
                return None
            page = pdf[page_number - 1]
            try:
                width, height = page.get_size()
                box = bbox.to_top_left_origin(page_height=height)
                left, top = max(0.0, box.l - PAD_PT), max(0.0, box.t - PAD_PT)
                right, bottom = min(width, box.r + PAD_PT), min(height, box.b + PAD_PT)
                if right - left < 2 or bottom - top < 2:
                    return None
                image = page.render(scale=SCALE, fill_color=(255, 255, 255, 0)).to_pil()
            finally:
                page.close()
        finally:
            pdf.close()
    crop = image.convert("RGBA").crop(tuple(round(v * SCALE) for v in (left, top, right, bottom)))
    if crop.getchannel("A").getbbox() is None:
        return None  # nothing drawn there
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
