"""Reads an EPUB directly: a zip of web pages with its own contents list.

Only the standard library is used for the zip and XML (no AGPL EPUB library).
`open_epub` guards the zip, refuses copy-protected books and reads the package
(metadata, manifest, spine). `read_epub` returns the book's details.
"""
import logging
import os
import posixpath
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

from app.services.chapter_detector import KIND_FRONT, classify_title
from app.services.epub_markdown import NOTES_HEADER, anchor_matcher, anchor_order, markdown_from_soup, parse
from app.services.epub_markdown import epub_markdown  # noqa: F401  (public: re-exported)

logger = logging.getLogger("echo.epub")

# The next bump must also refresh chapter titles, word counts and minutes when the section
# count is unchanged (today a rebuild only rewrites the text files in that case).
EPUB_VERSION = 1

NOT_READABLE = "This file is not a readable EPUB."
DRM_TEXT = "This EPUB is copy-protected (DRM), so Echo can't read it."
NO_TEXT = "This EPUB has no text Echo can read."

SPLIT_WORDS = 15000  # a contents-less file longer than this is split at its headings
FRONT_MATTER = "Front matter"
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
        elif name == "spine":
            package.toc_id = node.get("toc") or None
            idrefs = [ref.get("idref", "") for ref in node if _local(ref.tag) == "itemref"]
    package.spine = [package.manifest[i].href for i in idrefs if i in package.manifest]
    package.author = ", ".join(creators)


def _words(text: str) -> int:
    return len(text.split())


def _collapse(text: str) -> str:
    return " ".join((text or "").split())


Entry = Tuple[str, str, Optional[str]]  # (title, zip member name, fragment)


def _target(base_file: str, href: str) -> Optional[Tuple[str, Optional[str]]]:
    """Resolves a link found inside the document `base_file`; None for links to nowhere."""
    path, _, fragment = href.strip().partition("#")
    path = unquote(path)
    if not path:
        return None
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base_file), path))
    return name, (unquote(fragment) or None)


def _nav_entries(package: _Package, nav_file: str) -> List[Entry]:
    soup = parse(package.read(nav_file))
    navs = soup.find_all("nav")
    chosen = next((n for n in navs if "toc" in (n.get("epub:type") or "").split()), navs[0] if navs else None)
    top = chosen.find(["ol", "ul"]) if chosen else None
    entries: List[Entry] = []
    for item in top.find_all("li", recursive=False) if top else []:
        own = item.find(["a", "span"], recursive=False)
        first_link = item.find("a", href=True)
        if first_link is None:
            continue
        target = _target(nav_file, first_link["href"])
        if target:
            entries.append((_collapse((own or first_link).get_text(" ")), target[0], target[1]))
    return entries


def _local_children(node: ET.Element, name: str) -> List[ET.Element]:
    return [child for child in node if _local(child.tag) == name]


def _ncx_entries(package: _Package, ncx_file: str) -> List[Entry]:
    root = _parse_xml(package.read(ncx_file))
    entries: List[Entry] = []
    for nav_map in (n for n in root.iter() if _local(n.tag) == "navMap"):
        for point in _local_children(nav_map, "navPoint"):
            label = "".join(t.text or "" for t in _label_texts(point))
            content = _local_children(point, "content")
            target = _target(ncx_file, content[0].get("src", "")) if content else None
            if target:
                entries.append((_collapse(label), target[0], target[1]))
    return entries


def _label_texts(point: ET.Element) -> List[ET.Element]:
    return [t for label in _local_children(point, "navLabel") for t in label.iter() if _local(t.tag) == "text"]


def _contents(package: _Package) -> List[Entry]:
    """Top-level contents entries: the EPUB 3 nav, else the NCX, else none."""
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


