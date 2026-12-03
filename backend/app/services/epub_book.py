"""Reads an EPUB directly: a zip of web pages with its own contents list.

Only the standard library is used for the zip and XML (no AGPL EPUB library).
`open_epub` guards the zip, refuses copy-protected books and reads the package
(metadata, manifest, spine). `read_epub` returns the book's details.
"""
import logging
import os
import posixpath
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

from app.services.chapter_detector import (
    CONTENTS_TITLE, KIND_BACK, KIND_CHAPTER, KIND_FRONT, TITLE_PAGE_TITLE, classify_title, named_heading_kind,
)
from app.services.epub_markdown import (
    HTML_BLOCK_SEP, NOTES_HEADER, anchor_matcher, anchor_order, drop_hidden, hidden_classes, mark_layout,
    markdown_from_soup, parse, style_hints,
)
from app.services.epub_markdown import epub_markdown  # noqa: F401  (public: re-exported)

logger = logging.getLogger("echo.epub")

# Bump when the reader's output changes: stored EPUB books are read again once (texts and chapter details).
# 2: chapters nested under a short title page become the sections; front/back matter marks; "Chapter XI" titles.
# 3: the book's own pictures are shown where they stand (epub_ingest.write_texts), user 2026-12-02.
# 4: each chapter also keeps its own HTML, cleaned (no book CSS), for the reader (user, 2026-12-02).
# 5: contents pages found by their links are front matter and link to their chapters; text the book hides is dropped.
# 6: the book's alignment and line sizes (title pages) are kept as data-align / data-size.
# 7: contents links to a section inside a chapter carry the block to scroll to (data-echo-block).
# 8: half-title pages (the book's name again) are left out instead of opening the first chapter (user, 2026-12-03).
EPUB_VERSION = 8

NOT_READABLE = "This file is not a readable EPUB."
DRM_TEXT = "This EPUB is copy-protected (DRM), so Echo can't read it."
NO_TEXT = "This EPUB has no text Echo can read."

SPLIT_WORDS = 15000  # a contents-less file longer than this is split at its headings
# A contents entry whose chapters are nested under it in other files gives way to them when it looks like a title page:
# fewer than TITLE_PAGE_WORDS words of its own, or a page the book marks as a part/title page with fewer than
# PARENT_MAX_WORDS (a part page may carry an epigraph). Its words then open its first chapter. A real chapter with a
# short intro and sub-sections in other files keeps its title.
TITLE_PAGE_WORDS = 60
PARENT_MAX_WORDS = 300
TITLE_PAGE_MARKS = {"part", "volume", "division", "titlepage", "halftitlepage"}
# A title that is only a chapter number ("XI", "7", "IX.") reads as "Chapter XI". Only real roman numerals up to 399
# count, so all-caps words ("CIVIL", "MIX", "DID") and single letters like "M" or "D" stay as they are.
BARE_NUMBER = re.compile(r"^(?:(?=[IVXLC])C{0,3}(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})|\d+)\.?$")  # I..CCCXCIX
NCX_TYPE = "application/x-dtbncx+xml"
PAGE_TYPES = ("application/xhtml+xml", "text/html", "application/x-dtbook+xml", "text/x-oeb1-document", "")

MAX_ENTRIES = 5000
MAX_UNPACKED = 200 * 1024 * 1024
MAX_DOC_BYTES = 30 * 1024 * 1024  # one content document (spine file, nav, NCX, OPF) over this is never parsed
FONT_SUFFIXES = (".otf", ".ttf", ".woff", ".woff2")
FONT_ALGORITHMS = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}


class EpubError(ValueError):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class EpubSection:
    title: str
    kind: str
    markdown: str
    html: str = ""  # the section's own HTML, cleaned (epub_markdown.clean_html), blocks joined by HTML_BLOCK_SEP
    start: Tuple[str, Optional[str]] = ("", None)  # (zip name, fragment) where the section starts
    files: Tuple[str, ...] = ()  # the pages it covers, in reading order


@dataclass
class EpubBook:
    title: str
    author: str
    language: str
    sections: List[EpubSection] = field(default_factory=list)


@dataclass
class ManifestItem:
    id: str
    href: str  # full zip member name
    media_type: str
    properties: str = ""


