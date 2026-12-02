"""Rebuilds a book's contents page from where things sit on the page.

Docling recognises a contents block (label ``document_index``) and reads its
words correctly, but it often splits the rows and columns wrongly: some page
numbers drop out of the table and end up as loose text items below it. Every
piece still carries its position, and contents pages put titles on the left
and page numbers on the right, so each number is paired with the title on the
same line. That works for any layout without per-book rules.

The result is a marked block in the chapter markdown::

    <!-- echo:contents -->
    - Part One {{group}}
    - Chapter 1: Beginnings {{page:3}}
      - 1.1 Installing {{page:4}}
    - Epilogue {{entry}}
    <!-- /echo:contents -->

Two spaces of indent per level. ``{{group}}`` is a heading such as "Part One";
``{{entry}}`` is an entry without a page number. The reader draws the block as
a grid. Narration drops the ``{{...}}`` tags, so only the titles are read out.
When the pairing is unclear the block is left exactly as Docling made it.

Decisions use positions on the page:
- the page number is the right-most piece of a line, never the left-most;
- a line without a number that runs nearly to the page column wrapped, so it
  joins the next line;
- a line without a number that sits closer to the line above than entries sit
  to each other continues that entry;
- left positions give the nesting level (unless there are too many, as on a
  centred contents page).
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem

CONTENTS_START = "<!-- echo:contents -->"
CONTENTS_END = "<!-- /echo:contents -->"

# At least this share of the rows must get a page number, or the block is left alone.
MIN_NUMBERED_SHARE = 0.6
MIN_NUMBERED_ROWS = 2
# Extra room (points) around the contents box when collecting loose pieces.
SIDE_MARGIN = 24.0
EDGE_MARGIN = 4.0
# A numberless line that covers this share of the way to the page column wrapped.
FULL_LINE_SHARE = 0.75
# A line this much closer than the usual line spacing continues the line above.
CLOSE_LINE_SHARE = 0.75
# Left positions closer than this (points) are the same indent level.
INDENT_STEP = 8.0
MAX_LEVEL = 3
# More distinct left positions than this: not an indented list (e.g. centred), no levels.
MAX_INDENT_CLUSTERS = 4

_LOOSE_LABELS = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.LIST_ITEM}
_NUMBER = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})$")
# A title followed by a leader (dots, underscores, or a wide gap) and then a page number.
_TRAILING_NUMBER = re.compile(
    r"^(?P<title>.*?\S)\s*(?:[._·…\-–—](?:\s*[._·…\-–—]){2,}\s*|\s{3,})"
    r"(?P<num>\d{1,4}|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})\s*$"
)
_LEADER_TAIL = re.compile(r"[\s._·…\-–—]{2,}$")
_ENTRY_LINE = re.compile(r"^(?P<indent> *)- (?P<title>.*?) \{\{(?:page:(?P<page>[^}]*)|(?P<kind>group|entry))\}\}$")
# "2 Middles", "IV The Return": a numbered entry, not a group heading.
_LEADING_NUMBER = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})[.:)]?\s")
_SOFT = str.maketrans({"\xa0": " ", " ": " ", " ": " ", "\xad": "", "​": ""})


@dataclass(frozen=True)
class ContentsEntry:
    title: str
    page: Optional[str] = None
    level: int = 0
    group: bool = False  # a heading such as "Part One"


@dataclass
class _Piece:
    text: str
    left: float
    top: float
    bottom: float
    right: float = 0.0

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


# ---------------------------------------------------------------------------
# Markdown format
# ---------------------------------------------------------------------------
def contents_markdown(entries: List[ContentsEntry]) -> str:
    lines = [CONTENTS_START]
    for e in entries:
        if e.page is not None:
            tag = f"{{{{page:{e.page}}}}}"
        else:
            tag = "{{group}}" if e.group else "{{entry}}"
        lines.append(f"{'  ' * e.level}- {e.title} {tag}")
    lines.append(CONTENTS_END)
    return "\n".join(lines)


def parse_contents_markdown(md: str) -> List[ContentsEntry]:
    """Entries of every contents block in ``md``, in order (used by tests and tools)."""
    entries: List[ContentsEntry] = []
    inside = False
    for line in md.split("\n"):
        stripped = line.strip()
        if stripped == CONTENTS_START:
            inside = True
        elif stripped == CONTENTS_END:
            inside = False
        elif inside:
            m = _ENTRY_LINE.match(line.rstrip())
            if m:
                entries.append(ContentsEntry(
                    title=m.group("title"),
                    page=m.group("page"),
                    level=len(m.group("indent")) // 2,
                    group=m.group("kind") == "group",
                ))
    return entries


_BLOCK = re.compile(re.escape(CONTENTS_START) + r".*?" + re.escape(CONTENTS_END), re.S)
_CONTENTS_PICTURE = re.compile(r"<!-- echo:figure \S+\.png contents -->")


def contents_only(md: str) -> Optional[str]:
    """Just the rebuilt contents block(s) under one "Contents" heading, or None if there are none.

    Used for front-matter sections: the cover, scanner credits and repeated titles
    around a contents page add nothing to read or listen to.
    """
    # A contents page shown as its picture (formula_images, user 2026-12-02), else the rebuilt grid.
    blocks = _CONTENTS_PICTURE.findall(md) or _BLOCK.findall(md)
    if not blocks:
        return None
    return "## Contents\n\n" + "\n\n".join(blocks)


# ---------------------------------------------------------------------------
# Rebuilding
# ---------------------------------------------------------------------------
def rebuild_contents(doc: DoclingDocument) -> Dict[str, str]:
    """Replaces each confidently paired contents block in ``doc`` with a placeholder.

    Returns ``{placeholder: markdown block}``; after ``export_to_markdown`` the
    caller swaps each placeholder for its block. Loose pieces that were paired
    are removed from ``doc``. Blocks that can't be paired are left untouched.
    """
    blocks: Dict[str, str] = {}
    indexes = [item for item, _ in doc.iterate_items() if item.label == DocItemLabel.DOCUMENT_INDEX]
    for item in indexes:
        found = _entries_for(doc, item)
        if found is None:
            continue
        entries, consumed = found
        marker = f"ECHOCONTENTSBLOCK{len(blocks)}"
        # The placeholder keeps the area of the block and the loose numbers it took in, so the contents
        # page can be cut from the page as a picture.
        doc.insert_text(sibling=item, label=DocItemLabel.TEXT, text=marker, after=True, prov=_area(doc, item, consumed))
        doc.delete_items(node_items=[item, *consumed])
        blocks[marker] = contents_markdown(entries)
    return blocks


def _area(doc: DoclingDocument, index_item, consumed) -> Optional[ProvenanceItem]:
    """One provenance (top-left box) covering the contents block and the pieces it took in on its page."""
    if not index_item.prov:
        return None
    prov = index_item.prov[0]
    page = doc.pages.get(prov.page_no)
    height = page.size.height if page is not None else None
    boxes = [prov.bbox] + [c.prov[0].bbox for c in consumed if c.prov and c.prov[0].page_no == prov.page_no]
    if height is None and any(b.coord_origin != CoordOrigin.TOPLEFT for b in boxes):
        return None
    edges = [_top_left(b, height) for b in boxes]
    box = BoundingBox(l=min(e[0] for e in edges), t=min(e[1] for e in edges), r=max(e[2] for e in edges),
                      b=max(e[3] for e in edges), coord_origin=CoordOrigin.TOPLEFT)
    return ProvenanceItem(page_no=prov.page_no, bbox=box, charspan=(0, 0))


def _top_left(bbox, page_height: float) -> Tuple[float, float, float, float]:
    if bbox.coord_origin != CoordOrigin.TOPLEFT:
        bbox = bbox.to_top_left_origin(page_height=page_height)
    return bbox.l, bbox.t, bbox.r, bbox.b


def _entries_for(doc: DoclingDocument, index_item):
    if not index_item.prov:
        return None
    page_no = index_item.prov[0].page_no
    page = doc.pages.get(page_no)
    if page is None:
        return None
    height = page.size.height
    box_l, box_t, box_r, box_b = _top_left(index_item.prov[0].bbox, height)

    pieces: List[_Piece] = []
    for cell in getattr(getattr(index_item, "data", None), "table_cells", None) or []:
        if cell.bbox is not None and cell.text.strip():
            left, top, right, bottom = _top_left(cell.bbox, height)
            pieces.append(_Piece(cell.text, left, top, bottom, right))

    consumed = []
    for item, _ in doc.iterate_items():
        if item is index_item or item.label not in _LOOSE_LABELS or not item.prov:
            continue
        prov = item.prov[0]
        if prov.page_no != page_no or not (getattr(item, "text", "") or "").strip():
            continue
        left, top, right, bottom = _top_left(prov.bbox, height)
        inside_v = top >= box_t - EDGE_MARGIN and bottom <= box_b + EDGE_MARGIN
        inside_h = right > box_l - SIDE_MARGIN and left < box_r + SIDE_MARGIN
        if inside_v and inside_h:
            pieces.append(_Piece(item.text, left, top, bottom, right))
            consumed.append(item)

    entries = _pair(pieces)
    if entries is None:
        return None
    return entries, consumed


def _clean(text: str) -> str:
    text = text.translate(_SOFT)
    text = re.sub(r"[-‐‑]{2,}", "-", text)
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class _Line:
    title: str
    page: Optional[str]
    left: float
    right: float  # right edge of the title part
    top: float
    last_top: float  # top of the last printed line joined into this one
    page_left: Optional[float]  # where the page number starts, when it was its own piece


def _lines(pieces: List[_Piece]) -> List[_Line]:
    """Groups pieces into printed lines by height and splits each into title and page."""
    rows: List[List[_Piece]] = []
    for p in sorted(pieces, key=lambda p: (p.middle, p.left)):
        if rows and min(q.top for q in rows[-1]) <= p.middle <= max(q.bottom for q in rows[-1]):
            rows[-1].append(p)
        else:
            rows.append([p])

    lines: List[_Line] = []
    for row in rows:
        row.sort(key=lambda p: p.left)
        title_pieces, page, page_left = row, None, None
        last = row[-1].text.translate(_SOFT).strip()
        # The page number is the right-most piece, never the only or left-most one.
        if len(row) > 1 and _NUMBER.match(last):
            title_pieces, page, page_left = row[:-1], last, row[-1].left
        title = " ".join(t for t in (p.text.translate(_SOFT).strip() for p in title_pieces) if t)
        if page is None:
            m = _TRAILING_NUMBER.match(title)
            if m:
                title, page = m.group("title"), m.group("num")
        title = _clean(_LEADER_TAIL.sub("", title))
        if not title or (page is None and _NUMBER.match(title)):
            continue  # empty, or a lone number (e.g. the contents page's own page number)
        top = min(p.top for p in row)
        lines.append(_Line(title, page, title_pieces[0].left, max(p.right for p in title_pieces),
                           top, top, page_left))
    return lines


def _median(values: List[float]) -> Optional[float]:
    if not values:
        return None
    values = sorted(values)
    return values[len(values) // 2]


def _join_wrapped(lines: List[_Line]) -> List[_Line]:
    """Joins titles that wrapped onto a second printed line, using where the lines sit."""
    page_col = _median([ln.page_left for ln in lines if ln.page_left is not None])
    if page_col is None:
        page_col = max((ln.right for ln in lines), default=0.0)
    pitch = _median([b.top - a.top for a, b in zip(lines, lines[1:], strict=False) if b.top > a.top])

    def is_full(ln: _Line) -> bool:
        span = page_col - ln.left
        return span > 0 and (ln.right - ln.left) >= FULL_LINE_SHARE * span

    out: List[_Line] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        if ln.page is None:
            # Number on the last line: this line ran out of room and continues below.
            if (nxt is not None and nxt.page is not None and nxt.left >= ln.left - INDENT_STEP
                    and (nxt.title[:1].islower() or is_full(ln))):
                out.append(_Line(f"{ln.title} {nxt.title}", nxt.page, ln.left, nxt.right,
                                 ln.top, nxt.top, nxt.page_left))
                i += 2
                continue
            # Number on the first line: this line continues the entry above.
            prev = out[-1] if out else None
            if prev is not None and (
                ln.title[:1].islower()
                or (prev.page is not None and pitch and ln.left >= prev.left - INDENT_STEP
                    and ln.top - prev.last_top < CLOSE_LINE_SHARE * pitch)
            ):
                prev.title = f"{prev.title} {ln.title}"
                prev.last_top = ln.top
                i += 1
                continue
        out.append(ln)
        i += 1
    return out


def _levels(lines: List[_Line]) -> List[int]:
    """Nesting level of each line from its left position (0 when it isn't an indented list)."""
    clusters: List[float] = []
    for left in sorted(ln.left for ln in lines):
        if not clusters or left - clusters[-1] >= INDENT_STEP:
            clusters.append(left)
    if len(clusters) > MAX_INDENT_CLUSTERS:
        return [0] * len(lines)
    levels = []
    for ln in lines:
        level = max(i for i, c in enumerate(clusters) if ln.left >= c - INDENT_STEP / 2)
        levels.append(min(level, MAX_LEVEL))
    return levels


def _pair(pieces: List[_Piece]) -> Optional[List[ContentsEntry]]:
    lines = _join_wrapped(_lines(pieces))
    numbered = sum(1 for ln in lines if ln.page is not None)
    if numbered == 0:
        # A contents page without page numbers: a plain list of titles.
        if len(lines) < MIN_NUMBERED_ROWS:
            return None
        return [ContentsEntry(ln.title, None, level) for ln, level in zip(lines, _levels(lines), strict=True)]
    if numbered < MIN_NUMBERED_ROWS or numbered < MIN_NUMBERED_SHARE * len(lines):
        return None
    return [
        ContentsEntry(ln.title, ln.page, level,
                      group=ln.page is None and not _LEADING_NUMBER.match(ln.title))
        for ln, level in zip(lines, _levels(lines), strict=True)
    ]
