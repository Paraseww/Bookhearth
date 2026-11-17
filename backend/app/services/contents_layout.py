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
    <!-- /echo:contents -->

The reader draws it as a two-column grid. Narration drops the ``{{...}}`` tags,
so only the titles are read out. When the pairing is unclear the block is left
exactly as Docling made it.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from docling_core.types.doc import CoordOrigin, DocItemLabel, DoclingDocument

CONTENTS_START = "<!-- echo:contents -->"
CONTENTS_END = "<!-- /echo:contents -->"

# At least this share of the rows must get a page number, or the block is left alone.
MIN_NUMBERED_SHARE = 0.6
MIN_NUMBERED_ROWS = 2
# Extra room (points) around the contents box when collecting loose pieces.
SIDE_MARGIN = 24.0
EDGE_MARGIN = 4.0

_LOOSE_LABELS = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.LIST_ITEM}
_NUMBER = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})$")
# A title followed by a leader (dots, underscores, or a wide gap) and then a page number.
_TRAILING_NUMBER = re.compile(
    r"^(?P<title>.*?\S)\s*(?:[._·…\-–—](?:\s*[._·…\-–—]){2,}\s*|\s{3,})"
    r"(?P<num>\d{1,4}|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})\s*$"
)
_LEADER_TAIL = re.compile(r"[\s._·…\-–—]{2,}$")
_ENTRY_LINE = re.compile(r"^- (?P<title>.*?) \{\{(?:page:(?P<page>[^}]*)|group)\}\}$")
_SOFT = str.maketrans({"\xa0": " ", " ": " ", " ": " ", "\xad": "", "​": ""})


@dataclass(frozen=True)
class ContentsEntry:
    title: str
    page: Optional[str]  # None for a group heading such as "Part One"


@dataclass
class _Piece:
    text: str
    left: float
    top: float
    bottom: float

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


# ---------------------------------------------------------------------------
# Markdown format
# ---------------------------------------------------------------------------
def contents_markdown(entries: List[ContentsEntry]) -> str:
    lines = [CONTENTS_START]
    for e in entries:
        tag = "{{group}}" if e.page is None else f"{{{{page:{e.page}}}}}"
        lines.append(f"- {e.title} {tag}")
    lines.append(CONTENTS_END)
    return "\n".join(lines)


def parse_contents_markdown(md: str) -> List[ContentsEntry]:
    """Entries of every contents block in ``md``, in order (used by tests and tools)."""
    entries: List[ContentsEntry] = []
    inside = False
    for line in md.split("\n"):
        line = line.strip()
        if line == CONTENTS_START:
            inside = True
        elif line == CONTENTS_END:
            inside = False
        elif inside:
            m = _ENTRY_LINE.match(line)
            if m:
                entries.append(ContentsEntry(m.group("title"), m.group("page")))
    return entries


_BLOCK = re.compile(re.escape(CONTENTS_START) + r".*?" + re.escape(CONTENTS_END), re.S)


def contents_only(md: str) -> Optional[str]:
    """Just the rebuilt contents block(s) under one "Contents" heading, or None if there are none.

    Used for front-matter sections: the cover, scanner credits and repeated titles
    around a contents page add nothing to read or listen to.
    """
    blocks = _BLOCK.findall(md)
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
        doc.insert_text(sibling=item, label=DocItemLabel.TEXT, text=marker, after=True)
        doc.delete_items(node_items=[item, *consumed])
        blocks[marker] = contents_markdown(entries)
    return blocks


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
            left, top, _, bottom = _top_left(cell.bbox, height)
            pieces.append(_Piece(cell.text, left, top, bottom))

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
            pieces.append(_Piece(item.text, left, top, bottom))
            consumed.append(item)

    entries = _pair(pieces)
    if entries is None:
        return None
    return entries, consumed


def _clean(text: str) -> str:
    text = text.translate(_SOFT)
    text = re.sub(r"[-‐‑]{2,}", "-", text)
    return re.sub(r"\s+", " ", text).strip()


def _pair(pieces: List[_Piece]) -> Optional[List[ContentsEntry]]:
    # Group pieces into lines by vertical position.
    rows: List[List[_Piece]] = []
    for p in sorted(pieces, key=lambda p: (p.middle, p.left)):
        if rows and min(q.top for q in rows[-1]) <= p.middle <= max(q.bottom for q in rows[-1]):
            rows[-1].append(p)
        else:
            rows.append([p])

    raw: List[Tuple[str, Optional[str]]] = []
    for row in rows:
        row.sort(key=lambda p: p.left)
        texts = [p.text.translate(_SOFT).strip() for p in row]
        numbers = [t for t in texts if _NUMBER.match(t)]
        # A number piece counts as the page only when it sits to the right of some title text.
        page = None
        if numbers and len(numbers) < len(texts):
            page = numbers[-1]
            texts.remove(page)
        title = " ".join(t for t in texts if t)
        if page is None:
            m = _TRAILING_NUMBER.match(title)
            if m:
                title, page = m.group("title"), m.group("num")
        title = _clean(_LEADER_TAIL.sub("", title))
        if title:
            raw.append((title, page))

    # Join a title that wrapped onto the next line (the number sits on the last line).
    merged: List[Tuple[str, Optional[str]]] = []
    for title, page in raw:
        if merged and merged[-1][1] is None and title[:1].islower():
            merged[-1] = (f"{merged[-1][0]} {title}", page)
        else:
            merged.append((title, page))

    numbered = sum(1 for _, page in merged if page is not None)
    if numbered < MIN_NUMBERED_ROWS or numbered < MIN_NUMBERED_SHARE * len(merged):
        return None
    return [ContentsEntry(title, page) for title, page in merged]