class _Package:
    def __init__(self, zf: zipfile.ZipFile, opf_path: str):
        self._zip = zf
        self._names = frozenset(zf.namelist())
        self.opf_path = opf_path
        self.opf_dir = posixpath.dirname(opf_path) + "/" if posixpath.dirname(opf_path) else ""
        self.title = ""
        self.author = ""
        self.language = ""
        self.manifest: Dict[str, ManifestItem] = {}
        self.spine: List[str] = []
        self.toc_id: Optional[str] = None
        self.cover_id: Optional[str] = None  # EPUB 2 <meta name="cover" content="id">
        self.cover: Optional[str] = None  # the cover picture's zip name

    def resolve(self, href: str) -> str:
        """Turns an href found in the OPF (or in a document at the OPF folder) into a zip member name."""
        href = unquote(href.split("#", 1)[0])
        return posixpath.normpath(self.opf_dir + href)

    def read(self, name: str) -> bytes:
        try:
            if self._zip.getinfo(name).file_size > MAX_DOC_BYTES:
                logger.warning(f"EPUB document {name!r} is too large to read; skipped")
                raise EpubError(NOT_READABLE)
            return self._zip.read(name)
        except (KeyError, zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError, zlib.error, EOFError) as exc:
            raise EpubError(NOT_READABLE) from exc

    def has(self, name: str) -> bool:
        return name in self._names

    def close(self) -> None:
        self._zip.close()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _parse_xml(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise EpubError(NOT_READABLE) from exc


def _guard(zf: zipfile.ZipFile) -> None:
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise EpubError(NOT_READABLE)
    total = 0
    for info in infos:
        name = info.filename
        if name.startswith("/") or "\\" in name or ".." in name.split("/"):
            raise EpubError(NOT_READABLE)
        total += info.file_size
        if total > MAX_UNPACKED:
            raise EpubError(NOT_READABLE)


def _check_drm(zf: zipfile.ZipFile) -> None:
    names = set(zf.namelist())
    if "META-INF/rights.xml" in names:
        raise EpubError(DRM_TEXT)
    if "META-INF/encryption.xml" not in names:
        return
    root = _parse_xml(zf.read("META-INF/encryption.xml"))
    for data in root.iter():
        if _local(data.tag) != "EncryptedData":
            continue
        algorithm = ""
        uri = ""
        for node in data.iter():
            if _local(node.tag) == "EncryptionMethod":
                algorithm = node.get("Algorithm", "")
            elif _local(node.tag) == "CipherReference":
                uri = node.get("URI", "")
        is_font = unquote(uri).lower().endswith(FONT_SUFFIXES)
        if not is_font or algorithm not in FONT_ALGORITHMS:
            raise EpubError(DRM_TEXT)


def open_epub(path) -> _Package:
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise EpubError(NOT_READABLE) from exc
    try:
        _guard(zf)
        if "META-INF/container.xml" not in zf.namelist():
            raise EpubError(NOT_READABLE)
        _check_drm(zf)
        container = _parse_xml(zf.read("META-INF/container.xml"))
        opf_path = ""
        for node in container.iter():
            if _local(node.tag) == "rootfile" and node.get("full-path"):
                opf_path = posixpath.normpath(unquote(node.get("full-path")))
                break
        if not opf_path or opf_path not in zf.namelist():
            raise EpubError(NOT_READABLE)
        package = _Package(zf, opf_path)
        _read_opf(package, _parse_xml(zf.read(opf_path)))
        return package
    except EpubError:
        zf.close()
        raise
    except (zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError, zlib.error, EOFError) as exc:
        zf.close()
        raise EpubError(NOT_READABLE) from exc


def _read_opf(package: _Package, root: ET.Element) -> None:
    creators: List[str] = []
    idrefs: List[str] = []
    for node in root.iter():
        name = _local(node.tag)
        text = " ".join((node.text or "").split())
        if name == "title" and not package.title and text:
            package.title = text
        elif name == "creator" and text:
            creators.append(text)
        elif name == "language" and not package.language and text:
            package.language = text
        elif name == "item" and node.get("id") and node.get("href"):
            package.manifest[node.get("id")] = ManifestItem(
                id=node.get("id"),
                href=package.resolve(node.get("href")),
                media_type=node.get("media-type", ""),
                properties=node.get("properties", ""),
            )
        elif name == "meta" and node.get("name") == "cover" and node.get("content"):
            package.cover_id = node.get("content")
        elif name == "spine":
            package.toc_id = node.get("toc") or None
            idrefs = [ref.get("idref", "") for ref in node if _local(ref.tag) == "itemref"]
    package.spine = [package.manifest[i].href for i in idrefs if i in package.manifest]
    package.author = ", ".join(creators)
    cover = next((i for i in package.manifest.values() if "cover-image" in i.properties.split()), None) \
        or package.manifest.get(package.cover_id or "")
    package.cover = cover.href if cover else None


def _words(text: str) -> int:
    """Words of the text; picture placeholders are not words (a page holding only the cover stays empty)."""
    return len(_MARKERS.sub(" ", text).split())


_MARKERS = re.compile(r"<!--.*?-->", re.S)


def _collapse(text: str) -> str:
    return " ".join((text or "").split())


# (title, zip member name, fragment, file whose front/back matter mark gives the kind: its own file, even when a
# chapter starts early on its part's title page)
Entry = Tuple[str, str, Optional[str], str]
Node = Tuple[str, str, Optional[str], list]  # an Entry plus its nested Nodes, as the contents list has them


def _target(base_file: str, href: str) -> Optional[Tuple[str, Optional[str]]]:
    """Resolves a link found inside the document `base_file`; None for links to nowhere."""
    path, _, fragment = href.strip().partition("#")
    path = unquote(path)
    if not path:
        return None
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base_file), path))
    return name, (unquote(fragment) or None)


