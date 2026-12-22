"""Builds chapter markdown from Docling's structure labels.

``DoclingDocument.export_to_markdown()`` flattens the page: running headers and
page numbers land in the middle of the text, a paragraph that continues on the
next page becomes two paragraphs, and footnotes interrupt the story. Docling
already knows what each piece is (its ``label``), so this exporter walks the
items and writes each kind on purpose:

- page headers, page footers and pictures are dropped;
- a paragraph that continues on the next page is joined back together
  ("exam-" + "ple" -> "example");
- footnotes are collected into a Notes block at the end;
- headings, lists, tables, captions, formulas and code keep their markdown form.
"""
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from docling_core.types.doc import ContentLayer, CoordOrigin, DocItemLabel, DoclingDocument, GroupLabel

from app.services.side_by_side import TextIn, chart_tables, continue_table

_DROPPED = {DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER, DocItemLabel.PICTURE}
_PARAGRAPH = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.REFERENCE}
_CONTENTS_PLACEHOLDER = re.compile(r"^ECHOCONTENTSBLOCK\d+$")  # see contents_layout.rebuild_contents
_TABLES = {DocItemLabel.TABLE, DocItemLabel.DOCUMENT_INDEX}

# A paragraph that stops mid-sentence at the bottom of a page, and its continuation.
_OPEN_END = re.compile(r"[A-Za-z,;-]$")
_LOWER_START = re.compile(r"^[a-z]")
_HYPHENATED = re.compile(r"[A-Za-z]-$")
_DIGITS = re.compile(r"\d+")
# A printed bullet sign at the start of a piece: it is a bulleted list item.
# A line starting "# " (a hash and a space) is a code comment; written as a paragraph it would be a heading.
_COMMENT_LINE = re.compile(r"^#{1,6}\s")
_BULLET_START = re.compile(r"^[•▪●◦‣∙]\s+")


# A caption naming a figure ("Figure 2.1: State diagram.", "Fig. 3").
_FIGURE_CAPTION = re.compile(r"^(Figure|Fig\.?)\s*[0-9IVXLC]", re.IGNORECASE)
# The figure's labels sit at most this far (points) above its caption (a frame or axes may lie between).
FIGURE_GAP = 48.0
# Text ending like this is a sentence, never a figure's labels.
_SENTENCE_END = re.compile(r"[.!?:;\"\u201d]$")


def _bottom_left(item: Any, doc: DoclingDocument) -> Optional[Tuple[int, Any]]:
    provs = getattr(item, "prov", None) or []
    if not provs:
        return None
    prov = provs[0]
    page = doc.pages.get(prov.page_no)
    if page is None and prov.bbox.coord_origin != CoordOrigin.BOTTOMLEFT:
        return None
    return prov.page_no, prov.bbox.to_bottom_left_origin(page.size.height if page is not None else 0.0)


def _figure_bodies(ordered: List[Any], labels: Dict[str, DocItemLabel], doc: DoclingDocument) -> Set[str]:
    """Pieces that are a figure Docling did not see as a picture: right above a "Figure N" caption that
    has no picture, Docling read the figure's labels as code or text (Think Python's state diagrams on
    Windows). Shown as text they are a jumble; they are cut from the page as a picture instead."""
    bodies: Set[str] = set()
    body_labels = (DocItemLabel.CODE, DocItemLabel.TEXT, DocItemLabel.PARAGRAPH)
    previous = None  # the last piece of the body (not a page header or footer) before the current one
    for item in ordered:
        label = labels.get(getattr(item, "self_ref", ""), getattr(item, "label", None))
        if label in (DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER):
            continue
        text = (getattr(item, "text", "") or "").strip()
        if (label == DocItemLabel.CAPTION and _FIGURE_CAPTION.match(text) and previous is not None
                and not _inside_figure(item, doc)):
            prev_label = labels.get(getattr(previous, "self_ref", ""), getattr(previous, "label", None))
            cap, body = _bottom_left(item, doc), _bottom_left(previous, doc)
            prev_text = (getattr(previous, "text", "") or "").strip()
            sentence = prev_label != DocItemLabel.CODE and _SENTENCE_END.search(prev_text) is not None
            if (prev_label in body_labels and not sentence and not _inside_figure(previous, doc) and cap and body
                    and cap[0] == body[0] and 0 <= body[1].b - cap[1].t <= FIGURE_GAP
                    and body[1].l < cap[1].r and body[1].r > cap[1].l):
                bodies.add(previous.self_ref)
        previous = item
    return bodies


