"""Turns an EPUB's web page into Echo markdown.

The reader shows no inline emphasis, so no `*` marks are written: inline tags
become plain words. Footnotes are moved to the same Notes block the PDF export
writes. BeautifulSoup's lenient "lxml" parser copes with HTML, XHTML and any
encoding.
"""
import posixpath
import re
import warnings
from typing import Callable, List, Optional
from urllib.parse import quote, unquote

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from bs4.element import NavigableString, PreformattedString, Tag

Matcher = Callable[[Tag], bool]

BREAK = "\x00"
DROPPED = {"img", "svg", "script", "style", "head", "title", "noscript", "audio", "video", "canvas", "object"}
BLOCKS = {
    "p", "div", "section", "article", "aside", "blockquote", "main", "header", "footer", "figure",
    "figcaption", "pre", "address", "dl", "dt", "dd", "details", "summary", "fieldset", "form",
    "body", "html", "nav", "caption", "center", "hgroup", "menu", "dir", "legend", "search", "li",
}
HEADING_PREFIX = {"h1": "## ", "h2": "## ", "h3": "### ", "h4": "### ", "h5": "### ", "h6": "### "}
NOTE_TYPES = {"footnote", "endnote", "doc-footnote", "doc-endnote"}
PAGEBREAKS = {"pagebreak", "doc-pagebreak"}
NOTES_HEADER = "\n\n---\n\n**Notes**\n\n"


class _Stop(Exception):
    pass


def _tokens(tag: Tag) -> set:
    found = set()
    for key in ("epub:type", "role"):
        value = tag.get(key)
        if isinstance(value, list):
            value = " ".join(value)
        found.update((value or "").split())
    return found


def _tidy(text: str) -> str:
    """One line per `br`; whitespace (including &nbsp;) collapsed."""
    lines = (re.sub(r"\s+", " ", part.replace("­", "")).strip() for part in text.split(BREAK))
    return "\n".join(line for line in lines if line)


def _hit(tag: Tag, matcher: Matcher, whole: bool) -> bool:
    if matcher(tag):
        return True
    return whole and any(matcher(d) for d in tag.find_all(True))


def _has_block_child(tag: Tag) -> bool:
    return any(
        isinstance(c, Tag) and (c.name in BLOCKS or c.name in HEADING_PREFIX or c.name in ("ul", "ol", "table"))
        for c in tag.children
    )


def _is_dropped(tag: Tag) -> bool:
    return tag.name in DROPPED or bool(_tokens(tag) & PAGEBREAKS)


def _is_note(tag: Tag) -> bool:
    return bool(_tokens(tag) & NOTE_TYPES)


IMAGE_MARK = "<!-- echo:epubimage {} -->"  # a picture by its zip member name (quoted); see epub_ingest.write_texts
IMAGE_MARK_RE = re.compile(r"<!-- echo:epubimage (\S+) -->")


def _picture_name(base: str, src: str) -> Optional[str]:
    """The zip member a picture's ``src`` points at, from the page ``base``; None for outside links."""
    src = (src or "").strip()
    if not src or "://" in src or src.startswith(("data:", "/", "#")):
        return None
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(src.split("#", 1)[0])))
    return None if name.startswith("..") else name


def _stands_alone(img: Tag) -> bool:
    """A picture with no words around it in its block (or in a figure): a figure, not an icon in a sentence."""
    for parent in img.parents:
        if parent.name == "figure":
            return True
        if parent.name in BLOCKS or parent.name in ("body", "li", "td", "th"):
            return not _text(parent, " ").strip()
    return True


