"""Reads scrambled pieces of a page again from the page picture, at their own place.

Some PDFs store a few pieces of a page through a font with a broken letter map
(see ``text_layer``): those pieces come out as rare letters and control codes,
while the rest of the page reads fine. Reading the whole page with OCR loses
more than it gains: OCR reads straight across side-by-side columns, misreads
lines, and has no fonts for the heading check. So the page is read normally,
and only each scrambled piece is read again: its box is cut out of a sharp
render of the page, split into text lines at blank pixel rows, and each line
is recognised on its own (RapidOCR's recognition step only, which is fast).
"""
import logging
import re
from typing import Callable, List, Optional, Tuple

from docling_core.types.doc import DocItemLabel, DoclingDocument

from app.services.text_layer import _SCRAMBLED

from app.services.pdfium_lock import PDFIUM_LOCK

logger = logging.getLogger("echo.ocr_patch")

# Page render size for reading pieces: small type needs about 3x to read well.
READ_SCALE = 3.0
# Margin around a piece's box, in PDF points: boxes are tight around the letters.
BOX_PAD = 3.0
# A pixel this dark (0-255) is ink.
INK = 160
# Fewer ink rows than this is a speck, not a line of text.
MIN_LINE_ROWS = 3
# Blank rows kept above and below each line.
LINE_PAD = 2

Box = Tuple[float, float, float, float]  # left, top, right, bottom; bottom-left origin (top > bottom)
BoxReader = Callable[[int, Box], str]

_BULLET = re.compile(r"^[•·▪●◦‣∙]\s*")
_HYPHEN_END = re.compile(r"[A-Za-z]-$")


def is_scrambled_piece(text: str) -> bool:
    """One scrambled character spoils the piece: its other letters may be shifted too."""
    return bool(_SCRAMBLED.search(text))


def _box(doc: DoclingDocument, prov) -> Box:
    page = doc.pages.get(prov.page_no)
    box = prov.bbox.to_bottom_left_origin(page.size.height) if page is not None else prov.bbox
    return box.l, box.t, box.r, box.b


def patch_scrambled(doc: DoclingDocument, read_box: BoxReader) -> int:
    """Gives each scrambled text piece of ``doc`` the text read again at its place.

    ``read_box(page_no, box)`` returns the text inside that box of that page.
    A piece the reader returns nothing for (or fails on) is left as it is, and
    the reader marks it. Returns how many pieces were replaced.
    """
    replaced = 0
    for item in doc.texts:
        if not item.prov or not is_scrambled_piece(item.text or ""):
            continue
        parts = []
        try:
            for prov in item.prov:
                text = (read_box(prov.page_no, _box(doc, prov)) or "").strip()
                if text:
                    parts.append(text)
        except Exception as e:
            logger.warning(f"Could not read a scrambled piece again: {e}")
            continue
        if not parts:
            continue
        new = " ".join(parts)
        if item.label == DocItemLabel.LIST_ITEM:
            new = _BULLET.sub("", new)  # the reader draws its own bullet
        item.text = new
        item.orig = new
        replaced += 1
    if replaced:
        logger.info(f"Read {replaced} scrambled pieces again from the page picture.")
    return replaced


def line_strips(image) -> List[slice]:
    """Row ranges of the text lines in a cut-out, split where whole rows are blank."""
    import numpy as np

    gray = image.min(axis=2) if image.ndim == 3 else image
    inked = (gray < INK).any(axis=1)
    strips: List[slice] = []
    start: Optional[int] = None
    for row, ink in enumerate(np.append(inked, False)):
        if ink and start is None:
            start = row
        elif not ink and start is not None:
            if row - start >= MIN_LINE_ROWS:
                strips.append(slice(max(0, start - LINE_PAD), min(len(inked), row + LINE_PAD)))
            start = None
    return strips


def _join_lines(lines: List[str]) -> str:
    text = ""
    for line in lines:
        if not text:
            text = line
        elif _HYPHEN_END.search(text):
            text = text[:-1] + line  # "exam-" + "ple"
        else:
            text = f"{text} {line}"
    return text


class PieceReader:
    """``BoxReader`` for one PDF: cuts boxes out of sharp page renders and reads them."""

    def __init__(self, pdf_path: str, scale: float = READ_SCALE):
        import pypdfium2

        with PDFIUM_LOCK:
            self.pdf = pypdfium2.PdfDocument(pdf_path)
        self.scale = scale
        self._page_no: Optional[int] = None
        self._image = None
        self._height = 0.0

    def close(self) -> None:
        self._image = None
        with PDFIUM_LOCK:
            self.pdf.close()

    def _render(self, page_no: int) -> None:
        import numpy as np

        if self._page_no == page_no:
            return
        with PDFIUM_LOCK:  # pdfium is not thread-safe; Docling may be reading with it in another thread
            page = self.pdf[page_no - 1]
            try:
                self._height = page.get_height()
                image = page.render(scale=self.scale).to_pil().convert("RGB")
            finally:
                page.close()
        self._image = np.array(image)
        self._page_no = page_no

    def __call__(self, page_no: int, box: Box) -> str:
        from app.services.scanned_layout import _engine

        self._render(page_no)
        s = self.scale
        left, top, right, bottom = box
        rows = slice(max(0, int((self._height - top - BOX_PAD) * s)), int((self._height - bottom + BOX_PAD) * s))
        cols = slice(max(0, int((left - BOX_PAD) * s)), int((right + BOX_PAD) * s))
        cut = self._image[rows, cols]
        if cut.size == 0:
            return ""
        engine = _engine("read")
        lines = []
        for strip in line_strips(cut):
            result = engine(cut[strip], use_det=False, use_cls=False, use_rec=True)
            lines.extend(t.strip() for t in (result.txts or []) if t and t.strip())
        return _join_lines(lines)