def _pages(item) -> List[int]:
    return [p.page_no for p in (getattr(item, "prov", None) or [])]


def _inline_group(item, doc: DoclingDocument) -> Optional[str]:
    """The reference of the inline group holding ``item``, if any.

    Docling splits a paragraph with bold, italic or linked words into pieces
    inside an inline group; the pieces belong to one paragraph.
    """
    parent = getattr(item, "parent", None)
    if parent is None:
        return None
    try:
        group = parent.resolve(doc)
    except Exception:
        return None
    return parent.cref if getattr(group, "label", None) == GroupLabel.INLINE else None


def _join(first: str, second: str) -> str:
    if _HYPHENATED.search(first):
        return first[:-1] + second
    return first + " " + second


# A line ending this close to the column's right edge (share of the column
# width) is a full line: the paragraph did not end there.
FULL_LINE_SLACK = 0.1
_BODY = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.LIST_ITEM}


def _columns(doc: DoclingDocument) -> Dict[int, Tuple[float, float]]:
    """Page -> (left, right) edge of its text column, from the body items' boxes."""
    cols: Dict[int, Tuple[float, float]] = {}
    for item, _ in doc.iterate_items():
        if getattr(item, "label", None) not in _BODY:
            continue
        for prov in getattr(item, "prov", None) or []:
            left, right = cols.get(prov.page_no, (prov.bbox.l, prov.bbox.r))
            cols[prov.page_no] = (min(left, prov.bbox.l), max(right, prov.bbox.r))
    return cols


def _fills_column(item, cols: Dict[int, Tuple[float, float]]) -> bool:
    """Whether the item's last piece reaches the right edge of the text column."""
    provs = getattr(item, "prov", None) or []
    if not provs or provs[-1].page_no not in cols:
        return False
    left, right = cols[provs[-1].page_no]
    return provs[-1].bbox.r >= right - FULL_LINE_SLACK * (right - left)


def _continues(text: str, last_page: Optional[int], full: bool, next_text: str, next_page: Optional[int]) -> bool:
    """Whether ``next_text`` on a later page carries on the sentence ``text`` left open.

    It does when ``text`` stops without closing punctuation and the next piece
    starts in lower case, or when ``text`` fills the column to the right edge
    (a paragraph that ends there leaves its last line short), whatever case the
    next piece starts with ("...his own Love" / "Letter. Sometimes...").
    """
    return (
        last_page is not None
        and next_page is not None
        and last_page < next_page
        and bool(_OPEN_END.search(text))
        and (full or bool(_LOWER_START.match(next_text)))
    )


class _Paragraph:
    def __init__(self, text: str, first_page: Optional[int], last_page: Optional[int], group: Optional[str], full: bool):
        self.text = text
        self.first_page = first_page
        self.last_page = last_page
        self.group = group  # inline group the paragraph's pieces come from
        self.full = full  # its last line reaches the right edge of the column

    def continues_with(self, text: str, first_page: Optional[int]) -> bool:
        return _continues(self.text, self.last_page, self.full, text, first_page)


def _inside_figure(item: Any, doc: DoclingDocument) -> bool:
    """Whether a picture or table holds the item (directly or through groups)."""
    parent = getattr(item, "parent", None)
    for _ in range(20):  # nesting is shallow; a bound guards against odd documents
        if parent is None:
            return False
        try:
            node = parent.resolve(doc)
        except Exception:
            return False
        if getattr(node, "label", None) in (DocItemLabel.PICTURE, DocItemLabel.TABLE):
            return True
        parent = getattr(node, "parent", None)
    return False


