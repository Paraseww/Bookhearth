"""Tables printed without lines that Docling took into a paragraph (user, 2026-12-22).

Docling's layout model finds most tables, also those without ruled lines. It misses one with no blank
line around it, or whose cells wrap: those words come out glued into the paragraph next to them. Even
Docling's largest layout models miss them (checked on test pages), so Echo looks at where the letters
sit instead:

- a paragraph's printed lines are split into runs at wide gaps (the caller reads them from the PDF);
- three or more lines that share an empty vertical band (a column gap) are a table; a line with a
  single run may sit inside it only when it stays within one column (a wrapped cell), and a line
  running across the gap ends it. Running text never keeps a gap at the same place three lines
  running, and a poem's lines have no gaps at all;
- a block whose cells are full sentences (a play's or an interview's speaker and words, a list of
  tips) is read aloud row by row; any other block (names, numbers, short items) is cut from the
  page as a picture, like Echo's other tables.

Only positions and the shape of the cells (word count, closing punctuation) are used, never wording.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

Run = Tuple[float, float, str]  # left, right, text
Box = Tuple[float, float, float, float]  # left, top, right, bottom; points, bottom-left origin

# Lines in a row that share the same column gap before they count as a table.
MIN_LINES = 3
# The shared gap must stay at least this wide (points) in every line.
MIN_BAND = 4.0
# A line further below the one before than this many times the block's line height ends the block.
MAX_LINE_STEP = 2.6
# Lines further apart than this share of the closest line step start a new row (wrapped cells sit closer).
ROW_STEP = 1.3
# A cell is a sentence when it has at least this many words and ends like one.
SENTENCE_WORDS = 4
_SENTENCE_END = re.compile(r"[.?!][\"'”’)\]]*$")


@dataclass
class Line:
    top: float
    bottom: float
    runs: List[Run] = field(default_factory=list)


@dataclass
class Block:
    first: int  # index of the block's first line
    last: int  # index of its last line
    kind: str  # "picture" (cut from the page) or "rows" (one paragraph per row)
    rows: List[str]  # each row's words, cells joined in column order
    box: Box


def _gaps(line: Line) -> List[Tuple[float, float]]:
    runs = sorted(line.runs)
    return [(a[1], b[0]) for a, b in zip(runs, runs[1:], strict=False) if b[0] - a[1] >= MIN_BAND]


def _shared(bands: List[Tuple[float, float]], gaps: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    out = []
    for lo, hi in bands:
        for g_lo, g_hi in gaps:
            a, b = max(lo, g_lo), min(hi, g_hi)
            if b - a >= MIN_BAND:
                out.append((a, b))
    return out


def _within_a_column(line: Line, bands: List[Tuple[float, float]]) -> bool:
    return all(r[1] <= lo or r[0] >= hi for r in line.runs for lo, hi in bands)


def _run_from(lines: Sequence[Line], start: int) -> Tuple[int, List[Tuple[float, float]], int]:
    """(last line index, the shared gaps, number of lines with a gap) of the block starting at ``start``."""
    bands = _gaps(lines[start])
    last, gapped = start, 1
    height = max(1.0, lines[start].top - lines[start].bottom)
    for k in range(start + 1, len(lines)):
        line = lines[k]
        if lines[k - 1].top - line.top > MAX_LINE_STEP * height or not _apart(lines[k - 1], line):
            break
        gaps = _gaps(line)
        if gaps:
            kept = _shared(bands, gaps)
            if not kept:
                break
            bands, gapped = kept, gapped + 1
        elif not line.runs or not _within_a_column(line, bands):
            break
        last = k
    return last, bands, gapped


def _rows(lines: Sequence[Line], bands: List[Tuple[float, float]]) -> List[List[str]]:
    edges = sorted((lo + hi) / 2 for lo, hi in bands)
    steps = [a.top - b.top for a, b in zip(lines, lines[1:], strict=False)]
    closest = min(steps) if steps else 0.0
    even = not steps or max(steps) <= ROW_STEP * closest  # evenly spaced: every line is a row
    rows: List[List[List[str]]] = []
    for k, line in enumerate(lines):
        if k == 0 or even or steps[k - 1] > ROW_STEP * closest:
            rows.append([[] for _ in range(len(edges) + 1)])
        for left, right, text in sorted(line.runs):
            column = sum(1 for e in edges if (left + right) / 2 > e)
            rows[-1][column].append(text)
    return [[" ".join(cell) for cell in row] for row in rows]


def _sentences(rows: List[List[str]]) -> bool:
    """True when some column is mostly full sentences (speech, tips): words to read, not a table."""
    for column in range(len(rows[0])):
        cells = [r[column] for r in rows if r[column].strip()]
        full = [c for c in cells if len(c.split()) >= SENTENCE_WORDS and _SENTENCE_END.search(c.strip())]
        if cells and 2 * len(full) >= len(cells):
            return True
    return False


# A column's cells start (or, for numbers, end) at the same place on every line, within this many points.
ALIGN_PT = 3.0


def _aligned(lines: Sequence[Line], band: Tuple[float, float], least: int = MIN_LINES) -> bool:
    """True when the cells beside a column gap line up: the cell after the gap starts at the same place
    on every line that has one, or the cell before it ends at the same place (numbers set to the right).
    Gaps left by formulas or justified spacing fall wherever the words do."""
    lo, hi = band
    starts = [min(r[0] for r in line.runs if r[0] >= hi) for line in lines if any(r[0] >= hi for r in line.runs)]
    ends = [max(r[1] for r in line.runs if r[1] <= lo) for line in lines if any(r[1] <= lo for r in line.runs)]
    gapped = [line for line in lines if _gaps(line)]
    need = max(least, len(gapped))
    return any(len(xs) >= need and max(xs) - min(xs) <= ALIGN_PT for xs in (starts, ends))


# Two lines are a table only with clearly short cells and a gap this many line heights wide.
TWO_ROW_GAP = 2.0
SHORT_CELL_WORDS = 4
# Scattered text (a form, labels): every line in pieces of at most this many words.
SCATTERED_WORDS = 3
# A run's edge counts as on a column's edge within this many points (Docling's cell boxes are loose).
COLUMN_PT = 4.0

Columns = Sequence[Tuple[float, float]]  # (left, right) of each column of a table Docling recognised


def _box(block: Sequence[Line]) -> Box:
    return (min(r[0] for line in block for r in line.runs), max(line.top for line in block),
            max(r[1] for line in block for r in line.runs), min(line.bottom for line in block))


def _short(text: str) -> bool:
    return len(text.split()) <= SHORT_CELL_WORDS and not _SENTENCE_END.search(text.strip())


def _on_columns(line: Line, columns: Columns, wrapped: bool) -> bool:
    """A printed row of a table whose columns Docling gave: it starts at the first column, each piece starts
    or ends on the edge of a column of its own, and nothing reaches past the table's right edge. A line in
    one piece only counts as a wrapped cell (``wrapped``: the line above was a row) in a later column."""
    runs = sorted(line.runs)
    if not runs or runs[-1][1] > columns[-1][1] + COLUMN_PT:
        return False
    if len(runs) < 2:
        return wrapped and runs[0][0] > columns[0][0] + COLUMN_PT and any(
            abs(runs[0][0] - c[0]) <= COLUMN_PT for c in columns[1:])
    if abs(runs[0][0] - columns[0][0]) > COLUMN_PT:
        return False  # a row starts in the first column; a line starting elsewhere is text
    used = []
    for r in runs:
        k = next((i for i, c in enumerate(columns) if abs(r[0] - c[0]) <= COLUMN_PT or abs(r[1] - c[1]) <= COLUMN_PT), None)
        if k is None or k in used:
            return False
        used.append(k)
    return True


def _table_rows(lines: Sequence[Line], columns: Columns, start: int, step: int) -> int:
    """How many lines from ``start`` (going by ``step``: 1 down, -1 up) are rows of the table's columns."""
    count, k = 0, start
    while 0 <= k < len(lines) and _on_columns(lines[k], columns, wrapped=count > 0):
        count, k = count + 1, k + step
    # A row is never only a wrapped piece: drop wrapped pieces at the far end.
    while count and len(lines[start + step * (count - 1)].runs) < 2:
        count -= 1
    return count


