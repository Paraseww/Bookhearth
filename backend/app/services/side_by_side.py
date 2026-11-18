"""Finds charts printed as two side-by-side columns and writes them as markdown tables.

A two-column chart ("How Men Hide Their Pain" | "How Women Hide Their Pain")
is often not recognised as a table: Docling reads it piece by piece, in a mixed
order (left 1, right 1, left 2, left 3, right 2, ...). Positions show what
belongs together:

- every piece in a run sits wholly in the left or wholly in the right half of
  the text column, with a gap between the halves;
- pieces on both sides that start at the same height begin a row; a piece with
  no partner opposite it carries on the cell above it (a wrapped heading) while
  it still sits beside the other column's cell of that row;
- it is a chart only when at least ``MIN_ROWS`` rows line up like that, which a
  page set in two columns of running text does not do.

A piece below both columns ends the chart, so text after it stays text.
"""
import re
from typing import Callable, Dict, List, Optional, Set, Tuple

from docling_core.types.doc import DocItemLabel, DoclingDocument

# Rows that must line up before the pieces count as a chart.
MIN_ROWS = 2
# A piece may reach this far (share of the column width) past the column's middle.
MIDDLE_SLACK = 0.03
# Pieces whose tops differ by at most this (PDF points) start the same row:
# printed charts line their rows up exactly.
ROW_TOLERANCE = 4.0
# With the other column's cell still empty: a piece further below the cell above
# it than this (points, about 2.5 lines) ends the chart.
MAX_GAP = 30.0

_CELLS = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.LIST_ITEM, DocItemLabel.SECTION_HEADER}
_DIGITS = re.compile(r"\d+")


class _Piece:
    def __init__(self, item, label, left: float, top: float, right: float, bottom: float):
        self.item = item
        self.label = label
        self.left, self.top, self.right, self.bottom = left, top, right, bottom


def _box(doc: DoclingDocument, prov) -> Tuple[float, float, float, float]:
    page = doc.pages.get(prov.page_no)
    box = prov.bbox.to_bottom_left_origin(page.size.height) if page is not None else prov.bbox
    return box.l, box.t, box.r, box.b


def _cell_text(piece: _Piece) -> str:
    text = " ".join((getattr(piece.item, "text", "") or "").split())
    if piece.label == DocItemLabel.LIST_ITEM and getattr(piece.item, "enumerated", False):
        digits = _DIGITS.search(getattr(piece.item, "marker", "") or "")
        if digits:
            text = f"{digits.group(0)}. {text}"
    return text.replace("|", "/")


def _table(rows: List[Tuple[List[_Piece], List[_Piece]]]) -> str:
    """Markdown table; the first row is the header (the reader shows it as one
    unless it starts with a number)."""

    def line(cells: Tuple[List[_Piece], List[_Piece]]) -> str:
        return "| " + " | ".join(" ".join(_cell_text(p) for p in cell) for cell in cells) + " |"

    return "\n".join([line(rows[0]), "| --- | --- |"] + [line(row) for row in rows[1:]])


def _list_lines(rows: List[Tuple[List[_Piece], List[_Piece]]]) -> List[str]:
    """A list printed in two columns: the left column top to bottom, then the right."""
    lines = []
    for side in (0, 1):
        for row in rows:
            for piece in row[side]:
                text = " ".join((getattr(piece.item, "text", "") or "").split())
                numbered = getattr(piece.item, "enumerated", False) and _DIGITS.search(getattr(piece.item, "marker", "") or "")
                lines.append(_cell_text(piece) if numbered else f"- {text}")
    return lines


