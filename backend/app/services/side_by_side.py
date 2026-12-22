"""Finds charts printed as side-by-side columns and writes them as markdown tables.

A chart printed in columns ("How Men Hide Their Pain" | "How Women Hide Their Pain", or three
columns "What She Should Say" | "What She Should Not Say" | "What He Hears") is often not
recognised as a table: Docling reads it piece by piece, in a mixed order (left 1, right 1, left 2,
left 3, right 2, ...). Positions show what belongs together:

- the columns are found from the page itself: the narrow pieces that have a neighbour beside them
  at the same height leave clear vertical gaps between them (at most one piece, a title across the chart, crosses a gap), whatever the columns' widths
  and number, so they need not meet at the page's middle;
- every piece in a run sits wholly in one column;
- pieces in different columns that start at the same height begin a row; a piece with no partner
  carries on the cell above it (a wrapped line) while it still sits beside another column's cell
  of that row;
- it is a chart only when at least ``MIN_ROWS`` rows line up like that, which a page set in
  columns of running text does not do.

A piece Docling read across two or more columns inside a chart (two cells glued together) is cut
back into its cells with the PDF's own text (``text_in``) when that is available; otherwise it ends
the chart. A piece below the columns ends the chart, so text after it stays text.
"""
import re
from itertools import pairwise
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from docling_core.types.doc import DocItemLabel, DoclingDocument

# Rows that must line up before the pieces count as a chart.
MIN_ROWS = 2
# Pieces whose tops differ by at most this (PDF points) start the same row:
# printed charts line their rows up exactly.
ROW_TOLERANCE = 4.0
# With the other columns' cells still empty: a piece further below the cell above
# it than this (points, about 2.5 lines) ends the chart.
MAX_GAP = 30.0
# A gap between columns is at least this wide (points) ...
MIN_GAP = 4.0
# ... and crossed by at most this many pieces (a title over the chart).
GAP_CROSSINGS = 1
# Pieces wider than this share of the text column are running text, not cells.
CELL_MAX_WIDTH = 0.6
# A piece may reach this far (points) past its column's edge.
EDGE_SLACK = 2.0

_CELLS = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.LIST_ITEM, DocItemLabel.SECTION_HEADER}
_DIGITS = re.compile(r"\d+")

Box = Tuple[float, float, float, float]  # left, top, right, bottom; PDF points, bottom-left origin
TextIn = Callable[[int, Box], str]  # (page number, box) -> the PDF's own text inside the box


class _Piece:
    def __init__(self, item, label, left: float, top: float, right: float, bottom: float,
                 page: int = 0, text: Optional[str] = None):
        self.item = item
        self.label = label
        self.left, self.top, self.right, self.bottom = left, top, right, bottom
        self.page = page
        self.text = " ".join((text if text is not None else (getattr(item, "text", "") or "")).split())


def _box(doc: DoclingDocument, prov) -> Tuple[float, float, float, float]:
    page = doc.pages.get(prov.page_no)
    box = prov.bbox.to_bottom_left_origin(page.size.height) if page is not None else prov.bbox
    return box.l, box.t, box.r, box.b


def _cell_text(piece: _Piece) -> str:
    text = piece.text
    if piece.label == DocItemLabel.LIST_ITEM and getattr(piece.item, "enumerated", False):
        digits = _DIGITS.search(getattr(piece.item, "marker", "") or "")
        if digits:
            text = f"{digits.group(0)}. {text}"
    return text.replace("|", "/")


Row = List[List[_Piece]]  # one list of pieces per column


def _separator(columns: int) -> str:
    return "| " + " | ".join(["---"] * columns) + " |"


def _table(rows: List[Row]) -> str:
    """Markdown table; the first row is the header (the reader shows it as one
    unless it starts with a number)."""

    def line(cells: Row) -> str:
        return "| " + " | ".join(" ".join(_cell_text(p) for p in cell) for cell in cells) + " |"

    return "\n".join([line(rows[0]), _separator(len(rows[0]))] + [line(row) for row in rows[1:]])


def _list_lines(rows: List[Row]) -> List[str]:
    """A list printed in columns: the first column top to bottom, then the next."""
    lines = []
    for side in range(len(rows[0])):
        for row in rows:
            for piece in row[side]:
                numbered = getattr(piece.item, "enumerated", False) and _DIGITS.search(getattr(piece.item, "marker", "") or "")
                lines.append(_cell_text(piece) if numbered else f"- {piece.text}")
    return lines


