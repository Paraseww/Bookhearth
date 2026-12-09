"""Docling's pypdfium2 reader, with lines split where docling-parse would split them.

Used where Windows blocks docling-parse (see ``docling_service.pdf_reader_backend``). pdfium returns
one text piece for a run of text even when the run jumps far across the line: a page header and its
page number ("2.4. Script mode ... 11"), or the two columns of a chart. Docling's layout model then
sees one wide line of body text, so the header is kept as text and the chart is not seen as a chart.
docling-parse splits such runs at the gap; this reader does the same, so both readers give the same
layout.
"""
from typing import List, Tuple

from docling.backend.pypdfium2_backend import (
    PyPdfiumDocumentBackend,
    PyPdfiumPageBackend,
    _PageChars,
    _rect_to_display_frame,
    _rect_to_pdf_frame,
)
from docling_core.types.doc import BoundingBox, CoordOrigin
from docling_core.types.doc.page import BoundingRectangle, TextCell

from app.services.pdfium_lock import PDFIUM_LOCK

# A gap wider than this many times the line's height splits it. Docling's own pypdfium2 reader joins
# pieces closer than 1.0 x height, so a split piece is never joined back.
GAP_FACTOR = 1.0

Box = Tuple[float, float, float, float]  # (left, bottom, right, top), display frame, bottom-left origin


class EchoPdfiumPageBackend(PyPdfiumPageBackend):
    def _compute_text_cells(self) -> List[TextCell]:
        cells = super()._compute_text_cells()
        with PDFIUM_LOCK:
            page = self._require_page()
            rotation = page.get_rotation()
            origin = page.get_bbox()[:2]
            page_size = self.get_size()
            text_page = self.text_page
            chars = _PageChars.from_text_page(text_page)
            boxes = [_rect_to_display_frame(text_page.get_charbox(i), rotation, page_size, origin)
                     for i in range(text_page.count_chars())]

            def text_in(box: Box) -> str:
                return chars.text_in_rect(_rect_to_pdf_frame(box, rotation, page_size, origin))

            out: List[TextCell] = []
            for cell in cells:
                out.extend(_split(cell, boxes, page_size.height, text_in))
        for index, cell in enumerate(out, 1):
            cell.index = index
        return out


class EchoPdfiumBackend(PyPdfiumDocumentBackend):
    def load_page(self, page_no: int) -> EchoPdfiumPageBackend:
        with PDFIUM_LOCK:
            return EchoPdfiumPageBackend(self._pdoc, self.document_hash, page_no)


def _split(cell: TextCell, boxes: List[Box], page_height: float, text_in) -> List[TextCell]:
    """``cell`` split at every gap wider than ``GAP_FACTOR`` x its thickness (itself when there is none).

    The gap is measured along the line: across the page for normal text, up the page for text that
    runs vertically on a turned page.
    """
    bbox = cell.rect.to_bounding_box().to_bottom_left_origin(page_height)
    left, bottom, right, top = bbox.l, bbox.b, bbox.r, bbox.t
    vertical = (top - bottom) > (right - left)
    thickness = (right - left) if vertical else (top - bottom)
    if thickness <= 0:
        return [cell]
    lo, hi = (1, 3) if vertical else (0, 2)  # box indices of the start and end along the line
    inside = sorted(
        (b for b in boxes
         if b[2] > b[0] and b[3] > b[1]
         and left <= (b[0] + b[2]) / 2 <= right and bottom <= (b[1] + b[3]) / 2 <= top),
        key=lambda b: b[lo],
    )
    groups: List[List[Box]] = []
    for b in inside:
        if groups and b[lo] - max(g[hi] for g in groups[-1]) <= GAP_FACTOR * thickness:
            groups[-1].append(b)
        else:
            groups.append([b])
    if len(groups) < 2:
        return [cell]
    pieces = []
    for group in groups:
        start, end = min(g[lo] for g in group), max(g[hi] for g in group)
        piece: Box = (left, start, right, end) if vertical else (start, bottom, end, top)
        text = text_in(piece)
        if not text.strip():
            continue
        box = BoundingBox(l=piece[0], b=piece[1], r=piece[2], t=piece[3], coord_origin=CoordOrigin.BOTTOMLEFT)
        pieces.append(TextCell(
            index=cell.index, text=text, orig=text, from_ocr=False,
            rect=BoundingRectangle.from_bounding_box(box.to_top_left_origin(page_height)),
        ))
    return pieces or [cell]