def _chart(run: List[_Piece], middle: float, slack: float) -> Optional[Tuple[List[_Piece], object]]:
    """The pieces of ``run`` that form a chart, and its table (str) or list lines (list), or None."""
    lefts = [p for p in run if p.right <= middle + slack]
    rights = [p for p in run if p not in lefts]
    if len(lefts) < MIN_ROWS or len(rights) < MIN_ROWS:
        return None
    rows: List[Tuple[List[_Piece], List[_Piece]]] = []
    starts: List[float] = []
    aligned = 0
    for piece in sorted(run, key=lambda p: -p.top):
        side = 0 if piece in lefts else 1
        partner = any(
            abs(o.top - piece.top) <= ROW_TOLERANCE
            for o in (rights if side == 0 else lefts)
        )
        if rows and abs(starts[-1] - piece.top) <= ROW_TOLERANCE and not rows[-1][side]:
            rows[-1][side].append(piece)  # the other half of a row already started
            continue
        if partner:
            rows.append(([], []))
            starts.append(piece.top)
            rows[-1][side].append(piece)
            aligned += 1
            continue
        cell = rows[-1][side] if rows else None
        other = rows[-1][1 - side] if rows else None
        # A wrapped line still sits beside the other column's cell of its row;
        # a piece below both columns comes after the chart.
        beside = min(p.bottom for p in other) - ROW_TOLERANCE if other else cell[-1].bottom - MAX_GAP if cell else None
        if cell and piece.top >= beside:
            cell.append(piece)  # carries on the cell above (a wrapped line)
            continue
        if rows:
            break  # below the chart: it has ended
    rows = [r for r in rows if r[0] and r[1]]
    if aligned < MIN_ROWS or len(rows) < MIN_ROWS:
        return None
    pieces = [p for row in rows for cell in row for p in cell]
    if all(p.label == DocItemLabel.LIST_ITEM for p in pieces):
        return pieces, _list_lines(rows)  # one list printed in two columns, not a chart
    return pieces, _table(rows)


def chart_tables(doc: DoclingDocument, label_of: Callable[[object], object]) -> Tuple[Dict[str, object], Set[str]]:
    """Finds side-by-side charts and lists.

    Returns ``(tables, members)``: the reference of each block's first piece in
    reading order -> its markdown table (str), or its list lines (list) for a
    list printed in two columns; and the references of every piece that belongs
    to such a block (written as part of it, not on their own).
    """
    by_page: Dict[int, List[_Piece]] = {}
    for item, _ in doc.iterate_items():
        label = label_of(item)
        provs = getattr(item, "prov", None) or []
        if label not in _CELLS or len(provs) != 1 or not (getattr(item, "text", "") or "").strip():
            by_page.setdefault(provs[0].page_no if provs else -1, []).append(None)  # breaks a run
            continue
        by_page.setdefault(provs[0].page_no, []).append(_Piece(item, label, *_box(doc, provs[0])))

    tables: Dict[str, object] = {}
    members: Set[str] = set()
    for pieces in by_page.values():
        real = [p for p in pieces if p is not None]
        if not real:
            continue
        col_left = min(p.left for p in real)
        col_right = max(p.right for p in real)
        middle = (col_left + col_right) / 2
        slack = MIDDLE_SLACK * (col_right - col_left)
        run: List[_Piece] = []
        for piece in pieces + [None]:
            one_side = piece is not None and (piece.right <= middle + slack or piece.left >= middle - slack)
            if one_side:
                run.append(piece)
                continue
            if len(run) >= 2 * MIN_ROWS:
                found = _chart(run, middle, slack)
                if found:
                    chart, table = found
                    first = min(chart, key=lambda p: run.index(p))
                    tables[first.item.self_ref] = table
                    members.update(p.item.self_ref for p in chart)
            run = []
    return tables, members



_OPEN_END = re.compile(r"[A-Za-z,;-]$")
_LOWER_START = re.compile(r"^[a-z]")


def _rows(table: str) -> List[List[str]]:
    rows = []
    for line in table.split("\n"):
        cells = [c.strip() for c in line.strip()[1:-1].split(" | ")]
        if not all(set(c) <= set("-: ") for c in cells):  # skip the separator line
            rows.append(cells)
    return rows


def continue_table(previous: str, table: str) -> Optional[str]:
    """Joins ``table`` (a chart's next page) onto ``previous``, or None when they don't match.

    The next page's first row is a header only in look: it carries on the row
    the page break cut ("...and need" / "empathy.") when its cells start in
    lower case or the cut row's cells stop mid-sentence.
    """
    before, after = _rows(previous), _rows(table)
    if not before or not after or len(before[-1]) != len(after[0]):
        return None
    first, last = after[0], before[-1]
    if all(_LOWER_START.match(c) for c in first if c) or all(_OPEN_END.search(c) for c in last if c):
        before[-1] = [f"{a} {b}".strip() for a, b in zip(last, first, strict=True)]
        after = after[1:]
    lines = ["| " + " | ".join(r) + " |" for r in before + after]
    return "\n".join(lines[:1] + ["| --- | --- |"] + lines[1:])