def _nav_entries(package: _Package, nav_file: str) -> List[Node]:
    soup = parse(package.read(nav_file))
    navs = soup.find_all("nav")
    chosen = next((n for n in navs if "toc" in (n.get("epub:type") or "").split()), navs[0] if navs else None)
    top = chosen.find(["ol", "ul"]) if chosen else None
    return _nav_nodes(nav_file, top)


def _nav_nodes(nav_file: str, listing) -> List[Node]:
    nodes: List[Node] = []
    for item in listing.find_all("li", recursive=False) if listing is not None else []:
        own = item.find(["a", "span"], recursive=False)
        first_link = item.find("a", href=True)
        if first_link is None:
            continue
        target = _target(nav_file, first_link["href"])
        children = _nav_nodes(nav_file, item.find(["ol", "ul"], recursive=False))
        if target:
            nodes.append((_collapse((own or first_link).get_text(" ")), target[0], target[1], children))
        else:
            nodes.extend(children)
    return nodes


def _local_children(node: ET.Element, name: str) -> List[ET.Element]:
    return [child for child in node if _local(child.tag) == name]


def _ncx_entries(package: _Package, ncx_file: str) -> List[Node]:
    root = _parse_xml(package.read(ncx_file))
    nodes: List[Node] = []
    for nav_map in (n for n in root.iter() if _local(n.tag) == "navMap"):
        nodes.extend(_ncx_nodes(ncx_file, nav_map))
    return nodes


def _ncx_nodes(ncx_file: str, parent: ET.Element) -> List[Node]:
    nodes: List[Node] = []
    for point in _local_children(parent, "navPoint"):
        label = "".join(t.text or "" for t in _label_texts(point))
        content = _local_children(point, "content")
        target = _target(ncx_file, content[0].get("src", "")) if content else None
        children = _ncx_nodes(ncx_file, point)
        if target:
            nodes.append((_collapse(label), target[0], target[1], children))
        else:
            nodes.extend(children)
    return nodes


def _label_texts(point: ET.Element) -> List[ET.Element]:
    return [t for label in _local_children(point, "navLabel") for t in label.iter() if _local(t.tag) == "text"]


def _contents(package: _Package) -> List[Node]:
    """The contents list as nested entries: the EPUB 3 nav, else the NCX, else none."""
    nav_item = next((i for i in package.manifest.values() if "nav" in i.properties.split()), None)
    ncx_item = package.manifest.get(package.toc_id or "") or next(
        (i for i in package.manifest.values() if i.media_type == NCX_TYPE), None
    )
    for item, reader in ((nav_item, _nav_entries), (ncx_item, _ncx_entries)):
        if item is None or not package.has(item.href):
            continue
        try:
            entries = reader(package, item.href)
        except EpubError:
            continue  # a broken contents file: try the next source
        if entries:
            return entries
    return []


def _first_heading(markdown: str) -> str:
    for line in markdown.splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return ""