class _Converter:
    def __init__(self, start: Optional[Matcher], stop: Optional[Matcher], base: Optional[str] = None):
        self.start = start
        self.stop = stop
        self.base = base  # the page's zip name: pictures are kept (as placeholders) only when it is known
        self.started = start is None
        self.blocks: List[str] = []
        self.notes: List[str] = []
        self.buf: List[str] = []

    # --- output -------------------------------------------------------
    def flush(self) -> None:
        text = _tidy("".join(self.buf))
        self.buf = []
        if text and self.started:
            self.blocks.append(text)

    def emit(self, block: str) -> None:
        if block and self.started:
            self.blocks.append(block)

    # --- walking ------------------------------------------------------
    def walk(self, tag: Tag) -> None:
        for child in list(tag.children):
            if isinstance(child, Tag):
                self.tag(child)
            elif isinstance(child, NavigableString) and not isinstance(child, PreformattedString):
                if self.started:
                    self.buf.append(str(child))

    def tag(self, tag: Tag) -> None:
        # Tags written out whole (headings, lists, tables, notes) are never walked into,
        # so an anchor anywhere inside them counts as the tag itself.
        whole = _is_whole(tag)
        if self.start is not None and not self.started and _hit(tag, self.start, whole):
            self.buf = []
            self.started = True
        elif self.started and self.stop is not None and _hit(tag, self.stop, whole):
            self.flush()
            raise _Stop()
        if tag.name == "img" and self.base is not None:
            name = _picture_name(self.base, tag.get("src", ""))
            if name and _stands_alone(tag):
                self.flush()
                self.emit(IMAGE_MARK.format(quote(name)))
            return
        if _is_dropped(tag):
            return
        name = tag.name
        if name == "br":
            self.buf.append(BREAK)
        elif _is_note(tag):
            self.flush()
            note = _tidy(_text(tag, " "))
            if note and self.started:
                self.notes.append(note.replace("\n", " "))
        elif name in HEADING_PREFIX:
            self.flush()
            text = _tidy(_text(tag, " ")).replace("\n", " ")
            self.emit(HEADING_PREFIX[name] + text if text else "")
        elif name in ("ul", "ol"):
            self.flush()
            self.emit("\n".join(self.list_lines(tag, 0)))
        elif name == "table":
            self.flush()
            self.emit(self.table(tag))
        elif name == "hr":
            self.flush()
        elif name in BLOCKS or _has_block_child(tag):
            self.flush()
            self.walk(tag)
            self.flush()
        else:
            self.walk(tag)  # inline: plain words

    # --- lists --------------------------------------------------------
    def list_lines(self, tag: Tag, depth: int) -> List[str]:
        lines: List[str] = []
        number = 0
        for child in tag.children:
            if isinstance(child, Tag):
                if _is_dropped(child):
                    continue
                if child.name in ("ul", "ol"):  # list directly inside a list
                    lines.extend(self.list_lines(child, depth + 1))
                    continue
                if child.name == "li":
                    number += 1
                    lines.extend(self.item_lines(child, tag.name == "ol", number, depth))
                    continue
            text = _tidy(_text(child, " ")).replace("\n", " ")
            if text:
                number += 1
                lines.append(self.bullet(tag.name == "ol", number, depth) + text)
        return lines

    @staticmethod
    def bullet(ordered: bool, number: int, depth: int) -> str:
        return "  " * depth + (f"{number}. " if ordered else "- ")

    def item_lines(self, li: Tag, ordered: bool, number: int, depth: int) -> List[str]:
        if _is_note(li):
            note = _tidy(_text(li, " ")).replace("\n", " ")
            if note and self.started:
                self.notes.append(note)
            return []
        parts: List[str] = []
        nested: List[str] = []
        for child in li.children:
            if isinstance(child, Tag) and child.name in ("ul", "ol") and not _is_dropped(child):
                nested.extend(self.list_lines(child, depth + 1))
            else:
                parts.append(_text(child, " "))
        text = _tidy("".join(parts)).replace("\n", " ")
        head = [self.bullet(ordered, number, depth) + text] if text else []
        return head + nested

    # --- tables -------------------------------------------------------
    def table(self, table: Tag) -> str:
        rows = []
        for row in table.find_all("tr"):
            if row.find_parent("table") is not table:
                continue  # a row of a table nested inside a cell
            cells = [
                _tidy(_text(cell, " ")).replace("\n", " ").replace("|", "/") or "-"
                for cell in row.find_all(["th", "td"])
                if cell.find_parent("tr") is row
            ]
            if cells:
                rows.append(cells)
        if not rows or all(cell == "-" for row in rows for cell in row):
            return ""
        width = max(len(row) for row in rows)
        rows = [row + ["-"] * (width - len(row)) for row in rows]
        lines = ["| " + " | ".join(row) + " |" for row in rows]
        lines.insert(1, "| " + " | ".join(["---"] * width) + " |")
        return "\n".join(lines)


