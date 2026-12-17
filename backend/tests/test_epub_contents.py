"""EPUB contents pages: found by their links (any book), front matter, a clickable list (user, 2026-12-02)."""
from app.services import epub_ingest
from app.services.epub_book import read_epub
from app.services.epub_markdown import HTML_BLOCK_SEP
from tests.epub_samples import make_epub

TITLE = "<html><body><p>MY BOOK</p><p>A NOVEL.</p></body></html>"
CONTENTS = (
    "<html><head><style>.wrap .lic { display: none }</style></head><body>"
    "<p><b>MY BOOK</b></p><p>A NOVEL. IN TWO VOLUMES.</p><p>London: 1817.</p>"
    "<h2>Volume 1</h2><ul>"
    '<li><a href="ch1.xhtml">Chapter 1</a></li>'
    '<li><a href="ch2.xhtml#start">Chapter 2</a></li>'
    '<li><a href="ch3.xhtml">Chapter 3</a></li>'
    '<li><a href="ch1.xhtml#s2">1.2 A section</a></li>'
    "</ul>"
    '<p>From <a href="https://example.org/source">the web</a>.</p>'
    '<div class="wrap"><p><span class="lic">Public domain</span><span class="lic">false</span></p></div>'
    '<p style="display: none">Hidden inline</p><p hidden="">Hidden attribute</p>'
    "</body></html>"
)
CH1 = ("<html><body><h1>Chapter 1</h1><p>It is a truth universally acknowledged that a single man must want a wife.</p>"
       '<h2 id="s2">1.2 A section</h2><p>Words of the section that starts part way into the chapter.</p></body></html>')
CH2 = ('<html><body><p>Preface words before the chapter start.</p><h1 id="start">Chapter 2</h1>'
       '<p>Mr. Bennet was among the earliest of those who waited on Mr. Bingley, see the '
       '<a href="ch3.xhtml">next chapter</a> for more of the long story that follows here.</p></body></html>')
CH3 = "<html><body><h1>Chapter 3</h1><p>Not all that Mrs. Bennet could ask on the subject was enough.</p></body></html>"

NAV = (
    '<html xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>'
    '<li><a href="title.xhtml">Title page</a></li>'
    '<li><a href="contents.xhtml">My Book</a></li>'
    '<li><a href="ch1.xhtml">Chapter 1</a></li>'
    '<li><a href="ch2.xhtml#start">Chapter 2</a></li>'
    '<li><a href="ch3.xhtml">Chapter 3</a></li>'
    "</ol></nav></body></html>"
)


def _book(tmp_path):
    return make_epub(tmp_path / "toc.epub", title="My Book",
                     files={"title.xhtml": TITLE, "contents.xhtml": CONTENTS, "ch1.xhtml": CH1, "ch2.xhtml": CH2,
                            "ch3.xhtml": CH3},
                     nav=NAV, spine=["title.xhtml", "contents.xhtml", "ch1.xhtml", "ch2.xhtml", "ch3.xhtml"])


def test_a_contents_page_is_front_matter_so_the_real_chapter_1_is_number_1(tmp_path):
    sections = read_epub(_book(tmp_path)).sections
    assert [(s.title, s.kind) for s in sections] == [
        ("Title page", "front"), ("My Book", "front"), ("Chapter 1", "chapter"), ("Chapter 2", "chapter"), ("Chapter 3", "chapter")]
    _meta, chapters, _texts = epub_ingest.build_book(_book(tmp_path), "0123456789abcdef", "toc.epub")
    assert [c.chapter_number for c in chapters] == [None, None, 1, 2, 3]


def test_contents_links_open_the_right_chapters(tmp_path):
    contents = read_epub(_book(tmp_path)).sections[1].html
    assert '<a data-echo-chapter="3">Chapter 1</a>' in contents
    assert '<a data-echo-chapter="4">Chapter 2</a>' in contents  # a link into the middle of a page: that chapter
    assert '<a data-echo-chapter="5">Chapter 3</a>' in contents
    assert "From the web." in contents and "https://" not in contents and "href" not in contents  # outside links: text only


def test_a_chapter_with_a_link_or_two_stays_a_chapter(tmp_path):
    ch2 = read_epub(_book(tmp_path)).sections[3]
    assert ch2.kind == "chapter" and '<a data-echo-chapter="5">next chapter</a>' in ch2.html


def test_text_the_book_hides_is_left_out(tmp_path):
    contents = read_epub(_book(tmp_path)).sections[1]
    for hidden in ("Public domain", "false", "Hidden inline", "Hidden attribute"):
        assert hidden not in contents.html and hidden not in contents.markdown


def test_a_long_chapter_with_a_list_of_links_stays_a_chapter(tmp_path):
    prose = "<p>" + " ".join(["word"] * 400) + "</p>"
    chapter = (f"<html><body><h1>Chapter 4</h1>{prose}<p>See also:</p><ul>"
               '<li><a href="ch1.xhtml">Chapter 1</a></li><li><a href="ch2.xhtml">Chapter 2</a></li>'
               '<li><a href="ch3.xhtml">Chapter 3</a></li></ul></body></html>')
    path = make_epub(tmp_path / "long.epub", title="My Book",
                     files={"ch1.xhtml": CH1, "ch2.xhtml": CH2, "ch3.xhtml": CH3, "ch4.xhtml": chapter},
                     spine=["ch1.xhtml", "ch2.xhtml", "ch3.xhtml", "ch4.xhtml"])
    assert [s.kind for s in read_epub(path).sections] == ["chapter"] * 4


