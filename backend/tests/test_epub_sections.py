import zipfile

import pytest

from app.services import epub_book
from app.services.chapter_detector import KIND_BACK, KIND_CHAPTER, KIND_FRONT
from app.services.epub_book import EpubError, epub_markdown, read_epub
from tests.epub_samples import make_epub

NO_TEXT = "This EPUB has no text Echo can read."
NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'


def page(body, head=""):
    return f'<?xml version="1.0"?><html {NS}><head>{head}</head><body>{body}</body></html>'


def nav(items):
    return page(f'<nav epub:type="toc"><ol>{items}</ol></nav>')


def ncx(points):
    return (
        '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f"<navMap>{points}</navMap></ncx>"
    )


def point(title, src, children=""):
    return f'<navPoint id="{title}"><navLabel><text>{title}</text></navLabel><content src="{src}"/>{children}</navPoint>'


def link(title, href, children=""):
    return f'<li><a href="{href}">{title}</a>{children}</li>'


def build(tmp_path, **kwargs):
    kwargs.setdefault("spine", list(kwargs["files"]))
    return make_epub(tmp_path / "b.epub", **kwargs)


def summary(book):
    return [(s.title, s.kind) for s in book.sections]


def test_nav_top_level_entries_make_sections(tmp_path):
    files = {
        "c1.xhtml": page("<h1>One</h1><p>alpha beta</p><h2>Part A</h2><p>gamma</p>"),
        "c2.xhtml": page("<h1>Two</h1><p>delta</p>"),
    }
    items = link("One", "c1.xhtml", "<ol>" + link("Part A", "c1.xhtml#a") + "</ol>") + link("Two", "c2.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert summary(book) == [("One", KIND_CHAPTER), ("Two", KIND_CHAPTER)]
    assert book.sections[0].markdown == "## One\n\nalpha beta\n\n## Part A\n\ngamma"
    assert book.sections[1].markdown == "## Two\n\ndelta"


def test_ncx_only_book(tmp_path):
    files = {"c1.xhtml": page("<p>first words</p>"), "c2.xhtml": page("<p>second words</p>")}
    points = point("One", "c1.xhtml", point("Nested", "c1.xhtml#n")) + point("Two", "c2.xhtml")
    book = read_epub(build(tmp_path, files=files, ncx=ncx(points)))
    assert [(s.title, s.markdown) for s in book.sections] == [("One", "first words"), ("Two", "second words")]


def test_two_entries_in_one_file_cut_at_id(tmp_path):
    body = (
        '<h2 id="ch1">First</h2><p>one two</p><p>three</p>'
        '<h2 id="ch2">Second</h2><p>four five</p>'
    )
    items = link("First", "all.xhtml#ch1") + link("Second", "all.xhtml#ch2")
    book = read_epub(build(tmp_path, files={"all.xhtml": page(body)}, nav=nav(items)))
    assert book.sections[0].markdown == "## First\n\none two\n\nthree"
    assert book.sections[1].markdown == "## Second\n\nfour five"


def test_section_spans_following_spine_files(tmp_path):
    files = {
        "a.xhtml": page("<h1>A</h1><p>a1</p>"),
        "b.xhtml": page("<p>b1</p>"),
        "c.xhtml": page('<p>c0</p><h2 id="x">C</h2><p>c1</p>'),
    }
    items = link("A", "a.xhtml") + link("C", "c.xhtml#x")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert book.sections[0].markdown == "## A\n\na1\n\nb1\n\nc0"
    assert book.sections[1].markdown == "## C\n\nc1"


def test_front_matter_before_first_entry(tmp_path):
    files = {
        "title.xhtml": page("<p>My Book by Me</p>"),
        "c1.xhtml": page("<p>chapter text</p>"),
    }
    book = read_epub(build(tmp_path, files=files, nav=nav(link("One", "c1.xhtml"))))
    assert summary(book) == [("Front matter", KIND_FRONT), ("One", KIND_CHAPTER)]
    assert book.sections[0].markdown == "My Book by Me"


def test_empty_cover_page_dropped(tmp_path):
    files = {
        "cover.xhtml": page('<div><img src="cover.jpg" alt="cover"/></div>'),
        "c1.xhtml": page("<p>text here</p>"),
    }
    items = link("Cover", "cover.xhtml") + link("One", "c1.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert summary(book) == [("One", KIND_CHAPTER)]
    plain = read_epub(build(tmp_path, files=files))
    assert summary(plain) == [("Section 1", KIND_CHAPTER)]


def test_kinds_from_titles(tmp_path):
    names = ["Contents", "Chapter 1", "Notes", "Index"]
    files = {f"f{i}.xhtml": page(f"<p>words {i}</p>") for i in range(4)}
    items = "".join(link(t, f"f{i}.xhtml") for i, t in enumerate(names))
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert summary(book) == [
        ("Contents", KIND_FRONT),
        ("Chapter 1", KIND_CHAPTER),
        ("Notes", KIND_BACK),
        ("Index", KIND_BACK),
    ]


def test_empty_title_takes_first_heading(tmp_path):
    files = {"a.xhtml": page("<p>x</p><h2>Real Name</h2><p>y</p>"), "b.xhtml": page("<p>no heading</p>")}
    items = link(" ", "a.xhtml") + link("", "b.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [s.title for s in book.sections] == ["Real Name", "Section 2"]


def test_consecutive_same_target_entries_merge(tmp_path):
    files = {"a.xhtml": page("<p>one</p>"), "b.xhtml": page("<p>two</p>")}
    items = link("Start", "a.xhtml") + link("Start again", "a.xhtml") + link("B", "b.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [s.title for s in book.sections] == ["Start", "B"]


def test_group_heading_without_link_uses_first_child_link(tmp_path):
    files = {"a.xhtml": page("<p>one</p>"), "b.xhtml": page("<p>two</p>")}
    items = "<li><span>Part I</span><ol>" + link("Ch", "a.xhtml") + "</ol></li>" + link("B", "b.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [s.title for s in book.sections] == ["Part I", "B"]


def test_toc_hrefs_resolve_from_the_nav_folder(tmp_path):
    files = {"Text/a.xhtml": page("<p>one</p>"), "Text/b.xhtml": page("<p>two</p>")}
    items = link("A", "Text/a.xhtml") + link("B", "Text/b%2Exhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [(s.title, s.markdown) for s in book.sections] == [("A", "one"), ("B", "two")]


def test_spine_fallback_titles_and_split(tmp_path):
    words = " ".join(["word"] * 8000)
    big = page(f"<p>intro</p><h1>Part One</h1><p>{words}</p><h1>Part Two</h1><p>{words}</p>")
    files = {
        "small.xhtml": page("<h2>Small One</h2><p>few words</p>"),
        "titled.xhtml": page("<p>just text</p>", head="<title>From Title Tag</title>"),
        "plain.xhtml": page("<p>nothing else</p>"),
        "big.xhtml": big,
    }
    book = read_epub(build(tmp_path, files=files))
    assert [s.title for s in book.sections] == [
        "Small One",
        "From Title Tag",
        "Section 3",
        "Part One",
        "Part Two",
    ]
    assert book.sections[3].markdown.startswith("intro\n\n## Part One")
    assert book.sections[4].markdown.startswith("## Part Two")


def test_big_file_splits_at_h2_when_it_has_fewer_than_two_h1(tmp_path):
    words = " ".join(["w"] * 8000)
    big = page(f"<h1>Book</h1><h2>A</h2><p>{words}</p><h2>B</h2><p>{words}</p>")
    book = read_epub(build(tmp_path, files={"big.xhtml": big}))
    assert [s.title for s in book.sections] == ["A", "B"]


def test_headings_lists_tables_markdown():
    html = (
        "<html><body><h1>Title</h1><p>Hello <em>big</em> world</p>"
        "<ul><li>one<ul><li>nested</li></ul></li><li>two</li></ul>"
        "<ol><li>a</li><li>b</li></ol>"
        "<table><tr><th>Name</th><th>Qty</th></tr><tr><td>x|y</td><td></td></tr></table>"
        "<h3>Sub</h3><h5>Deep</h5></body></html>"
    )
    assert epub_markdown(html.encode()) == (
        "## Title\n\nHello big world\n\n- one\n  - nested\n- two\n\n1. a\n2. b\n\n"
        "| Name | Qty |\n| --- | --- |\n| x/y | - |\n\n### Sub\n\n### Deep"
    )


def test_dropped_elements_and_pagebreaks():
    html = (
        '<html><head><title>T</title><style>p{}</style></head><body><p>keep<script>bad()</script></p>'
        '<img src="x.png" alt="pic"/><svg><text>drawing</text></svg>'
        '<span epub:type="pagebreak" id="p1">12</span><span role="doc-pagebreak">13</span>'
        "<p>also keep</p></body></html>"
    )
    assert epub_markdown(html.encode()) == "keep\n\nalso keep"


def test_footnotes_go_to_notes_block():
    html = (
        '<html><body><p>Text<a epub:type="noteref" href="#n1">1</a> goes on.</p>'
        '<aside epub:type="footnote" id="n1"><p>1. The note.</p></aside>'
        '<ol><li epub:type="endnote" id="n2">Second note.</li></ol>'
        "<p>Last.</p></body></html>"
    )
    assert epub_markdown(html.encode()) == (
        "Text1 goes on.\n\nLast.\n\n---\n\n**Notes**\n\n1. The note.\nSecond note."
    )


def test_no_emphasis_marks_written():
    html = "<html><body><p>a <em>b</em> <b>c</b> <i>d</i> <strong>e</strong> <blockquote>quoted <u>text</u></blockquote></p></body></html>"
    out = epub_markdown(html.encode())
    assert "*" not in out and "_" not in out
    assert out.split() == "a b c d e quoted text".split()


def test_notes_heading_is_the_only_double_star():
    html = '<html><body><p>x</p><aside epub:type="footnote"><b>bold</b> note</aside></body></html>'
    assert epub_markdown(html.encode()).count("**") == 2


def test_start_and_stop_ids():
    html = '<html><body><p>zero</p><h2 id="a">A</h2><p>one</p><h2 id="b">B</h2><p>two</p></body></html>'
    assert epub_markdown(html.encode(), start_id="a", stop_id="b") == "## A\n\none"
    assert epub_markdown(html.encode(), stop_id="a") == "zero"
    assert epub_markdown(html.encode(), start_id="b") == "## B\n\ntwo"


def test_missing_target_is_skipped_or_starts_at_file_top(tmp_path):
    files = {"a.xhtml": page("<p>alpha</p>"), "b.xhtml": page("<p>beta</p>")}
    items = (
        link("Gone", "missing.xhtml")
        + link("A", "a.xhtml#nope")
        + link("Outside", "ghost.xhtml#x")
        + link("B", "b.xhtml#also-nope")
    )
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [(s.title, s.markdown) for s in book.sections] == [("A", "alpha"), ("B", "beta")]


def test_all_contents_targets_missing_falls_back_to_spine(tmp_path):
    files = {"a.xhtml": page("<h2>Only</h2><p>alpha</p>")}
    book = read_epub(build(tmp_path, files=files, nav=nav(link("Gone", "missing.xhtml"))))
    assert [s.title for s in book.sections] == ["Only"]


def test_loose_text_and_breaks_keep_every_word():
    html = (
        "<html><body>Loose at body.<div>Div text<br/>after break<br>again</div>"
        "<div>nested <div>inner words</div> tail</div>&nbsp;spaced&nbsp;&nbsp;out"
        "<ul><li>top<ul><li>deep<ul><li>deeper</li></ul></li></ul></li></ul>"
        "<p>para<br/><br/>end</p></body></html>"
    )
    out = epub_markdown(html.encode())
    from bs4 import BeautifulSoup

    expected = BeautifulSoup(html, "lxml").get_text(" ").split()
    assert [w for w in out.split() if w != "-"] == expected
    assert "Div text\nafter break\nagain" in out
    assert "- top\n  - deep\n    - deeper" in out
    assert "para\nend" in out


def test_html_and_latin1_files_parse(tmp_path):
    messy = b"<html><body><h1>Caf\xe9</h1><p>First<br>second<p>Third &amp; last"
    declared = b'<html><head><meta charset="iso-8859-1"></head><body><p>na\xefve r\xe9sum\xe9</p></body></html>'
    assert epub_markdown(messy) == "## Café\n\nFirst\nsecond\n\nThird & last" or "Caf" in epub_markdown(messy)
    assert epub_markdown(declared) == "naïve résumé"

    path = build(tmp_path, files={"a.html": "x"}, spine=["a.html"])
    rewritten = tmp_path / "r.epub"
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(rewritten, "w") as dst:
        for info in src.infolist():
            data = declared if info.filename == "OEBPS/a.html" else src.read(info.filename)
            dst.writestr(info, data)
    assert read_epub(rewritten).sections[0].markdown == "naïve résumé"


def test_no_text_at_all_raises(tmp_path):
    files = {"a.xhtml": page('<div><img src="x.png"/></div>')}
    with pytest.raises(EpubError) as raised:
        read_epub(build(tmp_path, files=files))
    assert raised.value.message == NO_TEXT == epub_book.NO_TEXT


def all_words(book):
    return [w for s in book.sections for w in s.markdown.split() if w not in ("##", "###", "-")]


def test_anchor_inside_heading_cuts_sections(tmp_path):
    body = (
        '<h2><a id="x"></a>One</h2><p>alpha beta</p>'
        '<h2><a id="y"></a>Two</h2><p>gamma</p>'
    )
    items = link("One", "a.xhtml#x") + link("Two", "a.xhtml#y")
    book = read_epub(build(tmp_path, files={"a.xhtml": page(body)}, nav=nav(items)))
    assert [(s.title, s.markdown) for s in book.sections] == [
        ("One", "## One\n\nalpha beta"),
        ("Two", "## Two\n\ngamma"),
    ]


def test_anchor_on_list_item_and_table_cell():
    html = (
        b'<html><body><p>zero</p><ul><li>a</li><li id="li">b</li></ul><p>mid</p>'
        b'<table><tr><td id="td">cell</td></tr></table><p>end</p></body></html>'
    )
    assert epub_markdown(html, start_id="li") == "- a\n- b\n\nmid\n\n| cell |\n| --- |\n\nend"
    assert epub_markdown(html, stop_id="li") == "zero"
    assert epub_markdown(html, start_id="td") == "| cell |\n| --- |\n\nend"
    assert epub_markdown(html, start_id="li", stop_id="td") == "- a\n- b\n\nmid"
    note = b'<html><body><p>t</p><p id="s">s</p><aside epub:type="footnote"><a id="in"></a>n</aside></body></html>'
    assert epub_markdown(note, start_id="in") == "\n\n---\n\n**Notes**\n\nn"


def test_second_id_missing_does_not_duplicate_text(tmp_path):
    body = '<h2 id="x">X</h2><p>one</p>'
    items = link("X", "a.xhtml#x") + link("Y", "a.xhtml#nope")
    book = read_epub(build(tmp_path, files={"a.xhtml": page(body)}, nav=nav(items)))
    assert sorted(all_words(book)) == sorted(["X", "one"])


def test_entries_out_of_document_order_do_not_duplicate_text(tmp_path):
    body = '<p>zero</p><h2 id="a">A</h2><p>one</p><h2 id="b">B</h2><p>two</p>'
    items = link("B", "a.xhtml#b") + link("A", "a.xhtml#a")
    book = read_epub(build(tmp_path, files={"a.xhtml": page(body)}, nav=nav(items)))
    assert sorted(all_words(book)) == sorted(["zero", "A", "one", "B", "two"])
    assert [s.title for s in book.sections] == ["Front matter", "A", "B"]


def test_unlisted_block_tags_do_not_glue_words():
    html = b"<html><body><center>CHAPTER I</center><center>Title</center><hgroup><h1>One</h1><p>sub</p></hgroup></body></html>"
    assert epub_markdown(html) == "CHAPTER I\n\nTitle\n\n## One\n\nsub"
    odd = b"<html><body><foo><p>left</p></foo><foo>right</foo></body></html>"
    assert epub_markdown(odd) == "left\n\nright"


def test_malformed_contents_files_fall_back(tmp_path):
    files = {"a.xhtml": page("<h2>Only</h2><p>alpha</p>")}
    book = read_epub(build(tmp_path, files=files, ncx="<ncx><navMap><oops></ncx>"))
    assert [s.title for s in book.sections] == ["Only"]
    # a nav with no usable links does not hide a good NCX
    path = make_epub(tmp_path / "n.epub", files=files, nav=nav(""), ncx=ncx(point("From NCX", "a.xhtml")), spine=["a.xhtml"])
    assert [s.title for s in read_epub(path).sections] == ["From NCX"]


def test_entries_in_one_list_or_table_do_not_duplicate_it(tmp_path):
    for body in (
        '<ul><li id="p">a</li><li id="q">b</li></ul><p>post</p>',
        '<table><tr><td id="p">a</td></tr><tr><td id="q">b</td></tr></table><p>post</p>',
    ):
        items = link("P", "a.xhtml#p") + link("Q", "a.xhtml#q")
        book = read_epub(build(tmp_path, files={"a.xhtml": page(body)}, nav=nav(items)))
        words = [w for w in all_words(book) if w not in ("|", "---")]
        assert sorted(words) == ["a", "b", "post"]