_FURNITURE = {DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER}
_HEADINGS = {DocItemLabel.SECTION_HEADER, DocItemLabel.TITLE}


def _page_box(item: Any, heights: Optional[Dict[int, float]] = None) -> Optional[Tuple[int, float, float]]:
    """(page, top, bottom) of an item's first box, measured down from the top of the page (a smaller number is
    higher on the page), whichever corner Docling measured it from; None without a box. With the page heights,
    boxes measured from the bottom are turned round properly, so they compare with boxes measured from the top
    (the contents step writes those: Mars p120, a caption under a table was taken for a heading above it)."""
    prov = getattr(item, "prov", None)
    if not prov:
        return None
    box = prov[0].bbox
    if box.coord_origin == CoordOrigin.BOTTOMLEFT:
        height = (heights or {}).get(prov[0].page_no)
        if height:
            return prov[0].page_no, height - box.t, height - box.b
        return prov[0].page_no, -box.t, -box.b
    return prov[0].page_no, box.t, box.b


def _page_top_headings_first(items: List[Any], labels: Dict[str, DocItemLabel],
                             heights: Optional[Dict[int, float]] = None) -> List[Any]:
    """Docling sometimes lists a heading printed at the very top of a page after that page's text (a chapter
    title above its "Summary"); the chapter cut then dropped everything listed before it. Such a heading (wholly
    above every other piece of the page, running headers aside) goes back to the start of its page."""
    def label(it: Any) -> Any:
        return labels.get(getattr(it, "self_ref", ""), getattr(it, "label", None))

    boxes = {id(it): _page_box(it, heights) for it in items}
    by_page: Dict[int, List[Any]] = {}
    for it in items:
        box = boxes[id(it)]
        if box is not None and label(it) not in _FURNITURE:
            by_page.setdefault(box[0], []).append(it)
    moved: Dict[int, List[Any]] = {}
    for page, page_items in by_page.items():
        for pos, it in enumerate(page_items):
            if pos == 0 or label(it) not in _HEADINGS:
                continue
            bottom = boxes[id(it)][2]
            if all(bottom <= boxes[id(other)][1] for other in page_items if other is not it):
                moved.setdefault(page, []).append(it)
    if not moved:
        return items
    out: List[Any] = []
    lifted = {id(it) for heads in moved.values() for it in heads}
    started = set()
    for it in items:
        if id(it) in lifted:
            continue
        box = boxes[id(it)]
        page = box[0] if box is not None and label(it) not in _FURNITURE else None
        if page in moved and page not in started:
            started.add(page)
            out.extend(moved[page])
        out.append(it)
    return out


def _printed_code(item: Any, text: str, code_in: Optional[Callable[[int, Any], Optional[str]]]) -> str:
    """A code sample's lines and indentation as printed. Docling joins its lines with spaces; the PDF's
    letters still sit on their lines. Used only when the page holds the very same characters (spaces
    aside), so a wrong box or a scan keeps Docling's text."""
    provs = getattr(item, "prov", None) or []
    if code_in is None or not text or len(provs) != 1:
        return text
    bbox = provs[0].bbox
    try:
        printed = code_in(provs[0].page_no, (bbox.l, bbox.t, bbox.r, bbox.b))
    except Exception:  # an unreadable page: Docling's text
        return text
    if not printed or "".join(printed.split()) != "".join(text.split()):
        return text
    return printed


class _BoxItem:
    """A part of a page to cut as a picture (a table Docling took into a paragraph): what the picture
    cutter reads from a Docling item."""

    def __init__(self, page: int, box: Tuple[float, float, float, float],
                 walls: Sequence[Tuple[float, float, float, float]] = ()):
        from docling_core.types.doc import BoundingBox

        def bbox(b: Tuple[float, float, float, float]) -> Any:
            return BoundingBox(l=b[0], t=b[1], r=b[2], b=b[3], coord_origin=CoordOrigin.BOTTOMLEFT)

        prov = type("Prov", (), {})()
        prov.page_no = page
        prov.bbox = bbox(box)
        self.prov = [prov]
        self.walls = [bbox(w) for w in walls]  # the paragraph's lines next to it: the picture never grows into them
        self.orig = ""
        self.label = DocItemLabel.TABLE