def _columns(pieces: List[_Piece]) -> List[Tuple[float, float]]:
    """The page's columns ``(left, right)``, left to right, from the gaps the narrow pieces leave;
    ``[]`` when there are not two columns.

    A point across the page is open when no piece covers it, or when the only pieces covering it
    (at most ``GAP_CROSSINGS``) cross it: other pieces crowd their span on both sides of it (a title
    over the chart, two cells Docling glued together). A cell that merely reaches further than its
    neighbours is not crossing anything. A gap is a run of open points ``MIN_GAP`` wide or more.
    """
    if not pieces:
        return []
    width = max(p.right for p in pieces) - min(p.left for p in pieces)
    narrow = [p for p in pieces if p.right - p.left <= CELL_MAX_WIDTH * width]
    # Only pieces with a neighbour beside them, starting at the same height, show where the columns
    # are: a short line elsewhere on the page ("Let's look at each more closely:") may reach across
    # a gap between columns.
    narrow = [p for p in narrow if any(
        o is not p and abs(o.top - p.top) <= ROW_TOLERANCE and (o.left >= p.right or o.right <= p.left)
        for o in pieces)]
    if len(narrow) < 2 * MIN_ROWS:
        return []
    lo, hi = int(min(p.left for p in narrow)), int(max(p.right for p in narrow)) + 1
    size = hi - lo + 1
    covering: List[List[_Piece]] = [[] for _ in range(size)]
    for p in narrow:
        for x in range(int(p.left) - lo, int(p.right) - lo + 1):
            covering[x].append(p)
    crowded = [len(c) > GAP_CROSSINGS for c in covering]

    def crosses(p: _Piece, x: int) -> bool:
        a, b = int(p.left) - lo, int(p.right) - lo
        return any(crowded[a:x]) and any(crowded[x + 1:b + 1])

    open_ = [not c or (len(c) <= GAP_CROSSINGS and all(crosses(p, x) for p in c)) for x, c in enumerate(covering)]
    columns: List[Tuple[float, float]] = []
    x = 0
    while x < size:
        if open_[x]:
            x += 1
            continue
        start = x
        while x < size:
            if open_[x]:
                end = x
                while end + 1 < size and open_[end + 1]:
                    end += 1
                if end - x + 1 >= MIN_GAP:
                    break
                x = end + 1
                continue
            x += 1
        stop = x - 1
        while stop > start and not covering[stop]:
            stop -= 1
        columns.append((start + lo, stop + lo))
    columns = [(left, right) for left, right in columns if right - left >= MIN_GAP]
    return columns if len(columns) >= 2 else []


def _column_of(piece: _Piece, columns: List[Tuple[float, float]]) -> Optional[int]:
    for k, (left, right) in enumerate(columns):
        if piece.left >= left - EDGE_SLACK and piece.right <= right + EDGE_SLACK:
            return k
    return None


def _split(piece: _Piece, columns: List[Tuple[float, float]], text_in: Optional[TextIn]) -> Optional[List[_Piece]]:
    """A piece Docling read across several columns, cut back into its cells with the PDF's own text."""
    if text_in is None:
        return None
    from app.services.ocr_patch import is_scrambled_piece

    spanned = [(k, c) for k, c in enumerate(columns) if piece.left < c[1] and piece.right > c[0]]
    if len(spanned) < 2:
        return None
    # Cells glued together leave the gaps between the columns empty on the page; a paragraph or a
    # heading running across them has letters there, and is never cut.
    for (_a, (_l1, right)), (_b, (left, _r2)) in pairwise(spanned):
        # Only the middle half of the gap: a reader may draw column boxes a few points tighter than
        # the printed text (pypdfium2), so a cell's last letter can reach into the gap's edges.
        quarter = (left - right) / 4
        try:
            ink = text_in(piece.page, (right + quarter, piece.top, left - quarter, piece.bottom))
        except Exception:
            return None
        if (ink or "").replace("\xa0", " ").strip():
            return None
    parts = []
    for _k, (left, right) in spanned:
        box = (max(left, piece.left), piece.top, min(right, piece.right), piece.bottom)
        try:
            text = " ".join((text_in(piece.page, box) or "").split())
        except Exception:
            return None
        if not text or is_scrambled_piece(text):
            return None
        parts.append(_Piece(piece.item, piece.label, box[0], box[1], box[2], box[3], piece.page, text))
    return parts