def _text(node, block_gap: str = "") -> str:
    """Text of a subtree. Dropped elements are skipped; `br` becomes BREAK; block tags get a gap."""
    if isinstance(node, PreformattedString):
        return ""
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag) or _is_dropped(node):
        return ""
    if node.name == "br":
        return BREAK
    inner = "".join(_text(child, block_gap) for child in node.children)
    if node.name in BLOCKS or node.name in HEADING_PREFIX or node.name in ("li", "tr", "td", "th", "ul", "ol"):
        return block_gap + inner + block_gap
    return inner


def parse(html: bytes) -> BeautifulSoup:
    with warnings.catch_warnings():
        # XHTML pages carry an XML declaration; the lenient HTML parser reads them fine.
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return BeautifulSoup(html, "lxml")


def _is_whole(tag: Tag) -> bool:
    """Tags the converter writes out as one block without walking into them."""
    return tag.name in HEADING_PREFIX or tag.name in ("ul", "ol", "table") or _is_note(tag)


def anchor_order(soup: BeautifulSoup) -> dict:
    """Anchor id -> document position of the block the converter emits it in (first one wins).

    An anchor inside a heading, list, table or note takes the position of the outermost such
    block, so two anchors in one list or table share a position."""
    order: dict = {}
    tags = soup.find_all(True)
    positions = {id(tag): position for position, tag in enumerate(tags)}
    for tag in tags:
        names = [v for v in (tag.get("id"), tag.get("name") if tag.name == "a" else None) if v]
        if not names:
            continue
        block = tag
        for parent in tag.parents:
            if isinstance(parent, Tag) and _is_whole(parent):
                block = parent
        for value in names:
            order.setdefault(value, positions[id(block)])
    return order


def _is_anchor(tag: Tag, anchor_id: str) -> bool:
    return tag.get("id") == anchor_id or (tag.name == "a" and tag.get("name") == anchor_id)


def anchor_matcher(anchor_id: Optional[str]) -> Optional[Matcher]:
    return None if anchor_id is None else (lambda tag: _is_anchor(tag, anchor_id))


def markdown_from_soup(soup: BeautifulSoup, start: Optional[Matcher] = None, stop: Optional[Matcher] = None,
                       base: Optional[str] = None) -> str:
    """Echo markdown for a page. With ``base`` (the page's zip name), pictures standing on their own become
    ``IMAGE_MARK`` placeholders where they are; without it, pictures are left out."""
    body = soup.body or soup
    converter = _Converter(start, stop, base)
    try:
        converter.walk(body)
        converter.flush()
    except _Stop:
        pass
    text = "\n\n".join(converter.blocks)
    if converter.notes:
        text += NOTES_HEADER + "\n".join(converter.notes)
    return text


def epub_markdown(html: bytes, start_id: Optional[str] = None, stop_id: Optional[str] = None) -> str:
    """Echo markdown for one page, optionally only from `start_id` up to (not including) `stop_id`.

    An id that is not in the page is ignored (start at the top, run to the end)."""
    soup = parse(html)
    known = anchor_order(soup)
    if start_id not in known:
        start_id = None
    if stop_id not in known:
        stop_id = None
    return markdown_from_soup(soup, anchor_matcher(start_id), anchor_matcher(stop_id))
