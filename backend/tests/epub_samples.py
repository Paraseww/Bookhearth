"""Builds small EPUB files in code, so no binary fixtures live in the repo."""
import zipfile
from typing import Dict, List, Optional, Sequence
from urllib.parse import quote
from xml.sax.saxutils import escape

OPF_DIR = "OEBPS"

CONTAINER = (
    '<?xml version="1.0"?>'
    '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="{opf}" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def make_epub(
    path,
    *,
    title: str = "Sample",
    creators: Sequence[str] = ("Jane Doe",),
    files: Dict[str, str],
    nav: Optional[str] = None,
    ncx: Optional[str] = None,
    spine: List[str],
    extra: Optional[Dict[str, bytes]] = None,
    mimetype: bool = True,
    opf_dir: str = OPF_DIR,
) -> str:
    """Writes a minimal valid EPUB. `files`, `spine` entries and `nav`/`ncx` names are
    relative to the OPF folder. `extra` holds raw zip entries (exact names)."""
    prefix = f"{opf_dir}/" if opf_dir else ""
    manifest = []
    ids = {}
    for index, name in enumerate(files):
        ids[name] = f"item{index}"
        manifest.append(
            f'<item id="item{index}" href="{quote(name)}" media-type="application/xhtml+xml"/>'
        )
    if nav is not None:
        manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
    if ncx is not None:
        manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
    itemrefs = "".join(f'<itemref idref="{ids[name]}"/>' for name in spine)
    creator_xml = "".join(f"<dc:creator>{escape(c)}</dc:creator>" for c in creators)
    toc_attr = ' toc="ncx"' if ncx is not None else ""
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{escape(title)}</dc:title>{creator_xml}"
        "<dc:language>en</dc:language><dc:identifier id=\"id\">urn:test</dc:identifier></metadata>"
        f"<manifest>{''.join(manifest)}</manifest>"
        f"<spine{toc_attr}>{itemrefs}</spine></package>"
    )
    opf_path = f"{prefix}content.opf"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        if mimetype:
            z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER.format(opf=opf_path))
        z.writestr(opf_path, opf)
        for name, body in files.items():
            z.writestr(prefix + name, body)
        if nav is not None:
            z.writestr(prefix + "nav.xhtml", nav)
        if ncx is not None:
            z.writestr(prefix + "toc.ncx", ncx)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return str(path)
