"""Detector 3: lines of ink on a scanned page that nothing read are text the extraction dropped.

A whole line or heading that neither OCR reader produced leaves no trace in any text, so no
text-based check can see it; only the page picture still shows it. This detector:

1. finds the lines of ink on each scanned page picture (``ink_lines``): the picture is shrunk to
   about ``WORK_DPI`` (averaging away scanner noise), binarised (Otsu), cleared of lone specks and
   straightened (the angle whose row profile is sharpest); runs of rows with ink are the lines;
2. sorts out ink that is not text: thin rules, dense blocks (pictures, thick bars), marks too small
   to be a line (page numbers, stray punctuation, specks);
3. covers each text line with Tesseract's word boxes (the same TSV second_reader reads, run once
   per page, ``second_reader.page_tsv``): a line is covered when Tesseract read a word there that
   lines up (``align.opcodes``) with a word of the chapter text;
4. for each run of uncovered lines between two covered lines, checks the chapter text between
   those two lines' words: if the chapter has no words there (or only as many as Tesseract misread
   at the ends of the two neighbours), the line's text is missing from the chapter -> a missing-text
   point (``end == start``) after the covered line above. If the chapter has words there, the line
   is in the text and only Tesseract failed on it: no spot.

Guards (all for precision; every spot costs Claude usage later): running headers and footers
(a line in the top or bottom ``MARGIN_BAND`` of the page that Tesseract reads as a page number,
or the page's outermost line repeated on another page, by Tesseract's reading or by size and
place when it stands apart from the body), a line whose Tesseract reading turns up elsewhere in the chapter (moved, not lost), a picture
marker (``<!-- image -->``) in the chapter
text between the neighbours, lines before the chapter's first covered line (more than
``MAX_LEAD_LINES`` of them is the previous chapter's end on a shared page) and lines after its
last covered line (the next chapter's start).
"""
import difflib
import logging
import re
import subprocess
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from app.services.finding import second_reader
from app.services.finding.align import ReadWord, opcodes, read_words, text_words
from app.services.finding.page_pictures import page_pictures, scanned_pages
from app.services.finding.spots import WORD, Spot, spot

logger = logging.getLogger(__name__)

NAME = "ink_coverage"

# The picture is shrunk to about this resolution: 12 pt text is still ~12 pixels tall, scanner
# noise is averaged away and the work is ~4x less than at 150 dpi.
WORK_DPI = 75
# Straightening: angles tried (degrees), coarse then fine around the best.
SKEW_LIMIT = 3.0
SKEW_STEP = 0.25
SKEW_FINE = 0.05
# A row needs this many ink pixels to belong to a line (single specks survive the speck filter rarely).
MIN_ROW_INK = 2
# Rows of a line may be split by this many empty rows (the dot of an "i", an accent).
ROW_GAP = 1
# Text lines are at least this tall (inches; 6 pt letters without descenders are ~0.06 in).
MIN_HEIGHT = 0.05
# Shorter than this and wider than RULE_WIDTH: a rule (horizontal line, border).
RULE_WIDTH = 1.0
# Narrower than max(MIN_WIDTH, MARK_RATIO x height): a page number, stray punctuation, a speck.
MIN_WIDTH = 0.25
MARK_RATIO = 2.0
# Share of the line's box covered with ink: text sits at 0.15-0.45, filled shapes above DENSE.
DENSE = 0.6
# Taller than this many times the page's usual text line: a picture (or a block of it).
PICTURE_RATIO = 3.0
# Taller than this many times the page's usual text line: probably a heading ("heading?").
HEADING_RATIO = 1.3
# Top and bottom share of the page where running headers, footers and page numbers sit.
MARGIN_BAND = 0.1
# A line "stands apart" when its gap to the next line is this many times the page's usual gap.
APART_RATIO = 1.5
# A repeated header/footer: another page's outermost line at the same height (within this many
# line heights) and of the same size (within this share).
REPEAT_PLACE = 0.5
REPEAT_SIZE = 0.25
# Uncovered lines above the chapter's first covered line: a dropped chapter label or title is one
# or two lines; more is the previous chapter's end sharing the first page.
MAX_LEAD_LINES = 2

# An uncovered line whose Tesseract reading turns up elsewhere in the chapter was moved (e.g. a
# list item into a Notes block), not lost: a run of at least MOVED_MIN words and MOVED_SHARE of them.
MOVED_MIN = 3
MOVED_SHARE = 0.6

_MARKER = re.compile(r"<!--")