def _on_a_row(piece: _Piece, run: List[Tuple[_Piece, int]], columns: List[Tuple[float, float]],
              later: Sequence[Optional[_Piece]] = ()) -> bool:
    """A glued piece belongs to a row: a cell of a column it does not cover starts at its height (read
    before it, or later on the page: pypdfium2's reading order puts it after), or it covers every column
    right below the rows read so far (a whole row glued together)."""
    covered = {k for k, (left, right) in enumerate(columns) if piece.left < right and piece.right > left}
    if any(k not in covered and abs(p.top - piece.top) <= ROW_TOLERANCE for p, k in run):
        return True
    for other in later:
        k = _column_of(other, columns) if other is not None else None
        if k is not None and k not in covered and abs(other.top - piece.top) <= ROW_TOLERANCE:  # type: ignore[union-attr]
            return True
    lowest = min(p.bottom for p, _ in run)
    return len(covered) == len(columns) and lowest - piece.top <= MAX_GAP


def _chart(run: List[Tuple[_Piece, int]], columns: int, cut: Optional[float] = None) -> Optional[Tuple[List[_Piece], object]]:
    """The pieces of ``run`` (piece, column) that form a chart, and its table (str) or list lines
    (list), or None. ``cut``: the top of a row that could not be read (cells glued together); the
    chart ends above it."""
    if cut is not None:
        run = [(p, k) for p, k in run if p.top > cut + ROW_TOLERANCE]
    by_col: List[List[_Piece]] = [[] for _ in range(columns)]
    for piece, k in run:
        by_col[k].append(piece)
    if sum(1 for c in by_col if len(c) >= MIN_ROWS) < 2:
        return None
    rows: List[Row] = []
    starts: List[float] = []
    aligned = 0

    def has_partner(piece: _Piece, side: int) -> bool:
        return any(abs(o.top - piece.top) <= ROW_TOLERANCE for k, col in enumerate(by_col) if k != side for o in col)

    row_tops = [p.top for p, k in run if has_partner(p, k)]
    for piece, side in sorted(run, key=lambda pk: -pk[0].top):
        partner = has_partner(piece, side)
        if rows and abs(starts[-1] - piece.top) <= ROW_TOLERANCE and not rows[-1][side]:
            rows[-1][side].append(piece)  # another cell of a row already started
            continue
        if partner:
            rows.append([[] for _ in range(columns)])
            starts.append(piece.top)
            rows[-1][side].append(piece)
            aligned += 1
            continue
        cell = rows[-1][side] if rows else None
        others = [p for k, c in enumerate(rows[-1]) if k != side for p in c] if rows else []
        # A wrapped line still sits beside the other columns' cells of its row;
        # a piece below all columns comes after the chart.
        beside = min(p.bottom for p in others) - ROW_TOLERANCE if others else cell[-1].bottom - MAX_GAP if cell else None
        if cell and piece.top >= beside:
            cell.append(piece)  # carries on the cell above (a wrapped line)
            continue
        # Between two rows, right under its own cell: the cell wraps, though the other columns' cells
        # have ended at its height (both headers in two lines, their second lines at different heights).
        if cell and any(t < piece.top - ROW_TOLERANCE for t in row_tops) and cell[-1].bottom - piece.top <= MAX_GAP:
            cell.append(piece)
            continue
        if rows:
            break  # below the chart: it has ended
    used = [k for k in range(columns) if any(r[k] for r in rows)]
    rows = [[r[k] for k in used] for r in rows]
    rows = [r for r in rows if all(r)]  # the reader drops empty cells: every row needs all its cells
    if len(used) < 2 or aligned < MIN_ROWS or len(rows) < MIN_ROWS:
        return None
    pieces = [p for row in rows for cell in row for p in cell]
    if all(p.label == DocItemLabel.LIST_ITEM for p in pieces) and not _held_in_rows(rows):
        return pieces, _list_lines(rows)  # one list printed in columns, not a chart
    return pieces, _table(rows)


def _held_in_rows(rows: List[Row]) -> bool:
    """Items paired row by row: some column leaves an empty gap so that its next item still starts
    beside the next item of the other column (a longer item on one side). A list simply printed in
    two columns flows on with even gaps, so it is read as one list."""
    for row, after in zip(rows, rows[1:], strict=False):
        gaps = [cell[-1].bottom - after[k][0].top for k, cell in enumerate(row)]
        if max(gaps) - min(gaps) > 2 * ROW_TOLERANCE:
            return True
    return False


