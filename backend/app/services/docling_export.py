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
from typing import Any, Callable, Dict, List, Optional, Tuple

from docling_core.types.doc import ContentLayer, DocItemLabel, DoclingDocument, GroupLabel

from app.services.side_by_side import TextIn, chart_tables, continue_table

_DROPPED = {DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER, DocItemLabel.PICTURE}
_PARAGRAPH = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.REFERENCE}
_TABLES = {DocItemLabel.TABLE, DocItemLabel.DOCUMENT_INDEX}

# A paragraph that stops mid-sentence at the bottom of a page, and its continuation.
_OPEN_END = re.compile(r"[A-Za-z,;-]$")
_LOWER_START = re.compile(r"^[a-z]")
_HYPHENATED = re.compile(r"[A-Za-z]-$")
_DIGITS = re.compile(r"\d+")
# A printed bullet sign at the start of a piece: it is a bulleted list item.
_BULLET_START = re.compile(r"^[•▪●◦‣∙]\s+")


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


def structured_markdown(doc: DoclingDocument, labels: Optional[Dict[str, DocItemLabel]] = None,
                        text_in: Optional[TextIn] = None, formula: Optional[Callable[[List[Any]], List[str]]] = None) -> str:
    """Returns the document as markdown, one blank line between blocks.

    ``labels`` maps an item's reference to a corrected label (see
    ``heading_check.label_fixes``); other items keep Docling's label. ``text_in(page, box)``
    gives the PDF's own text in a box (see ``side_by_side.chart_tables``). ``formula(items)`` gives the
    blocks for a run of consecutive equations Docling left without text (picture markers, see
    ``formula_images``; overlapping pieces of one equation become one picture).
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

    def add(block: str) -> None:
        nonlocal paragraph, chart_last
        chart_last = False
        flush_list()
        paragraph = None
        if block.strip():
            blocks.append(block)

    pending_formulas: List[Any] = []  # consecutive equations without text, written together

    def flush_formulas() -> None:
        if pending_formulas and formula:
            for block in formula(list(pending_formulas)):
                add(block)
        pending_formulas.clear()

    for item, _level in doc.iterate_items(included_content_layers=set(ContentLayer)):
        ref = getattr(item, "self_ref", "")
        if (formula and labels.get(ref, getattr(item, "label", None)) == DocItemLabel.FORMULA
                and not (getattr(item, "text", "") or "").strip()
                and not (getattr(item, "content_layer", None) == ContentLayer.FURNITURE and ref not in labels)):
            pending_formulas.append(item)
            continue
        flush_formulas()
        # Running headers and page numbers live outside the body ("furniture");
        # only those the heading check kept as real text come back in.
        if getattr(item, "content_layer", None) == ContentLayer.FURNITURE and ref not in labels:
            continue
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

        if label in _PARAGRAPH and _BULLET_START.match(text):
            label = DocItemLabel.LIST_ITEM  # Docling called a bulleted line plain text
        if label == DocItemLabel.LIST_ITEM:
            text = _BULLET_START.sub("", text)  # the reader draws its own bullet

        group = _inline_group(item, doc) if text and label != DocItemLabel.LIST_ITEM else None
        if label in _PARAGRAPH or group:
            if not text:
                continue
            first, last = (pages[0], pages[-1]) if pages else (None, None)
            if (
                paragraph is None and list_lines and list_tail is not None
                and _continues(list_lines[-1], list_tail[0], list_tail[1], text, first)
            ):
                list_lines[-1] = _join(list_lines[-1], text)  # a list item cut by the page break
                list_tail = (last, _fills_column(item, cols))
                continue
            if paragraph is not None and group and paragraph.group == group:
                paragraph.text = f"{paragraph.text} {text}"  # the next piece of the same paragraph
            elif paragraph is not None and paragraph.continues_with(text, first):
                paragraph.text = _join(paragraph.text, text)
                paragraph.group = group
            else:
                add(text)
                paragraph = _Paragraph(text, first, last, group, _fills_column(item, cols))
                continue
            paragraph.last_page = last if last is not None else paragraph.last_page
            paragraph.full = _fills_column(item, cols)
            blocks[-1] = paragraph.text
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
            add(f"```\n{text}\n```" if text else "")
        else:
            add(text)  # any other labelled text: keep the words as a plain paragraph

    flush_formulas()
    flush_list()
    md = "\n\n".join(blocks)
    if notes:
        md += "\n\n---\n\n**Notes**\n\n" + "\n".join(notes)
    return md