def _drop_half_title(soup: BeautifulSoup) -> None:
    """A half-title page only repeats the book's name (and subtitle) before the first chapter: it is left out, so it
    neither opens that chapter nor makes a section of its own."""
    for tag in soup.find_all(lambda t: "halftitlepage" in (t.get("epub:type") or "").split()):
        if tag.name == "body":
            tag.clear()
        else:
            tag.decompose()


class _Pages:
    """Spine files, parsed once each (only those a cut needs)."""

    def __init__(self, package: _Package):
        self.package = package
        self.types = {item.href: item.media_type for item in package.manifest.values()}
        self._soups: Dict[str, Optional[BeautifulSoup]] = {}
        self._css: Dict[str, str] = {}  # stylesheet zip name -> its text
        self._orders: Dict[str, dict] = {}

    def soup(self, name: str) -> Optional[BeautifulSoup]:
        if name not in self._soups:
            readable = self.package.has(name) and self.types.get(name, "") in PAGE_TYPES
            try:
                self._soups[name] = parse(self.package.read(name)) if readable else None
            except EpubError:
                self._soups[name] = None  # too large or damaged: this file is skipped
            if self._soups[name] is not None:
                _drop_half_title(self._soups[name])
                css = self._css_of(name, self._soups[name])
                drop_hidden(self._soups[name], hidden_classes(css))
                mark_layout(self._soups[name], style_hints(css))
        return self._soups[name]

    def _css_of(self, name: str, soup: BeautifulSoup) -> str:
        """The page's own styles (its <style> blocks and linked stylesheets). They are read only for what the
        author hides from readers and for which lines are centred or set bigger; they never style Echo."""
        parts = [style.get_text() for style in soup.find_all("style")]
        for link in soup.find_all("link"):
            href = link.get("href") or ""
            if "stylesheet" not in " ".join(link.get("rel") or []) or "://" in href:
                continue
            sheet = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(href.split("#", 1)[0])))
            if sheet not in self._css:
                try:
                    self._css[sheet] = self.package.read(sheet).decode("utf-8", "ignore") if self.package.has(sheet) else ""
                except EpubError:
                    self._css[sheet] = ""
            parts.append(self._css[sheet])
        return "\n".join(parts)

    def text(self, name: str, start: Optional[str] = None, stop: Optional[str] = None) -> str:
        soup = self.soup(name)
        if soup is None:
            return ""
        return markdown_from_soup(soup, anchor_matcher(start), anchor_matcher(stop), base=name)

    def part(self, name: str, start: Optional[str] = None, stop: Optional[str] = None) -> Tuple[str, str]:
        """(markdown, cleaned HTML blocks) of a page, cut the same way."""
        soup = self.soup(name)
        if soup is None:
            return "", ""
        return (markdown_from_soup(soup, anchor_matcher(start), anchor_matcher(stop), base=name),
                markdown_from_soup(soup, anchor_matcher(start), anchor_matcher(stop), base=name, html=True))

    def anchors(self, name: str) -> dict:
        if name not in self._orders:
            soup = self.soup(name)
            self._orders[name] = anchor_order(soup) if soup is not None else {}
        return self._orders[name]

    def marks(self, name: str) -> List[List[str]]:
        """The epub:type words on the file's outer body/section/article tags (the first four), outermost first."""
        soup = self.soup(name)
        if soup is None:
            return []
        return [(tag.get("epub:type") or "").split() for tag in soup.find_all(["body", "section", "article"], limit=4)]

    def matter(self, name: str) -> Optional[str]:
        """KIND_FRONT / KIND_BACK / KIND_CHAPTER from the file's own front-, back- or bodymatter mark, else None."""
        for kinds in self.marks(name):
            if "frontmatter" in kinds:
                return KIND_FRONT
            if "backmatter" in kinds:
                return KIND_BACK
            if "bodymatter" in kinds:
                return KIND_CHAPTER
        return None

    def drop(self, name: str) -> None:
        self._soups.pop(name, None)


def _join(parts: List[str]) -> str:
    """Joins page texts; one Notes block at the end when several pages brought one."""
    bodies, notes = [], []
    for part in parts:
        body, found, note = part.partition(NOTES_HEADER)
        if body:
            bodies.append(body)
        if found and note:
            notes.append(note)
    text = "\n\n".join(bodies)
    return text + NOTES_HEADER + "\n".join(notes) if notes else text