def _whole_chart(run: List[Tuple[_Piece, int]], columns: int, parts_of: Dict[str, int],
                 cut: Optional[float] = None) -> Optional[Tuple[List[_Piece], object]]:
    """``_chart``, but never taking only some parts of an item Docling gave in several boxes: its
    words would be lost (the item is written once, as a chart member or as text). Such items leave
    the run and stay text."""
    for _ in range(4):
        found = _chart(run, columns, cut)
        if not found:
            return None
        taken: Dict[str, int] = {}
        for p in found[0]:
            taken[p.item.self_ref] = taken.get(p.item.self_ref, 0) + 1
        partial = {ref for ref, n in taken.items() if n < parts_of.get(ref, 1)}
        if not partial:
            return found
        run = [(p, k) for p, k in run if p.item.self_ref not in partial]
    return None


def _close(run: List[Tuple[_Piece, int]], columns: int, cut: Optional[float],
           tables: Dict[str, object], members: Set[str], found_charts: List[Dict], parts_of: Dict[str, int]) -> None:
    """Records the chart a finished run forms, if any."""
    if len(run) < 2 * MIN_ROWS:
        return
    found = _whole_chart(run, columns, parts_of, cut)
    if found:
        chart, table = found
        order = [p for p, _ in run]
        first = min(chart, key=lambda p: order.index(p))
        tables[first.item.self_ref] = table
        members.update(p.item.self_ref for p in chart)
        found_charts.append({"ref": first.item.self_ref, "first": first, "run": run})


# A row at the foot of the page before lines up with a column when its left edge is this close (points).
LEFT_SLACK = 6.0
# Pieces of the page before are lifted this far (points) so they sort above the next page's rows.
PAGE_LIFT = 2000.0


def _shifted(piece: _Piece, lift: float, text: Optional[str] = None,
             left: Optional[float] = None, right: Optional[float] = None) -> _Piece:
    return _Piece(piece.item, piece.label, piece.left if left is None else left, piece.top + lift,
                  piece.right if right is None else right, piece.bottom + lift, piece.page,
                  piece.text if text is None else text)


def _header_parts(piece: _Piece, lefts: List[float], text_in: Optional[TextIn]) -> Optional[List[_Piece]]:
    """A header line Docling glued together (its box may cover only the first header), cut at the
    columns' left edges with the PDF's own text; ``None`` unless every column gets text and nothing
    runs into the start of the next column."""
    if text_in is None:
        return None
    from app.services.ocr_patch import is_scrambled_piece

    parts = []
    try:
        for k, left in enumerate(lefts):
            if k and (text_in(piece.page, (left - 3.0, piece.top, left - 0.5, piece.bottom)) or "").replace("\xa0", " ").strip():
                return None  # letters run into this column: one line, not two headers
            band_left = 0.0 if k == 0 else left - 0.5
            band_right = lefts[k + 1] - 0.5 if k + 1 < len(lefts) else 100000.0
            text = " ".join((text_in(piece.page, (band_left, piece.top, band_right, piece.bottom)) or "").split())
            if not text or is_scrambled_piece(text):
                return None
            parts.append(_shifted(piece, PAGE_LIFT, text, left=left, right=left + 1.0))
    except Exception:
        return None
    return parts


def _merge_onto(earlier: Dict, chart: Dict, lefts: List[float], used: List[int],
                tables: Dict[str, object], members: Set[str], parts_of: Dict[str, int]) -> None:
    """``chart`` (top of a page) carries on ``earlier`` (foot of the page before) when their columns
    start at the same places: one table from both."""
    e_used = sorted({k for _, k in earlier["run"]})
    e_lefts = [min(p.left for p, k in earlier["run"] if k == u) for u in e_used]
    if len(e_lefts) != len(lefts) or any(abs(a - b) > LEFT_SLACK for a, b in zip(e_lefts, lefts, strict=True)):
        return
    run = [(_shifted(p, PAGE_LIFT), e_used.index(k)) for p, k in earlier["run"]]
    run += [(p, used.index(k)) for p, k in chart["run"]]
    found = _whole_chart(run, len(used), parts_of)
    if not found or not isinstance(found[1], str):
        return
    del tables[chart["ref"]]
    tables[earlier["ref"]] = found[1]
    members.update(p.item.self_ref for p in found[0])