class _Pages:
    """Spine files, parsed once each (only those a cut needs)."""

    def __init__(self, package: _Package):
        self.package = package
        self.types = {item.href: item.media_type for item in package.manifest.values()}
        self._soups: Dict[str, Optional[BeautifulSoup]] = {}
        self._orders: Dict[str, dict] = {}

    def soup(self, name: str) -> Optional[BeautifulSoup]:
        if name not in self._soups:
            readable = self.package.has(name) and self.types.get(name, "") in PAGE_TYPES
            try:
                self._soups[name] = parse(self.package.read(name)) if readable else None
            except EpubError:
                self._soups[name] = None  # too large or damaged: this file is skipped
        return self._soups[name]

    def text(self, name: str, start: Optional[str] = None, stop: Optional[str] = None) -> str:
        soup = self.soup(name)
        if soup is None:
            return ""
        return markdown_from_soup(soup, anchor_matcher(start), anchor_matcher(stop))

    def anchors(self, name: str) -> dict:
        if name not in self._orders:
            soup = self.soup(name)
            self._orders[name] = anchor_order(soup) if soup is not None else {}
        return self._orders[name]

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


def _make_section(title: str, markdown: str, ordinal: int, kind: Optional[str] = None) -> Optional[EpubSection]:
    if _words(markdown) < 1:
        return None
    title = _collapse(title) or _first_heading(markdown) or f"Section {ordinal}"
    return EpubSection(title=title, kind=kind or classify_title(title), markdown=markdown)


def _sections_from_entries(package: _Package, entries: List[Entry], pages: _Pages) -> List[EpubSection]:
    spine = package.spine
    index = {}
    for position, name in enumerate(spine):
        index.setdefault(name, position)
    # (spine position, file, fragment, title, anchor position; -1 = top of the file)
    usable: List[Tuple[int, str, Optional[str], str, int]] = []
    for title, name, fragment in entries:
        if name not in index or not package.has(name):
            continue  # a file that is not in the book (or its reading order)
        where = pages.anchors(name).get(fragment) if fragment is not None else None
        if where is None:
            fragment = None  # unknown id: the section starts at the file's top
        usable.append((index[name], name, fragment, title, -1 if where is None else where))
    usable.sort(key=lambda item: (item[0], item[4]))  # stable: contents order breaks ties
    merged: List[Tuple[int, str, Optional[str], str, int]] = []
    for item in usable:
        if merged and (merged[-1][0], merged[-1][4]) == (item[0], item[4]):
            if not merged[-1][3] and item[3]:
                merged[-1] = item
            continue  # same place: one section, so no text is shown twice
        merged.append(item)
    if not merged:
        return []

    sections: List[EpubSection] = []
    first_pos, first_name, first_fragment, _, _ = merged[0]
    lead = [pages.text(name) for name in spine[:first_pos]]
    if first_fragment is not None:
        lead.append(pages.text(first_name, stop=first_fragment))
    front = _make_section(FRONT_MATTER, _join(lead), 1, KIND_FRONT)
    if front:
        sections.append(front)

    for number, (position, name, fragment, title, _) in enumerate(merged):
        nxt = merged[number + 1] if number + 1 < len(merged) else None
        parts: List[str] = []
        if nxt and nxt[0] == position:
            parts.append(pages.text(name, fragment, nxt[2]))
        else:
            parts.append(pages.text(name, fragment))
            end = nxt[0] if nxt else len(spine)
            parts.extend(pages.text(spine[p]) for p in range(position + 1, end))
            if nxt and nxt[2] is not None:
                parts.append(pages.text(nxt[1], stop=nxt[2]))
        section = _make_section(title, _join(parts), len(sections) + 1)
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
        text = markdown_from_soup(soup)
        if _words(text) < 1:
            continue
        points = _split_points(soup) if _words(text) > SPLIT_WORDS else []
        if points:
            for number, heading in enumerate(points):
                start = None if number == 0 else (lambda tag, h=heading: tag is h)
                stop = None if number + 1 == len(points) else (lambda tag, h=points[number + 1]: tag is h)
                section = _make_section(
                    _collapse(heading.get_text(" ")), markdown_from_soup(soup, start, stop), len(sections) + 1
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
        section = _make_section(title, text, len(sections) + 1)
        if section:
            sections.append(section)
        pages.drop(name)
    return sections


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
        sections = _sections_from_entries(package, _contents(package), pages) or _sections_from_spine(package, pages)
        if not sections:
            raise EpubError(NO_TEXT)
        return EpubBook(
            title=package.title, author=package.author, language=package.language, sections=sections
        )
    finally:
        package.close()