def _join_parts(parts: List[Tuple[str, str]]) -> Tuple[str, str]:
    """(markdown, HTML) of several page parts: markdown as ``_join``, HTML blocks one after another."""
    return _join([p[0] for p in parts]), HTML_BLOCK_SEP.join(p[1] for p in parts if p[1])


CONTENTS_SHARE = 0.5  # a section this much made of links to the book's own pages is a contents page...
CONTENTS_LINKS = 3  # ...with at least this many such links
_LINK = re.compile(r'<a data-echo-href="([^"]+)">(.*?)</a>', re.S)
_TAGS = re.compile(r"<[^>]*>")
_IDS = re.compile(r'^<[a-z0-9]+ data-ids="([^"]*)"')
_IDS_ATTR = re.compile(r' data-ids="[^"]*"')


CONTENTS_OTHER_WORDS = 200  # ...or a list of such links with no more than this many other words around it
_LIST = re.compile(r"<(ul|ol)\b[^>]*>.*?</\1>", re.S)
_ITEM = re.compile(r"<li>(.*?)</li>", re.S)


def _words_in(html: str) -> int:
    return len(_TAGS.sub(" ", _MARKERS.sub(" ", html)).split())


def _is_contents(html: str) -> bool:
    """A contents page, whatever it is called (any book, any language): mostly links to the book's own pages,
    or a list whose items are nearly all such links with only a title page's worth of other words around it."""
    links = _LINK.findall(html)
    if len(links) < CONTENTS_LINKS:
        return False
    total = _words_in(html)
    linked = sum(len(_TAGS.sub(" ", text).split()) for _, text in links)
    if total and linked / total >= CONTENTS_SHARE:
        return True
    lists = [m.group(0) for m in _LIST.finditer(html)]
    linked_lists = []
    for block in lists:
        items = _ITEM.findall(block)
        # An item that starts with a link to the book ("Chapter 34 (also Volume 2: Chapter 1)") is a contents line.
        whole = [i for i in items if re.match(r'\s*<a data-echo-href="[^"]+">', i)]
        if len(whole) >= CONTENTS_LINKS and len(whole) >= 0.8 * len(items):
            linked_lists.append(block)
    if not linked_lists:
        return False
    return total - sum(_words_in(b) for b in linked_lists) <= CONTENTS_OTHER_WORDS


def _make_section(title: str, markdown: str, ordinal: int, kind: Optional[str] = None,
                  matter: Optional[str] = None, html: str = "", start: Tuple[str, Optional[str]] = ("", None),
                  files: Tuple[str, ...] = ()) -> Optional[EpubSection]:
    """A section, or None when it has no words. A bare number title reads "Chapter XI". The kind comes from the title
    rules; an unknown title they leave as a chapter takes the file's own front/back matter mark (Imprint, Colophon...)."""
    if _words(markdown) < 1:
        return None
    title = _collapse(title) or _first_heading(markdown) or f"Section {ordinal}"
    if BARE_NUMBER.match(title):
        title = f"Chapter {title.rstrip('.')}"
    if kind is None:
        kind = classify_title(title)
        # A name the title rules know (Preface, Introduction, Epilogue...) keeps its kind; others follow the file's mark.
        if kind == KIND_CHAPTER and matter in (KIND_FRONT, KIND_BACK) and named_heading_kind(title) is None:
            kind = matter
        if kind == KIND_CHAPTER and _is_contents(html):
            kind = KIND_FRONT  # a contents page is never "Chapter 1"
    return EpubSection(title=title, kind=kind, markdown=markdown, html=html, start=start, files=files)


def _own_words(pages: "_Pages", spine_index: Dict[str, int], spine: List[str], parent: Node, child: Node) -> int:
    """Words from the parent entry's start up to its first child's start (a title page holds only a few)."""
    _, p_name, p_frag, _ = parent
    _, c_name, c_frag, _ = child
    if p_name == c_name:
        return _words(pages.text(p_name, p_frag, c_frag))
    words = _words(pages.text(p_name, p_frag))
    start, end = spine_index.get(p_name), spine_index.get(c_name)
    if start is not None and end is not None:
        for i in range(start + 1, end):
            if words >= PARENT_MAX_WORDS:
                return words  # already too long to be a title page
            words += _words(pages.text(spine[i]))
    if c_frag is not None and words < PARENT_MAX_WORDS:
        words += _words(pages.text(c_name, stop=c_frag))
    return words


