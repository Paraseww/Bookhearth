"""Detector 1: words that RapidOCR itself was unsure of on the scanned pages.

Echo's text of a scanned page comes from RapidOCR (through Docling), which scores every reading
and then throws the scores away. This detector reads each scanned page again with the same engine
(``scanned_layout._engine``), keeps a score per word, finds each unsure word in the chapter text by
lining the words up (``align``), and marks it.

Running RapidOCR again (about 4-6 s per page) instead of threading Docling's cell confidences
through the export keeps the detectors independent of the extraction code.

Per word, not per line: a line's score is the average over its characters, so one misread letter
in a line of 60 hardly moves it (on the eval scans every line, with or without a mistake, scored
0.97-1.0). A word's score is the average over its own few letters, so a guess shows.
"""
import logging
from typing import Any, Dict, List

from app.services.finding.align import chapter_index, opcodes, read_words, text_words
from app.services.finding.page_pictures import page_pictures, scanned_pages
from app.services.finding.spots import WORD, Spot, combine, spot

logger = logging.getLogger(__name__)

NAME = "ocr_confidence"

# A word scores below this when its letters were, on average, more likely something else than what
# was read: the engine was guessing. Deliberately low (every spot costs Claude usage later): on the
# eval scans (moderate and hard, 3,925 words each) no word scored below 0.5, about 100 correct
# words scored 0.5-0.95, and every OCR mistake scored 0.99-1.0, so a higher bar would only add
# false alarms.
SCORE_MAX = 0.5


def read_page(image) -> List[tuple]:
    """``[([(word, {"score"}), ...], {"page"...}), ...]``: one entry per line RapidOCR read."""
    import numpy as np

    from app.services.scanned_layout import _engine

    result = _engine("words")(np.asarray(image), use_det=True, use_cls=False, use_rec=True)
    lines = []
    for words in result.word_results or ():
        line = [(w[0], {"score": float(w[1])}) for w in words or () if w and str(w[0]).strip()]
        if line:
            lines.append((line, {}))
    return lines


def find_in_lines(text: str, lines) -> List[Spot]:
    """Spots for the unsure words of ``lines`` (as ``read_page`` gives them) in ``text``."""
    read = read_words(lines)
    chapter = text_words(text)
    if not read or not chapter:
        return []
    where = chapter_index(opcodes(read, chapter))
    spots = []
    for n, word in enumerate(read):
        score = word.info.get("score", 1.0)
        b1, b2 = where[n]
        if score >= SCORE_MAX or b2 <= b1:
            continue  # sure enough, or a word the chapter text does not have
        spots.append(spot(chapter[b1].start, chapter[b2 - 1].end, WORD, NAME,
                          f"RapidOCR was unsure of '{word.text}' (score {score:.2f})"))
    return combine(spots)


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Spots on the scanned pages of ``context`` (``pdf_path``, ``pages``)."""
    pages = scanned_pages(context)
    if not pages:
        return []
    lines = []
    for page, image, _ in page_pictures(context["pdf_path"], pages):
        try:
            lines.extend(read_page(image))
        except Exception as e:  # OCR failing on one page must not stop the others
            logger.warning(f"RapidOCR could not read page {page}: {e}")
    return find_in_lines(text, lines)