# Printed lines of a table or form never overlap: a "line" more than this share of its height into the one
# above is a subscript or a power of the same printed line (maths).
MAX_OVERLAP = 0.3


def _apart(upper: Line, lower: Line) -> bool:
    height = max(1.0, lower.top - lower.bottom)
    return lower.top - upper.bottom <= MAX_OVERLAP * height


def _scattered(lines: Sequence[Line], start: int) -> int:
    """Last index of a run of 3+ lines from ``start`` that are all short scattered pieces (a form, a
    timetable with uneven columns, labels), or -1."""
    k = start
    while k < len(lines) and len(lines[k].runs) >= 2 and (k == start or _apart(lines[k - 1], lines[k])) and all(
            len(r[2].split()) <= SCATTERED_WORDS and not _SENTENCE_END.search(r[2].strip()) for r in lines[k].runs):
        k += 1
    return k - 1 if k - start >= MIN_LINES else -1


def _block_at(lines: Sequence[Line], start: int) -> Tuple[Optional[Block], int]:
    """(the table starting at ``start`` or None, the index to look at next)."""
    if not _gaps(lines[start]):
        return None, start + 1
    last, bands, gapped = _run_from(lines, start)
    block = lines[start:last + 1]
    height = max(1.0, lines[start].top - lines[start].bottom)
    if gapped == 2 and len(block) == 2:  # two rows: only clearly a table
        cells = [r[2] for line in block for r in line.runs]
        wide = [b for b in bands if b[1] - b[0] >= TWO_ROW_GAP * height and _aligned(block, b, least=2)]
        if wide and all(_short(c) for c in cells):
            rows = _rows(block, wide)
            return Block(start, last, "picture", [" ".join(c for c in row if c) for row in rows], _box(block)), last + 1
    bands = [band for band in bands if _aligned(block, band)]
    if gapped >= MIN_LINES and bands:
        cells = _rows(block, bands)
        kind = "rows" if _sentences(cells) else "picture"
        return Block(start, last, kind, [" ".join(c for c in row if c) for row in cells], _box(block)), last + 1
    end = _scattered(lines, start)
    if end >= 0:
        block = lines[start:end + 1]
        return Block(start, end, "picture", [" ".join(r[2] for r in line.runs) for line in block], _box(block)), end + 1
    return None, last + 1


