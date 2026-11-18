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
from typing import Dict, List, Optional

from docling_core.types.doc import ContentLayer, DocItemLabel, DoclingDocument, GroupLabel

_DROPPED = {DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER, DocItemLabel.PICTURE}
_PARAGRAPH = {DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.REFERENCE}
_TABLES = {DocItemLabel.TABLE, DocItemLabel.DOCUMENT_INDEX}

# A paragraph that stops mid-sentence at the bottom of a page, and its continuation.
_OPEN_END = re.compile(r"[A-Za-z,;-]$")
_LOWER_START = re.compile(r"^[a-z]")
_HYPHENATED = re.compile(r"[A-Za-z]-$")
_DIGITS = re.compile(r"\d+")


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


class _Paragraph:
    def __init__(self, text: str, first_page: Optional[int], last_page: Optional[int], group: Optional[str]):
        self.text = text
        self.first_page = first_page
        self.last_page = last_page
        self.group = group  # inline group the paragraph's pieces come from

    def continues_with(self, text: str, first_page: Optional[int]) -> bool:
        return (
            self.last_page is not None
            and first_page is not None
            and self.last_page < first_page
            and bool(_OPEN_END.search(self.text))
            and bool(_LOWER_START.match(text))
        )


def structured_markdown(doc: DoclingDocument, labels: Optional[Dict[str, DocItemLabel]] = None) -> str:
    """Returns the document as markdown, one blank line between blocks.

    ``labels`` maps an item's reference to a corrected label (see
    ``heading_check.label_fixes``); other items keep Docling's label.
    """
    labels = labels or {}
    blocks: List[str] = []
    notes: List[str] = []
    paragraph: Optional[_Paragraph] = None  # the last block, while it is a paragraph that may continue
    list_lines: List[str] = []
    list_count = 0

    def flush_list() -> None:
        nonlocal list_lines, list_count
        if list_lines:
            blocks.append("\n".join(list_lines))
        list_lines, list_count = [], 0

    def add(block: str) -> None:
        nonlocal paragraph
        flush_list()
        paragraph = None
        if block.strip():
            blocks.append(block)

    for item, _level in doc.iterate_items(included_content_layers=set(ContentLayer)):
        ref = getattr(item, "self_ref", "")
        # Running headers and page numbers live outside the body ("furniture");
        # only those the heading check kept as real text come back in.
        if getattr(item, "content_layer", None) == ContentLayer.FURNITURE and ref not in labels:
            continue
        label = labels.get(ref, getattr(item, "label", None))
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

        group = _inline_group(item, doc) if text else None
        if label in _PARAGRAPH or group:
            if not text:
                continue
            first, last = (pages[0], pages[-1]) if pages else (None, None)
            if paragraph is not None and group and paragraph.group == group:
                paragraph.text = f"{paragraph.text} {text}"  # the next piece of the same paragraph
            elif paragraph is not None and paragraph.continues_with(text, first):
                paragraph.text = _join(paragraph.text, text)
                paragraph.group = group
            else:
                add(text)
                paragraph = _Paragraph(text, first, last, group)
                continue
            paragraph.last_page = last if last is not None else paragraph.last_page
            blocks[-1] = paragraph.text
            continue

        if label == DocItemLabel.LIST_ITEM:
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
            continue

        if label == DocItemLabel.TITLE:
            add(f"# {text}" if text else "")
        elif label == DocItemLabel.SECTION_HEADER:
            level = getattr(item, "level", None) or 1
            add("#" * min(6, level + 1) + " " + text if text else "")
        elif label in _TABLES:
            add(item.export_to_markdown(doc=doc).strip())
        elif label == DocItemLabel.CAPTION:
            add(f"*{text}*" if text else "")
        elif label == DocItemLabel.FORMULA:
            add(f"$${text}$$" if text else "")
        elif label == DocItemLabel.CODE:
            add(f"```\n{text}\n```" if text else "")
        else:
            add(text)  # any other labelled text: keep the words as a plain paragraph

    flush_list()
    md = "\n\n".join(blocks)
    if notes:
        md += "\n\n---\n\n**Notes**\n\n" + "\n".join(notes)
    return md
