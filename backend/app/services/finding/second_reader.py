"""Detector 2: a second OCR reader (Tesseract) reads the scanned pages again; disagreements are suspects.

Echo's text comes from RapidOCR (through Docling). Tesseract is a different engine with different
slips, so where it reads a word confidently and differently, one of the two is wrong, and a real
word read wrongly ("be" for "he") can show up even though every word is in the dictionary.

- **word spots**: a short run of chapter words that Tesseract reads differently, with every
  Tesseract word at confidence >= ``CONF_MIN`` (``CONF_PLAUSIBLE`` when Tesseract's reading is far
  more common than the chapter's), and Tesseract's reading at least as plausible as the chapter's
  (word frequency, see ``RARER_LIMIT``). Words glued in the chapter that Tesseract reads apart
  (same letters) need only ``CONF_GLUED``. A long garbled run of short non-words in the chapter
  that Tesseract reads as ordinary words is marked whole. A word or two that Tesseract reads and
  the chapter lacks gives a missing-text point, except page numbers (arabic or roman) and words on
  a page's first or last line (running headers and footers): Echo drops those on purpose.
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
import os
import re
import shutil
import subprocess
import threading
from collections import OrderedDict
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
# A reading far more common than the chapter's (>= PLAUSIBLE_GAIN zipf = 10x more frequent) is
# evidence on its own, so less confidence is needed, but only for like-for-like readings (as many
# words, all letters; a number's frequency says nothing about whether it is the right reading): on 150 dpi scans Tesseract's correct readings
# often sit at 80-89 (punctuation attached to a word lowers its confidence).
CONF_PLAUSIBLE = 80.0
PLAUSIBLE_GAIN = 1.0
# Chapter words glued together that Tesseract reads as separate words with exactly the same letters:
# the letters agree, only a space differs, so a low bar is enough. Only in this direction: when the
# chapter has the space and Tesseract glues the words, the slip is usually Tesseract's.
CONF_GLUED = 50.0
# A garbled run: at least GARBLED_MIN chapter words averaging <= GARBLED_LETTERS letters ("ae se e"),
# which Tesseract reads with median confidence >= CONF_MIN as words PLAUSIBLE_GAIN more common.
GARBLED_MIN = 3
GARBLED_LETTERS = 3.0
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
# A roman numeral of two letters or more (one letter would swallow the pronoun "I").
_ROMAN = re.compile(r"(?=[mdclxvi]{2,}$)m*(?:c[md]|d?c{0,3})(?:x[cl]|l?x{0,3})(?:i[xv]|v?i{0,3})")
_EDGE = re.compile(r"^[^\w]+|[^\w]+$")

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows: no black window of its own


def tesseract_path() -> Optional[str]:
    return shutil.which("tesseract")


def run_tesseract(image, dpi: int) -> str:
    """Tesseract's TSV output for a PIL image (English, automatic page layout)."""
    buffer = io.BytesIO()
    image.convert("L").save(buffer, format="PPM")  # uncompressed: no time spent packing it
    result = subprocess.run(
        [tesseract_path() or "tesseract", "stdin", "stdout", "-l", "eng", "--dpi", str(dpi), "tsv"],
        input=buffer.getvalue(), capture_output=True, timeout=TIMEOUT_SECONDS, check=True,
        creationflags=_NO_WINDOW,
    )
    return result.stdout.decode("utf-8", errors="replace")


# Tesseract's output per page picture, so detectors reading the same pages (second_reader,
# ink_coverage) run it once: ``(pdf path, file size, modified time, page) -> TSV``, newest last.
_TSV_CACHE: "OrderedDict[Tuple[str, int, int, int], str]" = OrderedDict()
_TSV_CACHE_PAGES = 256
_tsv_lock = threading.Lock()


def page_tsv(pdf_path: str, page: int, image, dpi: int) -> str:
    """``run_tesseract`` on a page picture, remembered per PDF file and page."""
    try:
        stat = os.stat(pdf_path)
        key: Optional[Tuple[str, int, int, int]] = (os.path.abspath(pdf_path), stat.st_size, stat.st_mtime_ns, page)
    except OSError:
        key = None
    if key is not None:
        with _tsv_lock:
            if key in _TSV_CACHE:
                _TSV_CACHE.move_to_end(key)
                return _TSV_CACHE[key]
    tsv = run_tesseract(image, dpi)
    if key is not None:
        with _tsv_lock:
            _TSV_CACHE[key] = tsv
            while len(_TSV_CACHE) > _TSV_CACHE_PAGES:
                _TSV_CACHE.popitem(last=False)
    return tsv


def tsv_lines(tsv: str, page: int) -> List[Tuple[List[Tuple[str, Dict[str, Any]]], Dict[str, Any]]]:
    """Tesseract's words grouped by line: ``[([(word, {"conf", "box"}), ...], {"page", "block", "par", "line", "edge"}), ...]``.

    ``box`` is the word's ``(left, top, width, height)`` in the picture's pixels.

    A list marker or bullet at the start of a line is dropped (the chapter text drops it too).
    ``edge`` is true for the page's top and bottom text lines (where running headers and footers sit).
    """
    lines: Dict[Tuple[int, int, int], Tuple[List[Tuple[str, Dict[str, Any]]], Dict[str, Any]]] = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        block, par, line = int(row["block_num"]), int(row["par_num"]), int(row["line_num"])
        key = (block, par, line)
        if key not in lines:
            lines[key] = ([], {"page": page, "block": block, "par": par, "line": line, "edge": False,
                               "top": int(row.get("top") or 0)})
        words = lines[key][0]
        word = row["text"].strip()
        if not words and _LIST_MARKER.fullmatch(word):
            continue
        box = tuple(int(row.get(k) or 0) for k in ("left", "top", "width", "height"))
        words.append((word, {"conf": float(row["conf"]), "box": box}))
    found = [entry for entry in lines.values() if entry[0]]
    if found:
        tops = [info["top"] for _, info in found]
        for words, info in found:
            info["edge"] = info["top"] in (min(tops), max(tops))
            info["line_words"] = len(words)
    return found


