"""The completeness guard for EPUB books: every word of the book's own pages lands in exactly one section."""
import json
import re
import os

from app.services.epub_book import EpubSection, guard_sections, read_epub
from app.services.epub_markdown import HTML_BLOCK_SEP
from tests.epub_samples import make_epub

P1 = "The first chapter opens on a cold morning in the old town by the river."
P2 = "Nobody in the town had ever seen a ship as large as the one that came that day."
P3 = "The second chapter begins when the captain walks up the hill to the castle gate."
P4 = "At the gate he waits for a long time before anybody comes out to meet him."


def _section(title, paras, files=("a",)):
    md = "\n\n".join(paras)
    html = HTML_BLOCK_SEP.join(f"<p>{p}</p>" for p in paras)
    return EpubSection(title=title, kind="chapter", markdown=md, html=html, files=tuple(files))


def test_complete_book_has_nothing_to_do():
    sections = [_section("One", [P1, P2]), _section("Two", [P3, P4], files=("b",))]
    guard_sections(sections, [("a", "\n\n".join([P1, P2])), ("b", "\n\n".join([P3, P4]))])
    assert sections[0].markdown == "\n\n".join([P1, P2])
    assert sections[0].record["not_lost"] == 1.0 and sections[0].record["gaps_repaired"] == 0


def test_epub_text_outside_any_section_put_back():
    sections = [_section("One", [P1]), _section("Two", [P3, P4], files=("b",))]  # the cut lost P2
    guard_sections(sections, [("a", "\n\n".join([P1, P2])), ("b", "\n\n".join([P3, P4]))])
    assert sections[0].markdown == "\n\n".join([P1, P2])
    assert sections[0].html.split(HTML_BLOCK_SEP) == [f"<p>{P1}</p>", f"<p>{P2}</p>"]
    assert sections[0].record["gaps_repaired"] == 1
    assert sections[1].markdown == "\n\n".join([P3, P4])


def test_epub_text_in_two_sections_kept_once():
    sections = [_section("One", [P1, P2]), _section("Two", [P2, P3, P4], files=("a", "b"))]  # P2 cut into both
    guard_sections(sections, [("a", "\n\n".join([P1, P2])), ("b", "\n\n".join([P3, P4]))])
    assert sections[0].markdown == "\n\n".join([P1, P2])
    assert sections[1].markdown == "\n\n".join([P3, P4])
    assert sections[1].html.split(HTML_BLOCK_SEP) == [f"<p>{P3}</p>", f"<p>{P4}</p>"]
    assert sections[1].record["duplicates_removed"] == 1


def test_text_the_book_repeats_is_not_a_duplicate():
    sections = [_section("One", [P1, P2]), _section("Two", [P2, P3], files=("b",))]  # the book prints P2 twice
    guard_sections(sections, [("a", "\n\n".join([P1, P2])), ("b", "\n\n".join([P2, P3]))])
    assert sections[1].markdown == "\n\n".join([P2, P3])


def test_picture_lines_are_not_words():
    sections = [_section("One", [P1, "<!-- echo:epubimage images/a.png -->", P2])]
    guard_sections(sections, [("a", "\n\n".join([P1, "<!-- echo:epubimage images/a.png -->", P2]))])
    assert sections[0].record["gaps_found"] == 0


HALF_TITLE = ('<section epub:type="halftitlepage"><h2 epub:type="title">The Big Book</h2>'
              '<p epub:type="subtitle">A Tale of Many Long Days and Nights</p></section>')


def test_real_epub_half_title_and_hidden_text_are_not_gaps(tmp_path):
    files = {
        "h.xhtml": f'<html><body epub:type="frontmatter">{HALF_TITLE}</body></html>',
        "c1.xhtml": f"<html><body><h2>One</h2><p>{P1}</p><p hidden=''>Secret words the book hides from all readers.</p>"
                    f"<p>{P2}</p></body></html>",
        "c2.xhtml": f"<html><body><h2>Two</h2><p>{P3}</p><p>{P4}</p></body></html>",
    }
    nav = ("<nav epub:type='toc'><ol><li><a href='h.xhtml'>The Big Book</a><ol><li><a href='c1.xhtml'>One</a></li>"
           "<li><a href='c2.xhtml'>Two</a></li></ol></li></ol></nav>")
    book = read_epub(make_epub(str(tmp_path / "b.epub"), files=files, nav=nav, ncx=None,
                               spine=["h.xhtml", "c1.xhtml", "c2.xhtml"]))
    assert [s.record["gaps_found"] for s in book.sections] == [0, 0]
    assert all(s.record["not_lost"] == 1.0 for s in book.sections)


def test_epub_record_written(tmp_path):
    from app.models import Chapter
    from app.services.docling_service import DoclingService
    from app.services.epub_ingest import ChapterText, write_texts

    svc = DoclingService(storage_dir=str(tmp_path))
    text = ChapterText(P1, f"<p>{P1}</p>")
    text.record = {"version": 1, "not_lost": 1.0}
    chapter = Chapter(id="bk_ch_1", index=1, title="One", start_page=1, end_page=1, word_count=14,
                      estimated_listening_minutes=0.1, preview_text=P1)
    write_texts(svc, "bk", [chapter], [text])
    path = svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")
    assert os.path.exists(path) and json.load(open(path))["not_lost"] == 1.0


def test_restored_text_keeps_markdown_and_html_in_step():
    # The lost words sat in the middle of a paragraph: they become a block of their own in both.
    full = "The captain said that the old ship would sail at dawn and that every man must be ready by then."
    cut = "The captain said that the old ship would be ready by then."
    sections = [_section("One", [P1, cut, P2])]
    guard_sections(sections, [("a", "\n\n".join([P1, full, P2]))])
    md_blocks = sections[0].markdown.split("\n\n")
    html_blocks = sections[0].html.split(HTML_BLOCK_SEP)
    assert len(md_blocks) == len(html_blocks)
    assert [re.sub(r"<[^>]+>", "", h) for h in html_blocks] == md_blocks


def test_duplicate_with_inline_tags_is_removed_from_html_too():
    styled = "<p>Nobody in the town had <em>ever</em> seen a sh<span>ip</span> as large as the one that came that day.</p>"
    one = _section("One", [P1, P2])
    two = EpubSection(title="Two", kind="chapter", markdown="\n\n".join([P2, P3, P4]),
                      html=HTML_BLOCK_SEP.join([styled, f"<p>{P3}</p>", f"<p>{P4}</p>"]), files=("a", "b"))
    guard_sections([one, two], [("a", "\n\n".join([P1, P2])), ("b", "\n\n".join([P3, P4]))])
    assert two.markdown == "\n\n".join([P3, P4])
    assert two.html.split(HTML_BLOCK_SEP) == [f"<p>{P3}</p>", f"<p>{P4}</p>"]
