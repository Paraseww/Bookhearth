"""Detector 2: a second OCR reader (Tesseract) reads the scanned pages again; disagreements are suspects.

Echo's text comes from RapidOCR (through Docling). Tesseract is a different engine with different
slips, so where it reads a word confidently and differently, one of the two is wrong, and a real
word read wrongly ("be" for "he") can show up even though every word is in the dictionary.

- **word spots**: a short run of chapter words that Tesseract reads differently, with every
  Tesseract word at confidence >= ``CONF_MIN``, and Tesseract's reading at least as plausible as
  the chapter's (word frequency, see ``RARER_LIMIT``). A word or two that Tesseract reads and the
  chapter lacks gives a missing-text point (page numbers are left out: Echo drops them on purpose).
- **layout spots**: a block break in the chapter text between two words that Tesseract reads as
  one paragraph (same page, block and paragraph number): a paragraph split in two. Breaks next to
  a heading are left alone (a heading printed tight above its paragraph is read as one).

Tesseract runs as a program (``tesseract``, TSV output: words with confidence and their block,
paragraph and line numbers), so there is no new Python dependency. Without the program the
detector finds nothing.
"""
import csv
import io
import logging
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple

from wordfreq import zipf_frequency

from app.services.finding.align import ReadWord, TextWord, opcodes, read_words, text_words
from app.services.finding.page_pictures import page_pictures, scanned_pages
from app.services.finding.spots import LAYOUT, WORD, Spot, combine, spot

logger = logging.getLogger(__name__)

NAME = "second_reader"

# Tesseract word confidence (0-100) needed before a disagreement counts. On the eval scans the
# words Tesseract gets right sit at 90-97, while its own misreadings spread from 0 to the low 90s;
# 90 keeps the confident readings only. A conservative bar: every spot costs Claude usage later.
CONF_MIN = 90.0
# Tesseract's reading may be at most this much rarer than the chapter's (zipf = log10 frequency;
# 0.3 = a factor of 2). When the chapter has the far more common word ("feel" vs Tesseract's
# "feet", "over" vs "aver"), the slip is more likely Tesseract's own; when the chapter has the odd
# word ("probiems", "het"), it is more likely the chapter's. Words a factor of 2 apart in frequency
# ("he" / "be") are both plausible, so they stay suspects.
RARER_LIMIT = 0.3
# Longer runs of disagreement are a misread region or a misalignment, not a word slip.
MAX_RUN = 3
# Tesseract-only runs up to this many words become missing-text points (longer ones are text that
# Echo placed elsewhere, such as a footnote moved to the Notes block).
MAX_MISSING = 2
# Calls that take longer than this are given up (a page normally takes 1-3 s).
TIMEOUT_SECONDS = 120

_LIST_MARKER = re.compile(r"\d{1,3}[.,)]|[•·▪●◦‣∙*-]")
_NUMBER = re.compile(r"\d+")
_EDGE = re.compile(r"^[^\w]+|[^\w]+$")


def tesseract_path() -> Optional[str]:
    return shutil.which("tesseract")


def run_tesseract(image, dpi: int) -> str:
    """Tesseract's TSV output for a PIL image (English, automatic page layout)."""
    buffer = io.BytesIO()
    image.convert("L").save(buffer, format="PPM")  # uncompressed: no time spent packing it
    result = subprocess.run(
        [tesseract_path() or "tesseract", "stdin", "stdout", "-l", "eng", "--dpi", str(dpi), "tsv"],
        input=buffer.getvalue(), capture_output=True, timeout=TIMEOUT_SECONDS, check=True,
    )
    return result.stdout.decode("utf-8", errors="replace")


