"""Turns an EPUB's web page into Echo markdown.

The reader shows no inline emphasis, so no `*` marks are written: inline tags
become plain words. Footnotes are moved to the same Notes block the PDF export
writes. BeautifulSoup's lenient "lxml" parser copes with HTML, XHTML and any
encoding.
"""
import posixpath
import re
import warnings
from html import escape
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

# The reader shows an EPUB's own HTML, cleaned: these tags only, never the book's CSS, classes or links
# (user, 2026-12-02). Other tags are unwrapped (their words kept) or, when unsafe, dropped with their content.
HTML_BLOCK_SEP = "\n<!-- echo:block -->\n"
KEEP_TAGS = {
    "p", "br", "hr", "em", "i", "strong", "b", "u", "s", "sub", "sup", "small", "blockquote", "q", "cite",
    "abbr", "code", "pre", "ul", "ol", "li", "dl", "dt", "dd", "table", "thead", "tbody", "tfoot", "tr", "th",
    "td", "caption", "h2", "h3",
}
INLINE_TAGS = {"em", "i", "strong", "b", "u", "s", "sub", "sup", "small", "q", "cite", "abbr", "code"}
UNSAFE_TAGS = {"iframe", "frame", "form", "input", "button", "select", "textarea", "embed", "link", "meta",
               "base", "template", "dialog", "applet", "portal"}
VOID_TAGS = {"br", "hr"}
MAX_SPAN = 50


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


def link_target(base: Optional[str], href: str) -> Optional[str]:
    """``zip name#fragment`` (quoted) of a link to another page of the book; None for outside links, links
    within the same page (note marks) and when the page is unknown."""
    href = (href or "").strip()
    if base is None or not href or "://" in href or href.startswith(("mailto:", "javascript:", "data:", "#", "/")):
        return None
    path, _, fragment = href.partition("#")
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(path)))
    if name.startswith("..") or name == base:
        return None
    return quote(name) + (f"#{quote(unquote(fragment))}" if fragment else "")


_SAFE_TARGET = re.compile(r"[A-Za-z0-9%._~/-]+(?:#[A-Za-z0-9%._~-]+)?")
HIDDEN_RULE = re.compile(r"([^{}]+)\{[^}]*\bdisplay\s*:\s*none[^}]*\}", re.I)