def test_contents_items_with_a_note_after_the_link_still_count(tmp_path):
    # "Chapter 34 (also Volume 2: Chapter 1)": a link, then words about it.
    page = ("<html><body>" + "<p>" + " ".join(["title"] * 120) + "</p><ul>"
            + "".join(f'<li><a href="ch{n}.xhtml">Chapter {n}</a> (also Volume 2: Chapter {n})</li>' for n in (1, 2, 3))
            + "</ul></body></html>")
    path = make_epub(tmp_path / "notes.epub", title="My Book",
                     files={"toc.xhtml": page, "ch1.xhtml": CH1, "ch2.xhtml": CH2, "ch3.xhtml": CH3},
                     spine=["toc.xhtml", "ch1.xhtml", "ch2.xhtml", "ch3.xhtml"])
    assert [s.kind for s in read_epub(path).sections] == ["front", "chapter", "chapter", "chapter"]


def test_a_link_to_a_section_inside_a_chapter_names_the_block_to_scroll_to(tmp_path):
    sections = read_epub(_book(tmp_path)).sections
    contents, chapter1 = sections[1].html, sections[2].html
    # "1.2 A section" is the third block of Chapter 1 (heading, paragraph, section heading).
    assert '<a data-echo-chapter="3" data-echo-block="2">1.2 A section</a>' in contents
    assert chapter1.split(HTML_BLOCK_SEP)[2] == "<h2>1.2 A section</h2>"
    # A link to where a chapter starts opens it at the top: no block.
    assert '<a data-echo-chapter="4">Chapter 2</a>' in contents
    assert all("data-ids" not in s.html for s in sections)  # the notes used to find blocks are not kept


def test_a_link_to_a_page_in_the_middle_of_a_chapter_scrolls_to_that_page(tmp_path):
    # Textbooks often keep each section in its own page; the contents link names the page, not an id.
    nav = ('<html xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>'
           '<li><a href="contents.xhtml">Contents</a></li><li><a href="ch1.xhtml">Chapter 1</a></li>'
           '<li><a href="ch2.xhtml">Chapter 2</a></li></ol></nav></body></html>')
    contents = ('<html><body><ul><li><a href="ch1.xhtml">Chapter 1</a></li><li><a href="sec1-2.xhtml">1.2 Next part</a></li>'
                '<li><a href="ch2.xhtml">Chapter 2</a></li></ul></body></html>')
    section = "<html><body><h2>1.2 Next part</h2><p>The section's own page, inside Chapter 1.</p></body></html>"
    path = make_epub(tmp_path / "pages.epub", title="My Book",
                     files={"contents.xhtml": contents, "ch1.xhtml": CH1, "sec1-2.xhtml": section, "ch2.xhtml": CH3},
                     nav=nav, spine=["contents.xhtml", "ch1.xhtml", "sec1-2.xhtml", "ch2.xhtml"])
    sections = read_epub(path).sections
    blocks = sections[1].html.split(HTML_BLOCK_SEP)
    k = next(i for i, b in enumerate(blocks) if b == "<h2>1.2 Next part</h2>")
    assert f'<a data-echo-chapter="2" data-echo-block="{k}">1.2 Next part</a>' in sections[0].html
    assert '<a data-echo-chapter="2">Chapter 1</a>' in sections[0].html  # the chapter's own first page: the top


def test_preface_and_about_the_authors_take_no_chapter_number(tmp_path):
    """Research Methods in Psychology: "About the Authors of the Current Edition" and "Preface" came before
    "The Science of Psychology", which then showed as Chapter 3 (user, 2026-12-17). Named sections keep their
    place but no number; the first real chapter is 1."""
    body = "<html><body><h1>{0}</h1><p>Some words of {0} to read here.</p></body></html>"
    names = ["About the Authors of the Current Edition", "Preface", "The Science of Psychology",
             "Overview of the Scientific Method", "Epilogue"]
    files = {f"s{i}.xhtml": body.format(n) for i, n in enumerate(names)}
    nav = ('<html xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>'
           + "".join(f'<li><a href="s{i}.xhtml">{n}</a></li>' for i, n in enumerate(names)) + "</ol></nav></body></html>")
    path = make_epub(tmp_path / "rm.epub", title="Research Methods", files=files, nav=nav, spine=list(files))
    _meta, chapters, _texts = epub_ingest.build_book(path, "0123456789abcdef", "rm.epub")
    assert [(c.title, c.chapter_number) for c in chapters] == [
        ("About the Authors of the Current Edition", None), ("Preface", None), ("The Science of Psychology", 1),
        ("Overview of the Scientific Method", 2), ("Epilogue", None)]
    assert chapters[0].kind == "front"