def tsv_lines(tsv: str, page: int) -> List[Tuple[List[Tuple[str, Dict[str, Any]]], Dict[str, Any]]]:
    """Tesseract's words grouped by line: ``[([(word, {"conf"}), ...], {"page", "block", "par", "line"}), ...]``.

    A list marker or bullet at the start of a line is dropped (the chapter text drops it too).
    """
    lines: Dict[Tuple[int, int, int], Tuple[List[Tuple[str, Dict[str, Any]]], Dict[str, Any]]] = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        block, par, line = int(row["block_num"]), int(row["par_num"]), int(row["line_num"])
        key = (block, par, line)
        if key not in lines:
            lines[key] = ([], {"page": page, "block": block, "par": par, "line": line})
        words = lines[key][0]
        word = row["text"].strip()
        if not words and _LIST_MARKER.fullmatch(word):
            continue
        words.append((word, {"conf": float(row["conf"])}))
    return [entry for entry in lines.values() if entry[0]]


def _plausible(read: List[ReadWord], chapter: List[str]) -> bool:
    """Tesseract's words are not much rarer than the chapter's."""
    def least(words: List[str]) -> float:
        return min(zipf_frequency(_EDGE.sub("", w), "en") for w in words) if words else 0.0

    return least([w.text for w in read]) >= least(chapter) - RARER_LIMIT


def _word_spots(text: str, read: List[ReadWord], chapter: List[TextWord], ops) -> List[Spot]:
    spots = []
    for op, a1, a2, b1, b2 in ops:
        if op == "equal" or op == "insert":
            continue  # "insert": chapter words Tesseract did not read; no evidence either way
        theirs = read[a1:a2]
        if len(theirs) > MAX_RUN or b2 - b1 > MAX_RUN:
            continue
        if min(w.info.get("conf", 0.0) for w in theirs) < CONF_MIN:
            continue
        said = " ".join(w.text for w in theirs)
        confs = "/".join(f"{w.info.get('conf', 0):.0f}" for w in theirs)
        if op == "replace":
            start, end = chapter[b1].start, chapter[b2 - 1].end
            if not _plausible(theirs, [text[w.start:w.end] for w in chapter[b1:b2]]):
                continue
            spots.append(spot(start, end, WORD, NAME, f"Tesseract reads '{said}' (conf {confs})"))
        else:  # "delete": words Tesseract read that the chapter lacks
            if len(theirs) > MAX_MISSING or all(_NUMBER.fullmatch(w.norm) for w in theirs):
                continue  # page numbers: Echo drops them on purpose
            at = chapter[b1 - 1].end if b1 > 0 else (chapter[0].start if chapter else 0)
            spots.append(spot(at, at, WORD, NAME, f"Tesseract reads '{said}' here (conf {confs})"))
    return spots


def _layout_spots(read: List[ReadWord], chapter: List[TextWord], ops) -> List[Spot]:
    """Chapter block breaks between two words that Tesseract reads in one paragraph."""
    spots = []
    for op, a1, a2, b1, _ in ops:
        if op != "equal":
            continue
        for k in range(a2 - a1 - 1):
            mine, nxt = chapter[b1 + k], chapter[b1 + k + 1]
            if mine.block == nxt.block or mine.heading or nxt.heading:
                continue  # a heading may sit tight on its paragraph; heading checks are elsewhere
            here, there = read[a1 + k].info, read[a1 + k + 1].info
            same = all(here.get(key) == there.get(key) for key in ("page", "block", "par"))
            if same and "page" in here:
                spots.append(spot(mine.start, nxt.end, LAYOUT, NAME,
                                  "split_paragraph: Tesseract reads one paragraph here"))
    return spots


def find_in_lines(text: str, lines) -> List[Spot]:
    """Spots from Tesseract's lines (see ``tsv_lines``) against ``text``; the testable core."""
    read = read_words(lines)
    chapter = text_words(text)
    if not read or not chapter:
        return []
    ops = opcodes(read, chapter)
    return combine(_word_spots(text, read, chapter, ops) + _layout_spots(read, chapter, ops))


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Spots on the scanned pages of ``context`` (``pdf_path``, ``pages``); ``[]`` without Tesseract."""
    pages = scanned_pages(context)
    if not pages or not tesseract_path():
        return []
    lines = []
    for page, image, dpi in page_pictures(context["pdf_path"], pages):
        try:
            lines.extend(tsv_lines(run_tesseract(image, dpi), page))
        except (subprocess.SubprocessError, OSError) as e:
            logger.warning(f"Tesseract could not read page {page}: {e}")
    return find_in_lines(text, lines)