def _looks_like_title_page(pages: "_Pages", spine_index: Dict[str, int], spine: List[str], parent: Node, first: Node) -> bool:
    words = _own_words(pages, spine_index, spine, parent, first)
    if words < TITLE_PAGE_WORDS:
        return True
    marked = any(TITLE_PAGE_MARKS & set(kinds) for kinds in pages.marks(parent[1]))
    return marked and words < PARENT_MAX_WORDS


def _flatten(nodes: List[Node], package: _Package, pages: "_Pages") -> List[Entry]:
    """The entries that make sections. Nested entries stay inside their parent's section, except under a short title page
    (a book or part title) whose chapters live in other files: those chapters become the sections, the first one starting
    at the title page so its words are kept."""
    spine_index: Dict[str, int] = {}
    for position, name in enumerate(package.spine):
        spine_index.setdefault(name, position)
    out: List[Entry] = []
    for node in nodes:
        title, name, fragment, children = node
        first = children[0] if children else None
        if first is not None and len(children) >= 2 and first[1] != name and package.has(first[1]) \
                and _looks_like_title_page(pages, spine_index, package.spine, node, first):
            inner = _flatten(children, package, pages)
            if inner:
                inner[0] = (inner[0][0], name, fragment, inner[0][3])
                out.extend(inner)
                continue
        out.append((title, name, fragment, name))
    return out


def _sections_from_entries(package: _Package, entries: List[Entry], pages: _Pages) -> List[EpubSection]:
    spine = package.spine
    index = {}
    for position, name in enumerate(spine):
        index.setdefault(name, position)
    # (spine position, file, fragment, title, anchor position; -1 = top of the file)
    usable: List[Tuple[int, str, Optional[str], str, int, str]] = []
    for title, name, fragment, kind_file in entries:
        if name not in index or not package.has(name):
            continue  # a file that is not in the book (or its reading order)
        where = pages.anchors(name).get(fragment) if fragment is not None else None
        if where is None:
            fragment = None  # unknown id: the section starts at the file's top
        usable.append((index[name], name, fragment, title, -1 if where is None else where, kind_file))
    usable.sort(key=lambda item: (item[0], item[4]))  # stable: contents order breaks ties
    merged: List[Tuple[int, str, Optional[str], str, int, str]] = []
    for item in usable:
        if merged and (merged[-1][0], merged[-1][4]) == (item[0], item[4]):
            if not merged[-1][3] and item[3]:
                merged[-1] = item
            continue  # same place: one section, so no text is shown twice
        merged.append(item)
    if not merged:
        return []

    sections: List[EpubSection] = []
    first_pos, first_name, first_fragment = merged[0][:3]
    lead = [pages.part(name) for name in spine[:first_pos]]
    if first_fragment is not None:
        lead.append(pages.part(first_name, stop=first_fragment))
    lead_md, lead_html = _join_parts(lead)
    lead_files = tuple(spine[:first_pos]) + ((first_name,) if first_fragment is not None else ())
    lead_title = CONTENTS_TITLE if _is_contents(lead_html) else TITLE_PAGE_TITLE
    front = _make_section(lead_title, lead_md, 1, KIND_FRONT, html=lead_html,
                          start=(lead_files[0] if lead_files else first_name, None), files=lead_files)
    if front:
        sections.append(front)

    for number, (position, name, fragment, title, _, kind_file) in enumerate(merged):
        nxt = merged[number + 1] if number + 1 < len(merged) else None
        parts: List[Tuple[str, str]] = []
        if nxt and nxt[0] == position:
            parts.append(pages.part(name, fragment, nxt[2]))
        else:
            parts.append(pages.part(name, fragment))
            end = nxt[0] if nxt else len(spine)
            parts.extend(pages.part(spine[p]) for p in range(position + 1, end))
            if nxt and nxt[2] is not None:
                parts.append(pages.part(nxt[1], stop=nxt[2]))
        md, html = _join_parts(parts)
        if nxt and nxt[0] == position:
            files: Tuple[str, ...] = (name,)  # the next section starts further down the same page
        else:
            end = nxt[0] if nxt else len(spine)
            files = (name,) + tuple(spine[position + 1:end]) + ((nxt[1],) if nxt and nxt[2] is not None else ())
        section = _make_section(title, md, len(sections) + 1, matter=pages.matter(kind_file), html=html,
                                start=(name, fragment), files=files)
        if section:
            sections.append(section)
    return sections