def _fits(piece: _Piece, lefts: List[float]) -> Optional[int]:
    """The column whose left edge the piece starts at, staying clear of the next column."""
    for k, left in enumerate(lefts):
        if abs(piece.left - left) <= LEFT_SLACK and (k + 1 == len(lefts) or piece.right < lefts[k + 1] - 0.5):
            return k
    return None


def _join_page_starts(by_page: Dict[int, List[Optional[_Piece]]], found_charts: List[Dict],
                      tables: Dict[str, object], members: Set[str], text_in: Optional[TextIn],
                      parts_of: Dict[str, int]) -> None:
    """A chart starting at the top of a page whose first rows (and header) sit at the foot of the page
    before, too few there to count as a chart on their own: those rows join it, and a header line
    Docling glued together right above them is cut into its column headers."""
    for chart in found_charts:
        first: _Piece = chart["first"]
        page = [p for p in by_page.get(first.page, []) if p is not None]
        before = by_page.get(first.page - 1)
        if not page or page[0] is not first or not before:
            continue
        used = sorted({k for _, k in chart["run"]})
        lefts = [min(p.left for p, k in chart["run"] if k == u) for u in used]

        last = next((p for p in reversed(before) if p is not None), None)
        earlier = next((c for c in found_charts if c is not chart and last is not None
                        and any(p is last for p, _ in c["run"])), None)
        if earlier is not None:
            # The page before ends with a chart of its own. Two tables join later (continue_table);
            # rows that came out as a list here (all list items) join that chart now.
            if isinstance(tables.get(chart["ref"]), list) and chart["ref"] in tables and earlier["ref"] in tables:
                _merge_onto(earlier, chart, lefts, used, tables, members, parts_of)
            continue
        tail: List[Tuple[_Piece, int]] = []
        header: Optional[_Piece] = None
        for piece in reversed(before):
            if piece is not None and piece.item.self_ref in members:
                break
            k = _fits(piece, lefts) if piece is not None else None
            if k is None:
                header = piece
                break
            tail.append((piece, k))
        if len({k for _, k in tail}) < 2:
            continue
        tail.reverse()
        top = max(p.top for p, _ in tail)
        parts = _header_parts(header, lefts, text_in) if header is not None and 0 <= header.bottom - top <= MAX_GAP else None
        run = [(p, k) for k, p in enumerate(parts or [])]
        run += [(_shifted(p, PAGE_LIFT), k) for p, k in tail]
        run += [(p, used.index(k)) for p, k in chart["run"]]
        found = _whole_chart(run, len(used), parts_of)
        if not found or not isinstance(found[1], str):
            continue
        del tables[chart["ref"]]
        start = parts[0] if parts else min((p for p, _ in tail), key=before.index)
        tables[start.item.self_ref] = found[1]
        members.update(p.item.self_ref for p in found[0])
        if parts:
            members.add(header.item.self_ref)  # type: ignore[union-attr]