def _zipf(word: str) -> float:
    return zipf_frequency(_EDGE.sub("", word), "en")


def _least(words: List[str]) -> float:
    return min(_zipf(w) for w in words) if words else 0.0


def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _is_numeric(word: str) -> bool:
    return any(c.isdigit() for c in word) and not any(c.isalpha() for c in word)


def _is_alpha(word: str) -> bool:
    core = _EDGE.sub("", word)
    return bool(core) and all(c.isalpha() or c in "'’-" for c in core)


def _is_page_number(word: ReadWord) -> bool:
    """An arabic number, or a roman numeral written in capitals or alone on its line ("xii")."""
    if _NUMBER.fullmatch(word.norm):
        return True
    roman = _ROMAN.fullmatch(word.norm)
    return bool(roman) and (_EDGE.sub("", word.text).isupper() or word.info.get("line_words") == 1)


def _replace_reason(theirs: List[ReadWord], mine: List[TextWord], words: List[str]) -> Optional[str]:
    """Why Tesseract's reading of a replaced run is evidence, or ``None``."""
    confs = [w.info.get("conf", 0.0) for w in theirs]
    said = " ".join(w.text for w in theirs)
    shown = "/".join(f"{c:.0f}" for c in confs)
    if len(theirs) <= MAX_RUN and len(mine) <= MAX_RUN:
        if len(theirs) > len(mine) and "".join(w.norm for w in theirs) == "".join(w.norm for w in mine):
            return f"glued: Tesseract reads '{said}' (conf {shown})" if min(confs) >= CONF_GLUED else None
        # Word frequency says nothing about numbers, so they stay out of the comparison.
        their_words = [w.text for w in theirs if not _is_numeric(w.text)]
        my_words = [w for w in words if not _is_numeric(w)]
        if not their_words and my_words:
            return None  # a number read where the chapter has words: no evidence of a better reading
        if their_words and my_words:
            gain = _least(their_words) - _least(my_words)
        else:
            gain = 0.0  # numbers against numbers, or words where the chapter has a number
        # The lower bar only for like-for-like readings: as many words, all made of letters.
        like_for_like = len(theirs) == len(mine) and all(_is_alpha(w.text) for w in theirs)
        needed = CONF_PLAUSIBLE if like_for_like and gain >= PLAUSIBLE_GAIN else CONF_MIN
        if min(confs) >= needed and gain >= -RARER_LIMIT:
            return f"Tesseract reads '{said}' (conf {shown})"
        return None
    # A long run: only a garbled stretch of the chapter that Tesseract reads as ordinary words.
    if len(mine) < GARBLED_MIN or _mean([len(w.norm) for w in mine]) > GARBLED_LETTERS:
        return None
    confs.sort()
    median = confs[len(confs) // 2]
    gain = _mean([_zipf(w.text) for w in theirs]) - _mean([_zipf(w) for w in words])
    if median >= CONF_MIN and gain >= PLAUSIBLE_GAIN:
        return f"garbled: Tesseract reads '{said}' (median conf {median:.0f})"
    return None


def _word_spots(text: str, read: List[ReadWord], chapter: List[TextWord], ops) -> List[Spot]:
    spots = []
    for op, a1, a2, b1, b2 in ops:
        if op == "equal" or op == "insert":
            continue  # "insert": chapter words Tesseract did not read; no evidence either way
        theirs = read[a1:a2]
        if op == "replace":
            mine = chapter[b1:b2]
            reason = _replace_reason(theirs, mine, [text[w.start:w.end] for w in mine])
            if reason:
                spots.append(spot(mine[0].start, mine[-1].end, WORD, NAME, reason))
            continue
        # "delete": words Tesseract read that the chapter lacks
        if len(theirs) > MAX_MISSING or min(w.info.get("conf", 0.0) for w in theirs) < CONF_MIN:
            continue
        if all(_is_page_number(w) for w in theirs) or any(w.info.get("edge") for w in theirs):
            continue  # page numbers, running headers and footers: Echo drops them on purpose
        said = " ".join(w.text for w in theirs)
        confs = "/".join(f"{w.info.get('conf', 0):.0f}" for w in theirs)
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


def read_lines(context: Dict[str, Any]):
    """Tesseract's lines (see ``tsv_lines``) for the scanned pages of ``context`` (``pdf_path``,
    ``pages``); ``[]`` without Tesseract. Each page's TSV is remembered, so calling this twice is cheap."""
    pages = scanned_pages(context)
    if not pages or not tesseract_path():
        return []
    lines = []
    for page, image, dpi in page_pictures(context["pdf_path"], pages):
        try:
            lines.extend(tsv_lines(page_tsv(context["pdf_path"], page, image, dpi), page))
        except (subprocess.SubprocessError, OSError) as e:
            logger.warning(f"Tesseract could not read page {page}: {e}")
    return lines


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Spots on the scanned pages of ``context`` (``pdf_path``, ``pages``); ``[]`` without Tesseract."""
    return find_in_lines(text, read_lines(context))