def _split_points(soup: BeautifulSoup):
    for tag_name in ("h1", "h2"):
        found = soup.body.find_all(tag_name) if soup.body else []
        if len(found) >= 2:
            return found
    return []


def _sections_from_spine(package: _Package, pages: _Pages) -> List[EpubSection]:
    sections: List[EpubSection] = []
    for name in package.spine:
        soup = pages.soup(name)
        if soup is None:
            continue
        text = markdown_from_soup(soup, base=name)
        if _words(text) < 1:
            continue
        points = _split_points(soup) if _words(text) > SPLIT_WORDS else []
        if points:
            for number, heading in enumerate(points):
                start = None if number == 0 else (lambda tag, h=heading: tag is h)
                stop = None if number + 1 == len(points) else (lambda tag, h=points[number + 1]: tag is h)
                section = _make_section(
                    _collapse(heading.get_text(" ")), markdown_from_soup(soup, start, stop, base=name), len(sections) + 1,
                    html=markdown_from_soup(soup, start, stop, base=name, html=True),
                    start=(name, None), files=(name,),
                )
                if section:
                    sections.append(section)
            pages.drop(name)
            continue
        title = ""
        heading = soup.find(["h1", "h2", "h3"])
        if heading is not None:
            title = _collapse(heading.get_text(" "))
        if not title and soup.title is not None:
            title = _collapse(soup.title.get_text(" "))
        section = _make_section(title, text, len(sections) + 1, matter=pages.matter(name),
                                html=markdown_from_soup(soup, base=name, html=True), start=(name, None), files=(name,))
        if section:
            sections.append(section)
        pages.drop(name)
    return sections


def _link_chapters(sections: List[EpubSection], pages: "_Pages") -> None:
    """Turns each link to a page of the book into the number of the chapter holding it (1-based, the chapter's
    place in the list: ids are ``<book>_ch_<n>``). A link nothing holds becomes plain text."""

    def chapter_for(target: str) -> Optional[int]:
        path, _, fragment = unquote(target).partition("#")
        holders = [n for n, s in enumerate(sections, start=1) if path in s.files]
        if not holders:
            return None
        if len(holders) == 1 or not fragment:
            exact = [n for n in holders if sections[n - 1].start == (path, None)]
            return (exact or holders)[0]
        order = pages.anchors(path)
        where = order.get(fragment, -1)
        best = holders[0]
        for n in holders:  # the last section starting at or before the linked spot
            start_path, start_fragment = sections[n - 1].start
            start_at = order.get(start_fragment, -1) if start_path == path and start_fragment else -1
            if start_path == path and start_at <= where:
                best = n
        return best

    # Where each anchor sits: (chapter number, block index), from the data-ids notes on the blocks.
    blocks_of: Dict[str, Tuple[int, int]] = {}
    for number, section in enumerate(sections, start=1):
        for index, block in enumerate(section.html.split(HTML_BLOCK_SEP)):
            found = _IDS.match(block)
            for anchor in found.group(1).split() if found else []:
                blocks_of.setdefault(anchor, (number, index))

    def replace(match: "re.Match") -> str:
        target = match.group(1)
        number = chapter_for(target)
        if not number:
            return match.group(2)
        where = blocks_of.get(target)  # a page#id, or a page (its first block)
        block = f' data-echo-block="{where[1]}"' if where and where[0] == number and where[1] > 0 else ""
        return f'<a data-echo-chapter="{number}"{block}>{match.group(2)}</a>'

    for section in sections:
        section.html = _IDS_ATTR.sub("", _LINK.sub(replace, section.html))


def read_epub(path) -> EpubBook:
    try:
        return _read_epub(path)
    except EpubError:
        raise
    except Exception as exc:  # a damaged file can break the zip or XML readers in many ways
        logger.exception(f"Could not read EPUB {os.path.basename(str(path))!r}")
        raise EpubError(NOT_READABLE) from exc


def _read_epub(path) -> EpubBook:
    package = open_epub(path)
    try:
        pages = _Pages(package)
        sections = _sections_from_entries(package, _flatten(_contents(package), package, pages), pages) or _sections_from_spine(package, pages)
        if not sections:
            raise EpubError(NO_TEXT)
        _link_chapters(sections, pages)
        return EpubBook(
            title=package.title, author=package.author, language=package.language, sections=sections
        )
    finally:
        package.close()