def chart_tables(doc: DoclingDocument, label_of: Callable[[object], object],
                 text_in: Optional[TextIn] = None) -> Tuple[Dict[str, object], Set[str]]:
    """Finds charts and lists printed in columns.

    Returns ``(tables, members)``: the reference of each block's first piece in
    reading order -> its markdown table (str), or its list lines (list) for a
    list printed in columns; and the references of every piece that belongs
    to such a block (written as part of it, not on their own). ``text_in(page, box)``
    gives the PDF's own text in a box, to cut apart cells Docling glued together.
    """
    by_page: Dict[int, List[Optional[_Piece]]] = {}
    parts_of: Dict[str, int] = {}  # items given in several boxes: how many pieces each became
    for item, _ in doc.iterate_items():
        label = label_of(item)
        provs = getattr(item, "prov", None) or []
        text = getattr(item, "text", "") or ""
        if label not in _CELLS or not provs or not text.strip():
            by_page.setdefault(provs[0].page_no if provs else -1, []).append(None)  # breaks a run
            continue
        if len(provs) == 1:
            by_page.setdefault(provs[0].page_no, []).append(_Piece(item, label, *_box(doc, provs[0]), page=provs[0].page_no))
            continue
        # One text with a box per part (two headers Docling read as one; a chart cell going on at the
        # top of the next page): a piece per box, its text cut by the box's characters. A chart takes
        # every part on its own page; parts on the next page join it as its last row's continuation.
        parts = [text[pr.charspan[0]:pr.charspan[1]].strip() if pr.charspan else "" for pr in provs]
        if not all(parts):
            by_page.setdefault(provs[0].page_no, []).append(None)
            continue
        for pr, part in zip(provs, parts, strict=True):
            by_page.setdefault(pr.page_no, []).append(_Piece(item, label, *_box(doc, pr), page=pr.page_no, text=part))
        on_first = sum(1 for pr in provs if pr.page_no == provs[0].page_no)
        if on_first > 1:
            parts_of[item.self_ref] = on_first

    tables: Dict[str, object] = {}
    members: Set[str] = set()
    found_charts: List[Dict] = []
    for pieces in by_page.values():
        real = [p for p in pieces if p is not None]
        columns = _columns(real)
        if not columns:
            continue
        run: List[Tuple[_Piece, int]] = []

        for at, piece in enumerate(pieces + [None]):
            k = _column_of(piece, columns) if piece is not None else None
            if k is not None:
                run.append((piece, k))
                continue
            # Two cells Docling glued together: only inside a chart already under way, on a row of it.
            started = len({c for _, c in run}) >= 2
            parts = (_split(piece, columns, text_in) if piece is not None and started
                     and _on_a_row(piece, run, columns, pieces[at + 1:]) else None)
            if parts:
                run.extend((p, _column_of(p, columns)) for p in parts)  # type: ignore[misc]
                continue
            if piece is not None and started and piece.top > max(p.top for p, _ in run) + ROW_TOLERANCE:
                continue  # above every row read so far (a title read late): not part of the chart, no end
            # The chart ends above a piece that sits among or below its rows.
            _close(run, len(columns), piece.top if piece is not None and started else None, tables, members,
                   found_charts, parts_of)
            run = []
    _join_page_starts(by_page, found_charts, tables, members, text_in, parts_of)
    _join_next_page_tops(by_page, found_charts, tables, members)
    return tables, members


def _join_next_page_tops(by_page: Dict[int, List[Optional[_Piece]]], found_charts: List[Dict],
                         tables: Dict[str, object], members: Set[str]) -> None:
    """A chart ending at the foot of a page whose last row goes on at the top of the next page (one
    line of cells, too little to count as a chart there): those cells join its last row."""
    for chart in found_charts:
        ref = chart["ref"]
        if not isinstance(tables.get(ref), str):
            continue
        mine = [p for p, _ in chart["run"] if p.item.self_ref in members]
        if not mine:
            continue
        page = mine[0].page
        here = by_page.get(page, [])
        last = max(i for i, p in enumerate(here) if p is not None and p.item.self_ref in members)
        if any(p is not None for p in here[last + 1:]):
            continue  # something follows the chart on its page: it does not run on
        used = sorted({k for p, k in chart["run"] if p in mine})
        lefts = [min(p.left for p, k in chart["run"] if k == u and p in mine) for u in used]
        tops: List[Tuple[_Piece, int]] = []
        for piece in by_page.get(page + 1, []):
            if piece is None:
                if tops:
                    break
                continue  # a running header before the page's text
            k = _fits(piece, lefts)
            if k is None or (tops and abs(piece.top - tops[0][0].top) > ROW_TOLERANCE):
                break
            if piece.item.self_ref in members and all(piece.item is not p.item for p in mine):
                break  # the start of another chart: joined as a table later (continue_table)
            tops.append((piece, k))
        if not tops:
            continue
        rows = _rows(tables[ref])  # type: ignore[arg-type]
        for piece, k in tops:
            rows[-1][k] = f"{rows[-1][k]} {piece.text}".strip()
        lines = ["| " + " | ".join(r) + " |" for r in rows]
        tables[ref] = "\n".join(lines[:1] + [_separator(len(rows[0]))] + lines[1:])
        members.update(p.item.self_ref for p, _ in tops)


_OPEN_END = re.compile(r"[A-Za-z,;-]$")
_LOWER_START = re.compile(r"^[a-z]")


_SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")


def _rows(table: str) -> List[List[str]]:
    """The table's rows as cells; also for Docling's own tables (padded cells, ``|---|---|``)."""
    rows = []
    for line in table.split("\n"):
        line = line.strip()
        if not line or _SEPARATOR.match(line):
            continue
        rows.append([c.strip() for c in line[1:-1].split("|")])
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
    return "\n".join(lines[:1] + [_separator(len(before[0]))] + lines[1:])