@dataclass
class InkLine:
    """A line of ink on a page, in inches on the straightened page (top-left origin)."""

    top: float
    bottom: float
    left: float
    right: float
    density: float
    kind: str = "text"  # "text", "rule", "picture" or "mark"
    page: int = 0
    words: List[int] = field(default_factory=list)  # indexes of the read words on this line

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def width(self) -> float:
        return self.right - self.left


def _otsu(gray: np.ndarray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    p = hist / max(1.0, hist.sum())
    w = np.cumsum(p)
    m = np.cumsum(p * np.arange(256))
    between = (m[-1] * w - m) ** 2 / (w * (1.0 - w) + 1e-12)
    return int(np.argmax(between))


def _drop_specks(ink: np.ndarray) -> np.ndarray:
    """Ink pixels with no ink neighbour (of 8) are scanner noise."""
    padded = np.pad(ink, 1).astype(np.uint8)
    h, w = ink.shape
    neighbours = sum(padded[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
                     for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)
    return ink & (neighbours > 0)


def _rotate(ink: np.ndarray, angle: float) -> np.ndarray:
    if not angle:
        return ink
    picture = Image.fromarray(ink.astype(np.uint8) * 255)
    return np.asarray(picture.rotate(angle, resample=Image.NEAREST, fillcolor=0)) > 0


def _sharpness(ink: np.ndarray, angle: float) -> float:
    rows = _rotate(ink, angle).sum(axis=1).astype(np.float64)
    return float((np.diff(rows) ** 2).sum())


def _skew(ink: np.ndarray) -> float:
    """The rotation (degrees, as ``PIL.Image.rotate`` takes it) that makes the text lines level."""
    small = ink[::2, ::2]
    coarse = np.arange(-SKEW_LIMIT, SKEW_LIMIT + 1e-9, SKEW_STEP)
    best = max(coarse, key=lambda a: _sharpness(small, a))
    fine = np.arange(best - SKEW_STEP, best + SKEW_STEP + 1e-9, SKEW_FINE)
    return float(max(fine, key=lambda a: _sharpness(ink, a)))


def _row_runs(on: np.ndarray) -> List[Tuple[int, int]]:
    runs: List[Tuple[int, int]] = []
    for y in np.flatnonzero(on):
        if runs and y - runs[-1][1] <= ROW_GAP:
            runs[-1] = (runs[-1][0], int(y) + 1)
        else:
            runs.append((int(y), int(y) + 1))
    return runs


def _classify(lines: List[InkLine]) -> None:
    for line in lines:
        if line.height < MIN_HEIGHT:
            line.kind = "rule" if line.width >= RULE_WIDTH else "mark"
        elif line.density > DENSE:
            line.kind = "rule" if line.width > 4 * line.height else "picture"
        elif line.width < max(MIN_WIDTH, MARK_RATIO * line.height):
            line.kind = "mark"
    usual = _usual_height(lines)
    for line in lines:
        if line.kind == "text" and usual and line.height > PICTURE_RATIO * usual:
            line.kind = "picture"


def _usual_height(lines: Sequence[InkLine]) -> float:
    heights = [line.height for line in lines if line.kind == "text"]
    return median(heights) if heights else 0.0


Mapper = Callable[[float, float], Tuple[float, float]]


def _page_lines(image, dpi: int) -> Tuple[List[InkLine], Mapper]:
    """The page's ink lines, and a function taking a point of the picture (pixels) to line coordinates (inches)."""
    factor = max(1, round(dpi / WORK_DPI))
    gray = image.convert("L")
    if factor > 1:
        gray = gray.reduce(factor)
    work_dpi = dpi / factor
    pixels = np.asarray(gray)
    if int(pixels.max()) - int(pixels.min()) < 50:
        return [], lambda x, y: (x / dpi, y / dpi)  # a blank page
    ink = _drop_specks(pixels < _otsu(pixels))
    angle = _skew(ink)
    level = _rotate(ink, angle)
    lines = []
    for y0, y1 in _row_runs(level.sum(axis=1) >= MIN_ROW_INK):
        band = level[y0:y1]
        columns = np.flatnonzero(band.any(axis=0))
        left, right = int(columns[0]), int(columns[-1]) + 1
        density = float(band[:, left:right].sum()) / ((y1 - y0) * (right - left))
        lines.append(InkLine(y0 / work_dpi, y1 / work_dpi, left / work_dpi, right / work_dpi, density))
    _classify(lines)

    cx, cy = gray.width / 2, gray.height / 2
    cos, sin = np.cos(np.radians(angle)), np.sin(np.radians(angle))

    def to_lines(x: float, y: float) -> Tuple[float, float]:
        dx, dy = x / factor - cx, y / factor - cy
        return (cx + dx * cos + dy * sin) / work_dpi, (cy - dx * sin + dy * cos) / work_dpi

    return lines, to_lines


def ink_lines(image, dpi: int) -> List[InkLine]:
    """The lines of ink on a page picture, top to bottom, each with its ``kind``."""
    return _page_lines(image, dpi)[0]


def _line_of(lines: List[InkLine], x: float, y: float) -> Optional[int]:
    """The line a word centred at ``(x, y)`` (line coordinates) sits on."""
    best, best_distance = None, None
    for n, line in enumerate(lines):
        slack = 0.25 * line.height
        if line.top - slack <= y <= line.bottom + slack and line.left - slack <= x <= line.right + slack:
            distance = abs(y - (line.top + line.bottom) / 2)
            if best_distance is None or distance < best_distance:
                best, best_distance = n, distance
    return best


def _key(words: List[ReadWord]) -> str:
    """Tesseract's reading of a line, for spotting a repeated header: letters only (page numbers differ)."""
    return " ".join(re.sub(r"\d+", "", w.norm) for w in words).strip()


def _is_page_number(words: List[ReadWord]) -> bool:
    return bool(words) and all(second_reader._is_page_number(w) for w in words)


def _body(page_lines: List[InkLine]) -> List[InkLine]:
    return [x for x in page_lines if x.kind in ("text", "mark")]


def _header_or_footer(line: InkLine, by_page: Dict[int, List[InkLine]], page_height: float,
                      others: Dict[int, List[Tuple[InkLine, str]]], read: List[ReadWord]) -> bool:
    """A running header, footer or page number (see the module notes)."""
    in_band = line.top < MARGIN_BAND * page_height or line.bottom > (1 - MARGIN_BAND) * page_height
    if not in_band:
        return False
    words = [read[i] for i in line.words]
    if _is_page_number(words):
        return True
    body = _body(by_page[line.page])
    if line not in (body[0], body[-1]):
        return False
    key = _key(words)
    for page, outer in others.items():
        if page == line.page:
            continue
        for other, other_key in outer:
            if key and key == other_key:
                return True
            same_place = abs(other.top - line.top) <= REPEAT_PLACE * line.height
            same_size = abs(other.height - line.height) <= REPEAT_SIZE * line.height
            if same_place and same_size and _stands_apart(line, body) and _stands_apart(other, _body(by_page[page])):
                return True
    return False


def _stands_apart(line: InkLine, body: List[InkLine]) -> bool:
    gaps = [b.top - a.bottom for a, b in zip(body, body[1:], strict=False)]
    if len(gaps) < 2:
        return True
    usual = median(gaps)
    k = body.index(line)
    gap = body[1].top - line.bottom if k == 0 else line.top - body[k - 1].bottom
    return gap > APART_RATIO * max(usual, 1e-6)


def _outer_lines(page_lines: List[InkLine], height: float, read: List[ReadWord]) -> List[Tuple[InkLine, str]]:
    body = _body(page_lines)
    outer = []
    for line in {id(x): x for x in (body[:1] + body[-1:])}.values():
        if line.top < MARGIN_BAND * height or line.bottom > (1 - MARGIN_BAND) * height:
            outer.append((line, _key([read[i] for i in line.words])))
    return outer


def find_on_pages(text: str, pages: List[Tuple[int, Any, int, str]]) -> List[Spot]:
    """Missing-text spots from page pictures and Tesseract's TSV for them: ``[(page, image, dpi, tsv), ...]``."""
    chapter = text_words(text)
    if not chapter:
        return []
    tsv_by_page = [second_reader.tsv_lines(tsv, page) for page, _, _, tsv in pages]
    read = read_words([line for page_lines in tsv_by_page for line in page_lines])
    if not read:
        return []
    matched: Dict[int, int] = {}  # read word -> chapter word
    for op, a1, a2, b1, _ in opcodes(read, chapter):
        if op == "equal":
            matched.update({a1 + k: b1 + k for k in range(a2 - a1)})

    all_lines: List[InkLine] = []
    heights: Dict[int, float] = {}
    by_page: Dict[int, List[InkLine]] = {}
    mappers: Dict[int, Mapper] = {}
    for page, image, dpi, _ in pages:
        lines, mapper = _page_lines(image, dpi)
        for line in lines:
            line.page = page
        by_page[page], mappers[page], heights[page] = lines, mapper, image.height / dpi
        all_lines.extend(lines)
    for n, word in enumerate(read):
        box = word.info.get("box")
        page = word.info.get("page")
        if not box or page not in by_page:
            continue
        x, y = mappers[page](box[0] + box[2] / 2, box[1] + box[3] / 2)
        k = _line_of(by_page[page], x, y)
        if k is not None:
            by_page[page][k].words.append(n)

    outer = {page: _outer_lines(lines, heights[page], read) for page, lines in by_page.items()}
    covered = [line for line in all_lines if any(n in matched for n in line.words)]
    if not covered:
        return []
    first, last = all_lines.index(covered[0]), all_lines.index(covered[-1])

    groups: Dict[Tuple[int, int], List[InkLine]] = {}
    for index, line in enumerate(all_lines):
        if line.kind != "text" or line in covered or index > last:
            continue
        if _header_or_footer(line, by_page, heights[line.page], outer, read):
            continue
        before = next((x for x in reversed(all_lines[:index]) if x in covered), None)
        after = next(x for x in all_lines[index + 1:] if x in covered)
        groups.setdefault((id(before), id(after)), []).append(line)

    spots = []
    for lines in groups.values():
        index = all_lines.index(lines[0])
        before = next((x for x in reversed(all_lines[:index]) if x in covered), None)
        after = next(x for x in all_lines[index + 1:] if x in covered)
        if before is None and (index < first - MAX_LEAD_LINES or len(lines) > MAX_LEAD_LINES):
            continue  # many lines above the chapter's first words: the previous chapter's end
        if _found_elsewhere([read[n].norm for line in lines for n in line.words], chapter):
            continue  # Tesseract's reading of the line turns up elsewhere in the chapter: moved, not lost
        at = _missing_at(text, chapter, read, matched, before, after)
        if at is not None:
            spots.append(spot(at, at, WORD, NAME, _reason(lines, by_page)))
    return spots


def _found_elsewhere(words: List[str], chapter) -> bool:
    """At least ``MOVED_MIN`` of the line's read words, ``MOVED_SHARE`` of them in a row, are in the chapter."""
    if len(words) < MOVED_MIN:
        return False
    matcher = difflib.SequenceMatcher(None, words, [w.norm for w in chapter], autojunk=False)
    size = matcher.find_longest_match(0, len(words), 0, len(chapter)).size
    return size >= max(MOVED_MIN, MOVED_SHARE * len(words))


def _missing_at(text, chapter, read, matched, before: Optional[InkLine], after: InkLine) -> Optional[int]:
    """Where the chapter lacks the lines between ``before`` and ``after``, or ``None`` when it has them."""
    after_hits = sorted(n for n in after.words if n in matched)
    end_after = matched[after_hits[0]]
    head = sum(1 for n in after.words if n < after_hits[0])  # read words before the first match
    if before is None:
        start_before, tail = -1, 0
    else:
        before_hits = sorted(n for n in before.words if n in matched)
        start_before = matched[before_hits[-1]]
        tail = sum(1 for n in before.words if n > before_hits[-1])
    between = end_after - start_before - 1
    if between < 0 or between > head + tail:
        return None  # the chapter has words there: the line is in the text
    last_before = min(start_before + tail, end_after - 1)  # misread words at the end of the line above
    at = chapter[last_before].end if last_before >= 0 else chapter[0].start
    if _MARKER.search(text, at, chapter[end_after].start):
        return None  # a picture or other marker sits there
    return at


def _reason(lines: List[InkLine], by_page: Dict[int, List[InkLine]]) -> str:
    page = lines[0].page
    usual = _usual_height(by_page[page])
    tall = max(line.height for line in lines)
    what = "1 line" if len(lines) == 1 else f"{len(lines)} lines"
    note = "; heading?" if usual and tall > HEADING_RATIO * usual else ""
    return f"page {page}: {what} of ink ({tall * 72:.0f} pt tall) that no reading covers{note}"


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Missing-text spots on the scanned pages of ``context`` (``pdf_path``, ``pages``); ``[]`` without Tesseract."""
    pages = scanned_pages(context)
    if not pages or not second_reader.tesseract_path():
        return []
    read = []
    for page, image, dpi in page_pictures(context["pdf_path"], pages):
        try:
            read.append((page, image, dpi, second_reader.page_tsv(context["pdf_path"], page, image, dpi)))
        except (subprocess.SubprocessError, OSError) as e:
            logger.warning(f"Tesseract could not read page {page}: {e}")
    return find_on_pages(text, read)


__all__ = ["InkLine", "NAME", "find", "find_on_pages", "ink_lines"]
