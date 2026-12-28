"""EPUB chapters keep their own HTML (cleaned, never the book's CSS) for the reader (user, 2026-12-02)."""
import os

from bs4 import BeautifulSoup

from app.services import epub_ingest
from app.services.epub_book import read_epub
from app.services.epub_markdown import HTML_BLOCK_SEP, clean_html
from tests.epub_samples import make_epub
from tests.test_epub_pictures import _png


def _clean(html: str) -> str:
    return clean_html(BeautifulSoup(f"<html><body>{html}</body></html>", "lxml").body.contents[0])


def test_cleaning_keeps_the_book_s_emphasis_and_tables_but_nothing_that_runs_or_styles():
    out = _clean('<p class="x" style="color:red" onclick="steal()">A <em>very</em> <b>bold</b> '
                 '<a href="http://evil.example">link</a><script>alert(1)</script><span style="x">word</span></p>')
    assert out == "<p>A <em>very</em> <b>bold</b> linkword</p>"
    table = _clean('<table border="1"><tr><th colspan="3" style="x">Who is affected?</th></tr>'
                   '<tr><td rowspan="2">Moral</td><td colspan="999">x</td><td onmouseover="x">y</td></tr></table>')
    assert '<th colspan="3">Who is affected?</th>' in table
    assert '<td rowspan="2">Moral</td>' in table and "<td>x</td>" in table  # an absurd span is dropped
    assert "style" not in table and "border" not in table and "onmouseover" not in table
    assert _clean('<ol start="4" type="i"><li>four</li></ol>') == '<ol start="4"><li>four</li></ol>'
    assert _clean("<style>p{color:red}</style>") == ""
    assert _clean('<iframe src="http://x"></iframe>') == ""


CHAPTER = (
    "<html><head><style>p { font-family: Comic Sans; }</style></head><body>"
    "<h1>Chapter 1</h1>"
    '<p>The <em>Beagle</em> sailed at <span class="sc">dawn</span>.<a epub:type="noteref" href="#n1">1</a></p>'
    '<div class="poem"><p>Line one,<br/>line two.</p></div>'
    '<table><tr><th colspan="2">Who</th></tr><tr><td>a</td><td>b</td></tr></table>'
    '<figure><img src="images/map.png" alt="A map"/><figcaption>Figure 1. The map.</figcaption></figure>'
    "<ul><li>first <strong>point</strong></li><li>second</li></ul>"
    '<aside epub:type="footnote" id="n1"><p>A note about the ship.</p></aside>'
    "</body></html>"
)


def _book(tmp_path):
    return make_epub(tmp_path / "html.epub", files={"ch1.xhtml": CHAPTER}, spine=["ch1.xhtml"],
                     extra={"OEBPS/images/map.png": _png(400, 300)})


def test_a_section_carries_its_cleaned_html_blocks(tmp_path):
    section = read_epub(_book(tmp_path)).sections[0]
    blocks = section.html.split(HTML_BLOCK_SEP)
    assert blocks[0] == "<h2>Chapter 1</h2>"
    assert blocks[1] == "<p>The <em>Beagle</em> sailed at dawn.1</p>"
    assert blocks[2] == "<p>Line one,<br/>line two.</p>"
    assert blocks[3].startswith("<table>") and '<th colspan="2">Who</th>' in blocks[3]
    assert blocks[4].startswith("<!-- echo:epubimage ") and "images/map.png" in blocks[4]
    assert blocks[5] == '<p data-align="center" data-size="sm">Figure 1. The map.</p>'
    assert blocks[6] == "<ul><li>first <strong>point</strong></li><li>second</li></ul>"
    assert blocks[-2:] == ["<h3>Notes</h3>", "<p>A note about the ship.</p>"]
    assert "Comic Sans" not in section.html and "class=" not in section.html and "style" not in section.html
    # The text Echo reads aloud is unchanged: plain words, no tags.
    assert "<em>" not in section.markdown and "The Beagle sailed at dawn." in section.markdown


def test_the_html_is_stored_next_to_the_text_with_pictures_in_place(tmp_path):
    from app import deps
    from app.services import formula_images as fi
    path = _book(tmp_path)
    _meta, chapters, texts = epub_ingest.build_book(path, "0123456789abcdef", "html.epub")
    epub_ingest.write_texts(deps.docling_service, "0123456789abcdef", chapters, texts, epub_path=path)
    try:
        blocks = epub_ingest.read_html(deps.docling_service, "0123456789abcdef", chapters[0].id)
        assert blocks[0] == "<h2>Chapter 1</h2>"
        picture = fi.parse_figure(blocks[4])
        assert picture is not None and picture[1] == "picture"
        assert os.path.exists(os.path.join(deps.docling_service.cache_dir, picture[0]))
        assert not any("echo:epubimage" in b for b in blocks)
    finally:
        deps.docling_service.purge_book("0123456789abcdef")


def test_no_html_for_a_chapter_that_has_none(tmp_path):
    from app import deps
    assert epub_ingest.read_html(deps.docling_service, "0123456789abcdef", "0123456789abcdef_ch_9") is None


TITLE_PAGE = (
    "<html><head><style>.wst-center { text-align: center; margin: 0 auto } .tiny { font-size: 0.7em }</style></head>"
    '<body><div class="wst-center">'
    '<p><span style="font-size:144%;"><b>PRIDE</b></span></p>'
    '<p><span style="font-size:69%;">AND</span></p>'
    '<p><span class="tiny">BY THE</span> AUTHOR</p>'
    "</div>"
    '<p style="text-align: right">London, 1817.</p>'
    '<p data-echo-align="javascript" data-echo-size="huge">A plain paragraph of the story.</p>'
    "</body></html>"
)


def test_the_book_s_alignment_and_line_sizes_are_kept_but_nothing_else(tmp_path):
    path = make_epub(tmp_path / "title.epub", files={"t.xhtml": TITLE_PAGE}, spine=["t.xhtml"])
    blocks = read_epub(path).sections[0].html.split(HTML_BLOCK_SEP)
    assert blocks == [
        '<p data-align="center" data-size="lg"><b>PRIDE</b></p>',
        '<p data-align="center" data-size="sm">AND</p>',
        '<p data-align="center">BY THE AUTHOR</p>',  # a size on part of the line only: no size for the line
        '<p data-align="right">London, 1817.</p>',
        "<p>A plain paragraph of the story.</p>",  # the book's own data-echo-* values are never trusted
    ]