_WORD = re.compile(r"[^\W_]+")


def _words(text: str) -> List[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _find(words: List[str], seq: List[str], start: int = 0) -> int:
    """Where ``seq`` starts in ``words`` (at or after ``start``), or -1."""
    for k in range(start, len(words) - len(seq) + 1):
        if words[k:k + len(seq)] == seq:
            return k
    return -1


def _table_columns(item: Any) -> Optional[List[Tuple[float, float]]]:
    """(left, right) of each column of a table Docling recognised, from its cells' boxes; None if unknown."""
    cells = getattr(getattr(item, "data", None), "table_cells", None) or []
    columns: Dict[int, Tuple[float, float]] = {}
    for cell in cells:
        box = getattr(cell, "bbox", None)
        if box is None or getattr(cell, "col_span", 1) != 1:
            continue
        k = cell.start_col_offset_idx
        left, right = columns.get(k, (box.l, box.r))
        columns[k] = (min(left, box.l), max(right, box.r))
    return [columns[k] for k in sorted(columns)] if len(columns) >= 2 else None


def _neighbour(ordered: List[Any], position: int, step: int) -> Optional[Any]:
    """The table Docling recognised right before (``step`` -1) or after (1) the item at ``position``, past
    page headers and numbers; None when the neighbour is not a table."""
    k = position + step
    while 0 <= k < len(ordered) and getattr(ordered[k], "content_layer", None) == ContentLayer.FURNITURE:
        k += step
    if 0 <= k < len(ordered) and getattr(ordered[k], "label", None) == DocItemLabel.TABLE:
        return ordered[k]
    return None


def _lineless_tables(item: Any, text: str, doc: DoclingDocument, lines_in: Callable[[int, Any], List[Any]],
                     above: Optional[Any] = None, below: Optional[Any] = None) -> Optional[List[Tuple[str, Any]]]:
    """The paragraph cut into ``("text", words)`` and ``("block", Block)`` parts when it holds tables
    printed without lines, or rows left out of the table Docling recognised just ``above`` / ``below`` it
    (see ``lineless_tables``). None when there is none, or when Docling's words can't be matched to the
    page's (the paragraph is then written as it is). Each block gets ``page``: the item's Docling page."""
    from app.services.lineless_tables import find_blocks

    provs = getattr(item, "prov", None) or []
    if len(provs) != 1:
        return None
    prov = provs[0]
    page = doc.pages.get(prov.page_no)

    def columns(table: Any) -> Optional[List[Tuple[float, float]]]:
        tprovs = getattr(table, "prov", None) or [] if table is not None else []
        return _table_columns(table) if tprovs and any(p.page_no == prov.page_no for p in tprovs) else None

    try:
        box = prov.bbox.to_bottom_left_origin(page.size.height) if page is not None else prov.bbox
        lines = lines_in(prov.page_no, (box.l, box.t, box.r, box.b))
    except Exception:
        return None
    blocks = find_blocks(lines, columns(above), columns(below)) if lines else []
    if not blocks:
        return None
    # Cut Docling's own text around each block: after the last words printed before it and before the
    # first words printed after it.
    words = text.split()
    index = [k for k, w in enumerate(words) for _ in _words(w)]  # word position of each plain word
    plain = [x for w in words for x in _words(w)]
    parts: List[Tuple[str, Any]] = []
    at = 0  # next word of Docling's text not yet written
    for block in blocks:
        before = [x for line in lines[:block.first] for r in line.runs for x in _words(r[2])]
        after = [x for line in lines[block.last + 1:] for r in line.runs for x in _words(r[2])]
        cut_a = at
        if before:
            tail = before[-3:]
            start = next((m for m, i in enumerate(index) if i >= at), len(plain))
            k = _find(plain, tail, max(0, start - len(tail)))
            if k < 0:
                return None
            cut_a = max(at, index[k + len(tail) - 1] + 1)
        cut_b = len(words)
        if after:
            head = after[:3]
            k = _find(plain, head, next((m for m, i in enumerate(index) if i >= cut_a), len(plain)))
            if k < 0:
                return None
            cut_b = index[k]
        if cut_a > at:
            parts.append(("text", " ".join(words[at:cut_a])))
        block.page = prov.page_no
        block.walls = [(min(r[0] for r in line.runs), line.top, max(r[1] for r in line.runs), line.bottom)
                       for line in (lines[block.first - 1:block.first] + lines[block.last + 1:block.last + 2])
                       if line.runs]
        parts.append(("block", block))
        at = cut_b
    if at < len(words):
        parts.append(("text", " ".join(words[at:])))
    return parts


def structured_markdown(doc: DoclingDocument, labels: Optional[Dict[str, DocItemLabel]] = None,
                        text_in: Optional[TextIn] = None, formula: Optional[Callable[..., List[str]]] = None,
                        code_in: Optional[Callable[[int, Any], Optional[str]]] = None,
                        lines_in: Optional[Callable[[int, Any], List[Any]]] = None) -> str:
    """Returns the document as markdown, one blank line between blocks.

    ``labels`` maps an item's reference to a corrected label (see
    ``heading_check.label_fixes``); other items keep Docling's label. ``text_in(page, box)``
    gives the PDF's own text in a box (see ``side_by_side.chart_tables``). ``formula(items)`` gives the
    blocks for a run of consecutive equations Docling left without text, and ``formula(items, kind)`` those
    for pictures and tables (``kind`` "picture" / "table"): picture markers cut from the page, see
    ``formula_images``. With it, Docling's tables are shown as pictures, not rebuilt as text (user,
    2026-12-02). Text Docling finds inside a picture or table is never written: the picture shows it.
    """
    labels = labels or {}
    cols = _columns(doc)
    charts, chart_members = chart_tables(doc, lambda it: labels.get(getattr(it, "self_ref", ""), getattr(it, "label", None)),
                                         text_in)
    # The last list item, while a page break may still cut it: (page, fills the column).
    list_tail: Optional[Tuple[Optional[int], bool]] = None
    blocks: List[str] = []
    notes: List[str] = []
    paragraph: Optional[_Paragraph] = None  # the last block, while it is a paragraph that may continue
    list_lines: List[str] = []
    list_count = 0

    def flush_list() -> None:
        nonlocal list_lines, list_count, list_tail
        list_tail = None
        if list_lines:
            blocks.append("\n".join(list_lines))
        list_lines, list_count = [], 0

    chart_last = False  # the last block written is a chart table
    chart_page: Optional[int] = None  # the page of the last chart written

    comment_code = False  # the last block is a code comment read as text: the code right after joins it

    def add(block: str) -> None:
        nonlocal paragraph, chart_last, comment_code
        chart_last = False
        comment_code = False
        flush_list()
        paragraph = None
        if block.strip():
            blocks.append(block)

    pending: List[Any] = []  # consecutive equations without text (or pictures, or tables), written together
    pending_kind = ""
    chart_picture = False  # the chart being walked through is shown as a picture

    def flush_formulas() -> None:
        nonlocal pending_kind
        if pending and formula:
            made = formula(list(pending)) if pending_kind == "formula" else formula(list(pending), kind=pending_kind)
            if not made and pending_kind != "formula":
                made = _as_text(pending, pending_kind)  # the page could not be cut: keep the words, as before
            for block in made:
                add(block)
        pending.clear()
        pending_kind = ""

    def _as_text(items: List[Any], kind: str) -> List[str]:
        out: List[str] = []
        for it in items:
            it_ref = getattr(it, "self_ref", "")
            if kind == "chart":
                if isinstance(charts.get(it_ref), str):
                    out.append(charts[it_ref])
            elif kind in ("table", "contents") and getattr(it, "label", None) in _TABLES:
                out.append(it.export_to_markdown(doc=doc).strip())
            elif kind == "contents":
                out.append((getattr(it, "text", "") or "").strip())  # the placeholder: swapped for the grid later
        return [o for o in out if o]

    def queue(item: Any, kind: str) -> None:
        nonlocal pending_kind
        if pending_kind != kind:
            flush_formulas()
        pending_kind = kind
        pending.append(item)

    def write_paragraph(item: Any, text: str, pages: List[int], group: Any) -> None:
        nonlocal paragraph, list_tail
        first, last = (pages[0], pages[-1]) if pages else (None, None)
        if (
            paragraph is None and list_lines and list_tail is not None
            and _continues(list_lines[-1], list_tail[0], list_tail[1], text, first)
        ):
            list_lines[-1] = _join(list_lines[-1], text)  # a list item cut by the page break
            list_tail = (last, _fills_column(item, cols))
            return
        if paragraph is not None and group and paragraph.group == group:
            paragraph.text = f"{paragraph.text} {text}"  # the next piece of the same paragraph
        elif paragraph is not None and paragraph.continues_with(text, first):
            paragraph.text = _join(paragraph.text, text)
            paragraph.group = group
        else:
            add(text)
            paragraph = _Paragraph(text, first, last, group, _fills_column(item, cols))
            return
        paragraph.last_page = last if last is not None else paragraph.last_page
        paragraph.full = _fills_column(item, cols)
        blocks[-1] = paragraph.text

    walk = [item for item, _ in doc.iterate_items(included_content_layers=set(ContentLayer), traverse_pictures=True)]
    heights = {no: page.size.height for no, page in (doc.pages or {}).items() if page.size}
    ordered = list(_page_top_headings_first(walk, labels, heights))
    figure_bodies = _figure_bodies(ordered, labels, doc) if formula else set()
    for position, item in enumerate(ordered):
        ref = getattr(item, "self_ref", "")
        item_label = labels.get(ref, getattr(item, "label", None))
        if item_label != DocItemLabel.CAPTION and _inside_figure(item, doc):
            continue  # a label or cell inside a picture or table: the picture shows it
        furniture = getattr(item, "content_layer", None) == ContentLayer.FURNITURE and ref not in labels
        if formula and not furniture and item_label == DocItemLabel.FORMULA and not (getattr(item, "text", "") or "").strip():
            queue(item, "formula")
            continue
        if formula and not furniture and (item_label == DocItemLabel.PICTURE or ref in figure_bodies):
            queue(item, "picture")
            continue
        if formula and not furniture and item_label == DocItemLabel.TABLE and ref not in chart_members:
            queue(item, "table")
            continue
        if formula and not furniture and (item_label == DocItemLabel.DOCUMENT_INDEX
                                          or _CONTENTS_PLACEHOLDER.match((getattr(item, "text", "") or "").strip())):
            queue(item, "contents")  # a contents page (rebuilt or not) shown as printed
            continue
        if formula and ref in chart_members:
            if ref in charts:
                chart_picture = not isinstance(charts[ref], list)  # a two-column list stays text
            if chart_picture:
                queue(item, "chart")
                continue
        # Running headers and page numbers live outside the body ("furniture"); only those the heading
        # check kept as real text come back in. Skipped before the pictures waiting to be cut are
        # written, so a chart going on over a page break stays one run (one picture per page).
        if furniture:
            continue
        flush_formulas()
        label = labels.get(ref, getattr(item, "label", None))
        if ref in chart_members:
            if isinstance(charts.get(ref), list):
                paragraph = None
                chart_last = False
                list_lines.extend(charts[ref])  # a list printed in two columns
            elif ref in charts:
                # A chart running on from the previous page (nothing written in
                # between) continues the table above; otherwise it starts a new one.
                joined = continue_table(blocks[-1], charts[ref]) if chart_last and blocks else None
                if joined:
                    blocks[-1] = joined
                else:
                    add(charts[ref])
                chart_last = True
                chart_page = (_pages(item) or [None])[-1]
            continue
        # Running headers, page numbers and footnotes sit between a page's last
        # paragraph and the next page's first one; they must not stop the join.
        if label in _DROPPED:
            continue
        if label == DocItemLabel.FOOTNOTE:
            text = (getattr(item, "text", "") or "").strip()
            if text:
                notes.append(f"- {text}")
            continue

        text = (getattr(item, "text", "") or "").strip()
        pages = _pages(item)

        if label in _PARAGRAPH and _COMMENT_LINE.match(text):
            label = DocItemLabel.CODE  # "# inside class Hand:": a code comment; written as text it is a heading
        if label in _PARAGRAPH and _BULLET_START.match(text):
            label = DocItemLabel.LIST_ITEM  # Docling called a bulleted line plain text
        if label == DocItemLabel.LIST_ITEM:
            text = _BULLET_START.sub("", text)  # the reader draws its own bullet

        group = _inline_group(item, doc) if text and label != DocItemLabel.LIST_ITEM else None
        if label in _PARAGRAPH or group:
            if not text:
                continue
            parts = (_lineless_tables(item, text, doc, lines_in, _neighbour(ordered, position, -1),
                                      _neighbour(ordered, position, 1))
                     if label in _PARAGRAPH and lines_in is not None and formula is not None and not group else None)
            if parts is None:
                write_paragraph(item, text, pages, group)
                continue
            for n, (kind, part) in enumerate(parts):
                if kind == "text":
                    write_paragraph(item, part, pages[:1] if n == 0 else pages[-1:], None)
                    continue
                paragraph = None
                made = formula([_BoxItem(part.page, part.box, part.walls)], kind="table") if part.kind == "picture" else []
                for made_block in made or part.rows:  # a page that can't be cut keeps its words, row by row
                    add(made_block)
            continue

        if label == DocItemLabel.LIST_ITEM:
            chart_last = False
            if paragraph is not None:
                paragraph = None
            if not text:
                continue
            list_count += 1
            if getattr(item, "enumerated", False):
                digits = _DIGITS.search(getattr(item, "marker", "") or "")
                number = digits.group(0) if digits else str(list_count)
                list_lines.append(f"{number}. {text}")
            else:
                list_lines.append(f"- {text}")
            list_tail = (pages[-1] if pages else None, _fills_column(item, cols))
            continue

        if label == DocItemLabel.TITLE:
            add(f"# {text}" if text else "")
        elif label == DocItemLabel.SECTION_HEADER:
            level = getattr(item, "level", None) or 1
            add("#" * min(6, level + 1) + " " + text if text else "")
        elif label in _TABLES:
            table = item.export_to_markdown(doc=doc).strip()
            # A chart running on to the next page, where Docling recognised the rest as a table.
            pages = _pages(item)
            next_page = chart_page is not None and bool(pages) and pages[0] == chart_page + 1
            joined = continue_table(blocks[-1], table) if chart_last and blocks and next_page and label == DocItemLabel.TABLE else None
            if joined:
                blocks[-1] = joined
            else:
                add(table)
        elif label == DocItemLabel.CAPTION:
            add(f"*{text}*" if text else "")
        elif label == DocItemLabel.FORMULA:
            add(f"$${text}$$" if text else "")
        elif label == DocItemLabel.CODE:
            text = _printed_code(item, text, code_in)
            if comment_code and text and blocks:
                blocks[-1] = blocks[-1].removesuffix("\n```") + f"\n{text}\n```"  # the code under its comment
                comment_code = False
            else:
                add(f"```\n{text}\n```" if text else "")
                comment_code = bool(text) and _COMMENT_LINE.match(text) is not None and "\n" not in text
        else:
            add(text)  # any other labelled text: keep the words as a plain paragraph

    flush_formulas()
    flush_list()
    md = "\n\n".join(blocks)
    if notes:
        md += "\n\n---\n\n**Notes**\n\n" + "\n".join(notes)
    return md
