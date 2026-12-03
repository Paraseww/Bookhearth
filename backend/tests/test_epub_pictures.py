"""EPUB pictures: the book's own image files, shown where the text has them (user, 2026-12-02)."""
import io
import os

from PIL import Image

from app.services import epub_ingest, formula_images as fi
from app.services.epub_book import read_epub
from tests.epub_samples import make_epub


def _png(w, h, colour=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, format="PNG")
    return buf.getvalue()


def _jpg(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (20, 90, 160)).save(buf, format="JPEG")
    return buf.getvalue()


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100"><rect width="200" height="100" fill="teal"/></svg>'

CHAPTER = (
    "<html><body><h1>Chapter 1</h1><p>Text one.</p>"
    '<figure><img src="images/map.png" alt="A map"/><figcaption>Figure 1. The map.</figcaption></figure>'
    '<p>An inline <img src="images/icon.png"/> icon inside a sentence.</p>'
    '<p><img src="images/plate.jpg"/></p>'
    '<div><img src="images/tiny.png"/></div>'
    '<p><img src="images/cover.png"/></p>'
    '<p><img src="images/missing.png"/></p>'
    '<p><img src="images/diagram.svg"/></p>'
    "<p>Text two.</p></body></html>"
)
COVER_PAGE = '<html><body><img src="images/cover.png" alt="Cover"/></body></html>'


def _book(tmp_path):
    images = {
        "OEBPS/images/map.png": _png(400, 300),
        "OEBPS/images/icon.png": _png(16, 16),
        "OEBPS/images/plate.jpg": _jpg(500, 700),
        "OEBPS/images/tiny.png": _png(10, 10),
        "OEBPS/images/cover.png": _png(600, 900, (10, 10, 10)),
        "OEBPS/images/diagram.svg": SVG,
    }
    path = make_epub(tmp_path / "pics.epub", files={"cover.xhtml": COVER_PAGE, "ch1.xhtml": CHAPTER},
                     spine=["cover.xhtml", "ch1.xhtml"], extra=images)
    _mark_cover(path)
    return path


def _mark_cover(path):
    """Declares images/cover.png as the book's cover image in the OPF (EPUB 3 manifest property)."""
    import zipfile
    with zipfile.ZipFile(path) as z:
        entries = {n: z.read(n) for n in z.namelist()}
    opf = next(n for n in entries if n.endswith(".opf"))
    entries[opf] = entries[opf].replace(
        b"</manifest>", b'<item id="cov" href="images/cover.png" media-type="image/png" properties="cover-image"/></manifest>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")
        for n, data in entries.items():
            if n != "mimetype":
                z.writestr(n, data)


def test_a_page_that_is_only_a_picture_is_still_not_a_chapter(tmp_path):
    book = read_epub(_book(tmp_path))
    assert len(book.sections) == 1  # the cover page stays out, so chapter ids never shift


def test_pictures_standing_on_their_own_are_kept_in_place(tmp_path):
    text = read_epub(_book(tmp_path)).sections[0].markdown
    assert text.index("Text one.") < text.index("images/map.png") < text.index("Figure 1. The map.")
    assert text.index("images/plate.jpg") < text.index("Text two.")
    assert "images/icon.png" not in text  # inside a sentence: left out, the sentence stays whole
    assert "An inline icon inside a sentence." in " ".join(text.split())


def test_writing_the_text_copies_the_pictures_out_of_the_book(tmp_path, monkeypatch):
    from app import deps
    path = _book(tmp_path)
    _meta, chapters, texts = epub_ingest.build_book(path, "0123456789abcdef", "pics.epub")
    epub_ingest.write_texts(deps.docling_service, "0123456789abcdef", chapters, texts, epub_path=path)
    text = deps.docling_service.get_cached_markdown("0123456789abcdef", chapters[0].id)
    try:
        figures = [fi.parse_figure(b) for b in text.split("\n\n") if fi.parse_figure(b)]
        names = [n for n, _ in figures]
        assert [k for _, k in figures] == ["picture"] * 3  # map, plate, diagram
        assert names[0].endswith(".png") and names[1].endswith(".jpg") and names[2].endswith(".svg")
        assert all(fi.NAME.match(n) and n.startswith("0123456789abcdef_figure_") for n in names)
        for n in names:
            assert os.path.exists(os.path.join(deps.docling_service.cache_dir, n))
        assert "echo:epubimage" not in text  # no placeholder left: tiny, cover and missing ones are dropped
        assert text.index("Text one.") < text.index(names[0]) < text.index("Figure 1. The map.")
    finally:
        deps.docling_service.purge_book("0123456789abcdef")


def test_word_counts_ignore_picture_placeholders(tmp_path):
    _meta, chapters, texts = epub_ingest.build_book(_book(tmp_path), "0123456789abcdef", "pics.epub")
    import re
    assert "echo:epubimage" in texts[0]
    assert chapters[0].word_count == len(re.sub(r"<!--.*?-->", " ", texts[0]).split())


def test_picture_route_serves_jpg_and_svg_safely(tmp_path, user_client, sample_pdf, monkeypatch):
    from app import deps
    from tests.test_private_books import _upload, shelf
    shelf.__wrapped__(tmp_path, monkeypatch)
    a = user_client("a@example.com")
    body, _ = _upload(a, sample_pdf)
    book_id = body["book"]["book_id"]
    files = {f"{book_id}_figure_0123456789abcdef.jpg": _jpg(20, 20), f"{book_id}_figure_0123456789abcdef.svg": SVG}
    for name, data in files.items():
        with open(os.path.join(deps.docling_service.cache_dir, name), "wb") as f:
            f.write(data)
    try:
        jpg = a.get(f"/api/books/{book_id}/formulas/{book_id}_figure_0123456789abcdef.jpg")
        assert jpg.status_code == 200 and jpg.headers["content-type"] == "image/jpeg"
        svg = a.get(f"/api/books/{book_id}/formulas/{book_id}_figure_0123456789abcdef.svg")
        assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
        assert "default-src 'none'" in svg.headers["content-security-policy"]  # opened directly, it runs nothing
    finally:
        for name in files:
            os.remove(os.path.join(deps.docling_service.cache_dir, name))