def hidden_classes(css: str) -> set:
    """Class names a stylesheet hides (``display: none``), from the last part of each selector (``.a .b`` -> b)."""
    found = set()
    for match in HIDDEN_RULE.finditer(re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        for selector in match.group(1).split(","):
            last = selector.strip().split()[-1] if selector.strip() else ""
            if re.fullmatch(r"[a-zA-Z0-9_-]*\.[a-zA-Z0-9_-]+", last):
                found.add(last.split(".", 1)[1])
    return found


def drop_hidden(soup: BeautifulSoup, classes: set) -> None:
    """Removes what the book hides from its readers: ``hidden``, inline ``display: none`` and hidden classes."""
    for tag in soup.find_all(True):
        if tag.decomposed:
            continue
        style = (tag.get("style") or "").replace(" ", "").lower()
        if tag.has_attr("hidden") or "display:none" in style or set(tag.get("class") or []) & classes:
            tag.decompose()


# The book's layout kept (never its colours or fonts): which lines are centred or right-aligned, and which lines
# are set bigger or smaller (title pages). Read from its styles; written as data-align / data-size.
_RULE = re.compile(r"([^{}]+)\{([^}]*)\}")
_SIZE_WORDS = {"large": "lg", "x-large": "lg", "xx-large": "lg", "xxx-large": "lg", "larger": "lg",
               "small": "sm", "x-small": "sm", "xx-small": "sm", "smaller": "sm"}
ALIGNS, SIZES = ("center", "right"), ("lg", "sm")


def _size_of(value: str) -> Optional[str]:
    value = value.strip().lower().replace("!important", "").strip()
    if value in _SIZE_WORDS:
        return _SIZE_WORDS[value]
    m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*(em|rem|%)", value)
    if not m:
        return None
    ratio = float(m.group(1)) / (100.0 if m.group(2) == "%" else 1.0)
    return "lg" if ratio >= 1.15 else "sm" if ratio <= 0.9 else None


def _layout_of(declarations: str) -> dict:
    out = {}
    align = re.search(r"text-align\s*:\s*([a-z-]+)", declarations, re.I)
    if align:
        value = align.group(1).lower()
        out["align"] = value if value in ALIGNS else "none"  # left / justify / start: back to normal
    size = re.search(r"(?<![-\w])font-size\s*:\s*([^;]+)", declarations, re.I)
    if size and _size_of(size.group(1)):
        out["size"] = _size_of(size.group(1))
    return out


def style_hints(css: str) -> dict:
    """Class name -> {"align", "size"} from a stylesheet's rules (the last part of each selector)."""
    hints: dict = {}
    for match in _RULE.finditer(re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        layout = _layout_of(match.group(2))
        if not layout:
            continue
        for selector in match.group(1).split(","):
            last = selector.strip().split()[-1] if selector.strip() else ""
            if re.fullmatch(r"[a-zA-Z0-9_-]*\.[a-zA-Z0-9_-]+", last):
                hints.setdefault(last.split(".", 1)[1], {}).update(layout)
    return hints


def mark_layout(soup: BeautifulSoup, class_hints: dict) -> None:
    """Marks each element with the alignment and size the book gives it (``data-echo-align`` / ``-size``).
    Values the book itself put in those attributes are removed first: only Echo's reading counts."""
    for tag in soup.find_all(True):
        for key in ("data-echo-align", "data-echo-size"):
            if tag.has_attr(key):
                del tag[key]
        layout: dict = {}
        for name in tag.get("class") or []:
            layout.update(class_hints.get(name, {}))
        layout.update(_layout_of(tag.get("style") or ""))
        if layout.get("align"):
            tag["data-echo-align"] = layout["align"]
        if layout.get("size"):
            tag["data-echo-size"] = layout["size"]


def _plain(node) -> str:
    return re.sub(r"\s+", " ", _text(node, " ").replace(BREAK, " ")).strip()


def block_attrs(block: Optional[Tag]) -> str:
    """`` data-align=".."`` (inherited, as browsers do) and `` data-size=".."`` (when one size covers the whole
    line) for a block of the page."""
    if block is None:
        return ""
    out = ""
    node = block
    while isinstance(node, Tag) and node.name not in ("body", "html", "[document]"):
        align = node.get("data-echo-align")
        if align:
            if align in ALIGNS:
                out += f' data-align="{align}"'
            break
        node = node.parent
    whole = _plain(block)
    if whole:
        for candidate in [block, *block.find_all(True)]:
            size = candidate.get("data-echo-size")
            if size in SIZES and _plain(candidate) == whole:
                out += f' data-size="{size}"'
                break
    return out


def _stands_alone(img: Tag) -> bool:
    """A picture with no words around it in its block (or in a figure): a figure, not an icon in a sentence."""
    for parent in img.parents:
        if parent.name == "figure":
            return True
        if parent.name in BLOCKS or parent.name in ("body", "li", "td", "th"):
            return not _text(parent, " ").strip()
    return True


def _safe_attrs(tag: Tag) -> str:
    """The few attributes kept: table spans (1-50) and an ordered list's start / reversed."""
    out: List[str] = []
    if tag.name in ("td", "th"):
        for key in ("colspan", "rowspan"):
            value = str(tag.get(key) or "").strip()
            if value.isdigit() and 1 < int(value) <= MAX_SPAN:
                out.append(f' {key}="{int(value)}"')
    elif tag.name == "ol":
        start = str(tag.get("start") or "").strip()
        if start.lstrip("-").isdigit():
            out.append(f' start="{int(start)}"')
        if tag.has_attr("reversed"):
            out.append(" reversed")
    return "".join(out)


def _squash(html: str) -> str:
    return re.sub(r"\s+", " ", html.replace("\xad", "")).strip()


def _clean(node, base: Optional[str] = None) -> str:
    if isinstance(node, PreformattedString):
        return ""  # comments, CDATA, doctype
    if isinstance(node, NavigableString):
        return escape(str(node), quote=False)
    if not isinstance(node, Tag) or _is_dropped(node) or node.name in UNSAFE_TAGS or _is_note(node):
        return ""
    if node.name == "br":
        return "<br/>"
    inner = "".join(_clean(child, base) for child in node.children)
    if node.name == "a":
        kept = node.get("data-echo-href") or ""  # set by this converter on a paragraph being cleaned again
        target = kept if _SAFE_TARGET.fullmatch(kept) else link_target(base, node.get("href", ""))
        return f'<a data-echo-href="{target}">{inner}</a>' if target and inner.strip() else inner
    name = {"h1": "h2", "h4": "h3", "h5": "h3", "h6": "h3"}.get(node.name, node.name)
    if name not in KEEP_TAGS:
        return inner  # div, span, a, font, figcaption...: the words stay, the tag goes
    if name in VOID_TAGS:
        return f"<{name}/>"
    return f"<{name}{_safe_attrs(node)}>{inner}</{name}>"


def clean_html(node, base: Optional[str] = None) -> str:
    """Safe HTML for one element of a book page: ``KEEP_TAGS`` only, no classes, styles or scripts; a link to
    another page of the book (``base`` is this page's zip name) keeps only its target, as ``data-echo-href``,
    for ``link_chapters`` to turn into a chapter number; other links become plain text."""
    html = _clean(node, base)
    return html.strip() if isinstance(node, Tag) and node.name == "pre" else _squash(html)


def _has_words(html: str) -> bool:
    return bool(re.sub(r"<[^>]*>", "", html).strip())


class _Converter:
    def __init__(self, start: Optional[Matcher], stop: Optional[Matcher], base: Optional[str] = None,
                 html: bool = False):
        self.start = start
        self.stop = stop
        self.html = html  # write cleaned HTML blocks instead of Echo markdown
        self.block: Optional[Tag] = None  # the block element whose words are being collected
        # Anchors waiting for the next block: the page's own start (a link to the page, no #id), then page#id.
        self.ids: List[str] = [quote(base)] if html and base and start is None else []
        self.base = base  # the page's zip name: pictures are kept (as placeholders) only when it is known
        self.started = start is None
        self.blocks: List[str] = []
        self.notes: List[str] = []
        self.buf: List[str] = []

    # --- output -------------------------------------------------------
    def flush(self) -> None:
        raw = "".join(self.buf)
        self.buf = []
        if self.html:
            # Re-read the paragraph so tags a cut left open are closed, then clean it again.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # a short paragraph can look like a file name to the parser
                para = BeautifulSoup(f"<p>{raw}</p>", "lxml").find("p")
            text = clean_html(para, self.base) if para is not None else ""
            text = ("<p" + block_attrs(self.block) + text[2:]) if _has_words(text) else ""
        else:
            text = _tidy(raw)
        if text and self.started:
            self.blocks.append(self._with_ids(text))

    def emit(self, block: str) -> None:
        if block and self.started:
            self.blocks.append(self._with_ids(block))

    def _with_ids(self, block: str) -> str:
        """HTML mode: the anchors met since the last block (``page#id``) go on this block as ``data-ids``, so a link
        to a section can name the block to scroll to (``epub_book._link_chapters``, which removes them again)."""
        if not self.html or not self.ids or block.startswith("<!--"):
            return block
        ids, self.ids = " ".join(self.ids), []
        return re.sub(r"^<([a-z0-9]+)", lambda m: f'<{m.group(1)} data-ids="{ids}"', block, count=1)

    def _note_ids(self, tag: Tag) -> None:
        if not (self.html and self.started and self.base):
            return
        for node in [tag, *(tag.find_all(True) if _is_whole(tag) else [])]:
            for value in (node.get("id"), node.get("name") if node.name == "a" else None):
                if value:
                    self.ids.append(f"{quote(self.base)}#{quote(str(value))}")

    # --- walking ------------------------------------------------------
    def walk(self, tag: Tag) -> None:
        for child in list(tag.children):
            if isinstance(child, Tag):
                self.tag(child)
            elif isinstance(child, NavigableString) and not isinstance(child, PreformattedString):
                if self.started:
                    self.buf.append(escape(str(child), quote=False) if self.html else str(child))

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
        self._note_ids(tag)
        name = tag.name
        if name == "br":
            self.buf.append("<br/>" if self.html else BREAK)
        elif _is_note(tag):
            self.flush()
            note = _tidy(_text(tag, " "))
            if note and self.started:
                self.notes.append(note.replace("\n", " "))
        elif name in HEADING_PREFIX:
            self.flush()
            if self.html:
                level = "h2" if name in ("h1", "h2") else "h3"
                inner = _squash("".join(_clean(child, self.base) for child in tag.children))
                self.emit(f"<{level}{block_attrs(tag)}>{inner}</{level}>" if _has_words(inner) else "")
            else:
                text = _tidy(_text(tag, " ")).replace("\n", " ")
                self.emit(HEADING_PREFIX[name] + text if text else "")
        elif name in ("ul", "ol"):
            self.flush()
            if self.html:
                for li in tag.find_all("li"):
                    if _is_note(li) and self.started:
                        note = _tidy(_text(li, " ")).replace("\n", " ")
                        if note:
                            self.notes.append(note)
                block = clean_html(tag, self.base)
                self.emit(block if _has_words(block) else "")
            else:
                self.emit("\n".join(self.list_lines(tag, 0)))
        elif name == "table":
            self.flush()
            if self.html:
                block = clean_html(tag, self.base)
                self.emit(block if _has_words(block) else "")
            else:
                self.emit(self.table(tag))
        elif self.html and name in ("blockquote", "pre"):
            self.flush()
            block = clean_html(tag, self.base)
            self.emit(block if _has_words(block) else "")
        elif name == "hr":
            self.flush()
        elif name in BLOCKS or _has_block_child(tag):
            self.flush()
            outer, self.block = self.block, tag
            self.walk(tag)
            self.flush()
            self.block = outer
        elif self.html and name == "a" and link_target(self.base, tag.get("href", "")):
            self.buf.append(f'<a data-echo-href="{link_target(self.base, tag.get("href", ""))}">')
            self.walk(tag)
            self.buf.append("</a>")
        elif self.html and name in INLINE_TAGS:
            self.buf.append(f"<{name}>")
            self.walk(tag)
            self.buf.append(f"</{name}>")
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
                       base: Optional[str] = None, html: bool = False) -> str:
    """Echo markdown for a page. With ``base`` (the page's zip name), pictures standing on their own become
    ``IMAGE_MARK`` placeholders where they are; without it, pictures are left out. With ``html``, the page's
    own HTML instead, cleaned (``clean_html``), as blocks joined by ``HTML_BLOCK_SEP``; notes come last."""
    body = soup.body or soup
    converter = _Converter(start, stop, base, html)
    try:
        converter.walk(body)
        converter.flush()
    except _Stop:
        pass
    if html:
        notes = ["<h3>Notes</h3>"] + [f"<p>{escape(n, quote=False)}</p>" for n in converter.notes] if converter.notes else []
        return HTML_BLOCK_SEP.join(converter.blocks + notes)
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