def find_blocks(lines: Sequence[Line], above: Optional[Columns] = None,
                below: Optional[Columns] = None) -> List[Block]:
    """Every table among a paragraph's printed lines (top to bottom), in order. ``above`` / ``below``: the
    columns of a table Docling recognised just before / after this paragraph; lines at the paragraph's
    start / end on those columns are rows it left out, and are cut with it."""
    blocks: List[Block] = []
    first, last = 0, len(lines) - 1
    if above:
        n = _table_rows(lines, above, 0, 1)
        if n:
            part = lines[:n]
            blocks.append(Block(0, n - 1, "picture", [" ".join(r[2] for r in line.runs) for line in part], _box(part)))
            first = n
    tail: Optional[Block] = None
    if below and last >= first:
        n = _table_rows(lines, below, last, -1)
        n = min(n, last - first + 1)
        if n:
            part = lines[last - n + 1:]
            tail = Block(last - n + 1, last, "picture", [" ".join(r[2] for r in line.runs) for line in part], _box(part))
            last -= n
    k = first
    while k <= last:
        block, k = _block_at(lines[:last + 1], k)
        if block is not None:
            blocks.append(block)
    if tail is not None:
        blocks.append(tail)
    return blocks


def find_block(lines: Sequence[Line]) -> Optional[Block]:
    """The first table printed without lines among a paragraph's printed lines, or None."""
    blocks = find_blocks(lines)
    return blocks[0] if blocks else None
