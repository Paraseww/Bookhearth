"""Per-page picture batches: the pieces of every spot that needs a picture, grouped by page.

On one page the spots' cut-outs that overlap or sit within about two lines of each other are merged.
When the merged cut-outs cover more than half the page, or the page has ``WHOLE_PAGE_SPOTS`` or more
spots, the whole page is sent once instead. A spot that runs over a page break joins both pages.
One batch = one Claude call: ``{"page", "ids", "images"}``.
"""
from typing import Any, Dict, List, Tuple

from app.services.fixing import pieces as pieces_mod

MERGE_GAP_PT = 28.0  # about two lines of 14 pt
WHOLE_PAGE_AREA = 0.5
WHOLE_PAGE_SPOTS = 4

Box = Tuple[float, float, float, float]


def merge_boxes(boxes: List[Box], gap: float = MERGE_GAP_PT) -> List[Box]:
    """Boxes that overlap or whose vertical gap is at most ``gap`` joined into one, top to bottom."""
    merged: List[Box] = []
    for box in sorted(boxes, key=lambda b: (b[1], b[0])):
        if merged and box[1] <= merged[-1][3] + gap:
            last = merged[-1]
            merged[-1] = (min(last[0], box[0]), last[1], max(last[2], box[2]), max(last[3], box[3]))
        else:
            merged.append(box)
    return merged


def _page_area(pdf_path: str, page: int) -> float:
    import pypdfium2 as pdfium

    from app.services.pdfium_lock import PDFIUM_LOCK

    with PDFIUM_LOCK:
        doc = pdfium.PdfDocument(pdf_path)
        try:
            width, height = doc[page - 1].get_size()
            return float(width * height)
        finally:
            doc.close()


def plan_pages(spot_pieces: Dict[str, Dict[str, Any]], pdf_path: str) -> List[Dict[str, Any]]:
    """``spot_pieces`` maps a spot id to its ``piece_for`` result. Returns one batch per page, in page order."""
    by_page: Dict[int, Dict[str, List[Box]]] = {}
    for sid, piece in spot_pieces.items():
        for p in piece["pieces"]:
            by_page.setdefault(p["page"], {}).setdefault(sid, []).append(tuple(p["bbox"]))  # type: ignore[arg-type]
    batches = []
    for page in sorted(by_page):
        spots = by_page[page]
        merged = merge_boxes([b for boxes in spots.values() for b in boxes])
        covered = sum((b[2] - b[0]) * (b[3] - b[1]) for b in merged)
        whole = len(spots) >= WHOLE_PAGE_SPOTS or covered > WHOLE_PAGE_AREA * _page_area(pdf_path, page)
        if whole:
            images = [pieces_mod._piece(pdf_path, page, None, pieces_mod.PAGE_PX)["image"]]
        else:
            images = [pieces_mod._piece(pdf_path, page, [b])["image"] for b in merged]
        batches.append({"page": page, "ids": list(spots), "images": images})
    return batches
