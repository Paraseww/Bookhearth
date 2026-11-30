"""Reads an EPUB directly: a zip of web pages with its own contents list.

Only the standard library is used for the zip and XML (no AGPL EPUB library).
`open_epub` guards the zip, refuses copy-protected books and reads the package
(metadata, manifest, spine). `read_epub` returns the book's details.
"""
import posixpath
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import unquote
from xml.etree import ElementTree as ET

EPUB_VERSION = 1

NOT_READABLE = "This file is not a readable EPUB."
DRM_TEXT = "This EPUB is copy-protected (DRM), so Echo can't read it."
NO_TEXT = "This EPUB has no text Echo can read."

MAX_ENTRIES = 5000
MAX_UNPACKED = 200 * 1024 * 1024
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


def read_epub(path) -> EpubBook:
    package = open_epub(path)
    try:
        return EpubBook(title=package.title, author=package.author, language=package.language, sections=[])
    finally:
        package.close()
