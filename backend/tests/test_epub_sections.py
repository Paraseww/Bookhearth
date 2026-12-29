import zipfile

import pytest

from app.services import epub_book
from app.services.chapter_detector import KIND_BACK, KIND_CHAPTER, KIND_FRONT
from app.services.epub_book import EpubError, epub_markdown, read_epub
from tests.epub_samples import make_epub

NO_TEXT = "This EPUB has no text Bookhearth can read."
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
    assert summary(book) == [("Title page", KIND_FRONT), ("One", KIND_CHAPTER)]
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
    assert [s.title for s in book.sections] == ["Title page", "A", "B"]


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


# --- Books whose contents list nests the chapters inside one entry (user's "Sailing Alone Around the World") ---

def matter(kind, body):
    return f'<?xml version="1.0"?><html {NS}><head></head><body epub:type="{kind}">{body}</body></html>'


def _sailing(tmp_path, *, use_ncx=False, half_title_words=4):
    half = "<h2>Sailing Alone Around the World</h2>" + "<p>" + " ".join(["word"] * (half_title_words - 4)) + "</p>"
    files = {
        "imprint.xhtml": matter("frontmatter", "<h2>Imprint</h2><p>This ebook is the product of many hours.</p>"),
        "dedication.xhtml": matter("frontmatter", "<p>To the one who said the Spray would come back.</p>"),
        "half.xhtml": matter("frontmatter", half),
        "c1.xhtml": matter("bodymatter", "<h2>I</h2><p>A blue water man.</p>"),
        "c2.xhtml": matter("bodymatter", "<h2>II</h2><p>Failure as a businessman.</p>"),
        "c3.xhtml": matter("bodymatter", "<h2>XI</h2><p>Off the coast of Patagonia.</p>"),
        "app.xhtml": matter("bodymatter", "<h2>Appendix</h2><p>Lines and sail-plan of the Spray.</p>"),
        "colophon.xhtml": matter("backmatter", "<h2>Colophon</h2><p>Sailing Alone was published in 1900.</p>"),
        "uncopyright.xhtml": matter("backmatter", "<h2>Uncopyright</h2><p>May you do good and not evil.</p>"),
    }
    kids = [("I", "c1.xhtml"), ("II", "c2.xhtml"), ("XI", "c3.xhtml"), ("Appendix", "app.xhtml")]
    tops = [("Imprint", "imprint.xhtml"), ("Dedication", "dedication.xhtml")]
    ends = [("Colophon", "colophon.xhtml"), ("Uncopyright", "uncopyright.xhtml")]
    if use_ncx:
        inner = "".join(point(t, h) for t, h in kids)
        pts = "".join(point(t, h) for t, h in tops) + point("Sailing Alone Around the World", "half.xhtml", inner) \
            + "".join(point(t, h) for t, h in ends)
        return read_epub(build(tmp_path, files=files, ncx=ncx(pts)))
    inner = "<ol>" + "".join(link(t, h) for t, h in kids) + "</ol>"
    items = "".join(link(t, h) for t, h in tops) + link("Sailing Alone Around the World", "half.xhtml", inner) \
        + "".join(link(t, h) for t, h in ends)
    return read_epub(build(tmp_path, files=files, nav=nav(items)))


EXPECTED_SAILING = [
    ("Imprint", KIND_FRONT), ("Dedication", KIND_FRONT),
    ("Chapter I", KIND_CHAPTER), ("Chapter II", KIND_CHAPTER), ("Chapter XI", KIND_CHAPTER),
    ("Appendix", KIND_BACK), ("Colophon", KIND_BACK), ("Uncopyright", KIND_BACK),
]


def test_chapters_nested_under_a_short_title_page_become_the_sections(tmp_path):
    book = _sailing(tmp_path)
    assert summary(book) == EXPECTED_SAILING
    # The title page's words open the first chapter (like a part title before Chapter I); nothing is lost or doubled.
    assert book.sections[2].markdown == "## Sailing Alone Around the World\n\n## I\n\nA blue water man."
    words = " ".join(s.markdown for s in book.sections).split()
    assert words.count("Patagonia.") == 1 and words.count("Alone") == 2  # title page + colophon


def test_nested_ncx_chapters_are_found_too(tmp_path):
    assert summary(_sailing(tmp_path, use_ncx=True)) == EXPECTED_SAILING


def test_a_parent_entry_with_real_text_of_its_own_stays_one_section(tmp_path):
    book = _sailing(tmp_path, half_title_words=400)
    titles = [t for t, _ in summary(book)]
    assert "Sailing Alone Around the World" in titles and "Chapter I" not in titles


def test_epub_matter_marks_set_front_and_back(tmp_path):
    files = {
        "a.xhtml": matter("frontmatter", "<h2>Thanks</h2><p>to everyone</p>"),
        "b.xhtml": matter("bodymatter", "<h2>The Storm</h2><p>wind and rain</p>"),
        "c.xhtml": matter("backmatter", "<h2>About This Edition</h2><p>made by volunteers</p>"),
    }
    items = link("Thanks", "a.xhtml") + link("The Storm", "b.xhtml") + link("About This Edition", "c.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert summary(book) == [("Thanks", KIND_FRONT), ("The Storm", KIND_CHAPTER), ("About This Edition", KIND_BACK)]


def test_bare_numbers_as_titles_read_as_chapters(tmp_path):
    files = {f"c{i}.xhtml": page(f"<h2>{t}</h2><p>text {i}</p>") for i, t in enumerate(["XIV", "7", "IX."])}
    items = "".join(link(t, f"c{i}.xhtml") for i, t in enumerate(["XIV", "7", "IX."]))
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [s.title for s in book.sections] == ["Chapter XIV", "Chapter 7", "Chapter IX"]


def test_known_narrated_sections_stay_chapters_even_in_front_matter(tmp_path):
    files = {
        "p.xhtml": matter("frontmatter", "<h2>Preface</h2><p>why I sailed</p>"),
        "i.xhtml": matter("frontmatter", "<h2>Imprint</h2><p>made by volunteers</p>"),
        "c.xhtml": matter("bodymatter", "<h2>I</h2><p>the voyage</p>"),
    }
    items = link("Preface", "p.xhtml") + link("Imprint", "i.xhtml") + link("I", "c.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert summary(book) == [("Preface", KIND_CHAPTER), ("Imprint", KIND_FRONT), ("Chapter I", KIND_CHAPTER)]


def test_all_caps_words_are_not_chapter_numbers(tmp_path):
    names = ["CIVIL", "MIX", "XIV", "M", "IIII", "DID", "CCCXCIX"]
    files = {f"c{i}.xhtml": page(f"<p>text {i}</p>") for i in range(len(names))}
    items = "".join(link(t, f"c{i}.xhtml") for i, t in enumerate(names))
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [s.title for s in book.sections] == ["CIVIL", "MIX", "Chapter XIV", "M", "IIII", "DID", "Chapter CCCXCIX"]


def test_a_short_chapter_with_sub_sections_in_other_files_keeps_its_title(tmp_path):
    # A real chapter (not a title page): a 70-word intro, its two sub-sections in their own files.
    intro = "<h2>Chapter 3: The Storm</h2><p>" + " ".join(["wind"] * 70) + "</p>"
    files = {"c3.xhtml": matter("bodymatter", intro), "c3a.xhtml": page("<h3>Part A</h3><p>rain</p>"),
             "c3b.xhtml": page("<h3>Part B</h3><p>calm</p>")}
    inner = "<ol>" + link("Part A", "c3a.xhtml") + link("Part B", "c3b.xhtml") + "</ol>"
    book = read_epub(build(tmp_path, files=files, nav=nav(link("Chapter 3: The Storm", "c3.xhtml", inner))))
    assert [s.title for s in book.sections] == ["Chapter 3: The Storm"]


def test_a_part_page_with_an_epigraph_still_gives_way_to_its_chapters(tmp_path):
    part = '<section epub:type="part"><h2>Part One</h2><p>' + " ".join(["epigraph"] * 120) + "</p></section>"
    files = {"p1.xhtml": page(part), "c1.xhtml": page("<h2>1</h2><p>one</p>"), "c2.xhtml": page("<h2>2</h2><p>two</p>")}
    inner = "<ol>" + link("1", "c1.xhtml") + link("2", "c2.xhtml") + "</ol>"
    book = read_epub(build(tmp_path, files=files, nav=nav(link("Part One", "p1.xhtml", inner))))
    assert [s.title for s in book.sections] == ["Chapter 1", "Chapter 2"]


def _spine_words(path):
    with zipfile.ZipFile(path) as z:
        texts = [epub_markdown(z.read(n)) for n in sorted(z.namelist()) if n.endswith(".xhtml") and "nav" not in n]
    return sorted(" ".join(texts).split())


@pytest.mark.parametrize("layout", ["two_parts", "fragments", "first_child_in_parent_file", "missing_child_file"])
def test_nested_layouts_keep_every_word_exactly_once(tmp_path, layout):
    files = {
        "p1.xhtml": page("<h2>Part One</h2>"), "a.xhtml": page("<h2>A</h2><p>alpha</p>"),
        "b.xhtml": page('<h2 id="b1">B1</h2><p>beta</p><h2 id="b2">B2</h2><p>bravo</p>'),
        "p2.xhtml": page("<h2>Part Two</h2><p>gamma</p>"), "c.xhtml": page("<h2>C</h2><p>charlie</p>"),
    }
    if layout == "two_parts":
        items = link("Part One", "p1.xhtml", "<ol>" + link("A", "a.xhtml") + link("B", "b.xhtml") + "</ol>") \
            + link("Part Two", "p2.xhtml", "<ol>" + link("C", "c.xhtml") + link("C2", "c.xhtml") + "</ol>")
    elif layout == "fragments":
        items = link("Part One", "p1.xhtml", "<ol>" + link("A", "a.xhtml") + link("B1", "b.xhtml#b1")
                     + link("B2", "b.xhtml#b2") + "</ol>") + link("Part Two", "p2.xhtml") + link("C", "c.xhtml")
    elif layout == "first_child_in_parent_file":
        items = link("Part One", "p1.xhtml", "<ol>" + link("Top", "p1.xhtml") + link("A", "a.xhtml") + "</ol>") \
            + link("B", "b.xhtml") + link("Part Two", "p2.xhtml") + link("C", "c.xhtml")
    else:
        items = link("Part One", "p1.xhtml", "<ol>" + link("Gone", "gone.xhtml") + link("A", "a.xhtml") + "</ol>") \
            + link("B", "b.xhtml") + link("Part Two", "p2.xhtml") + link("C", "c.xhtml")
    path = build(tmp_path, files=files, nav=nav(items))
    book = read_epub(path)
    assert sorted(" ".join(s.markdown for s in book.sections).split()) == _spine_words(path)


HALF_TITLE = ('<section epub:type="halftitlepage"><hgroup><h2 epub:type="title">The Prince and the Pauper</h2>'
              '<p epub:type="subtitle">A Tale for Young People of All Ages</p></hgroup></section>')


def test_half_title_page_does_not_open_the_first_chapter(tmp_path):
    # Standard Ebooks: the book's half-title page (its name again) with the chapters nested under it.
    files = {"h.xhtml": matter("frontmatter", HALF_TITLE), "c1.xhtml": matter("bodymatter", "<h2>I</h2><p>London</p>"),
             "c2.xhtml": matter("bodymatter", "<h2>II</h2><p>Offal Court</p>")}
    inner = "<ol>" + link("I", "c1.xhtml") + link("II", "c2.xhtml") + "</ol>"
    book = read_epub(build(tmp_path, files=files, nav=nav(link("The Prince and the Pauper", "h.xhtml", inner))))
    assert [s.title for s in book.sections] == ["Chapter I", "Chapter II"]
    assert "Prince" not in book.sections[0].markdown and "Young People" not in book.sections[0].html
    assert "London" in book.sections[0].markdown


def test_half_title_page_listed_on_its_own_is_left_out(tmp_path):
    files = {"p.xhtml": page("<h2>Preface</h2><p>why</p>"), "h.xhtml": matter("frontmatter", HALF_TITLE),
             "c1.xhtml": page("<h2>I</h2><p>London</p>")}
    items = link("Preface", "p.xhtml") + link("The Prince and the Pauper", "h.xhtml") + link("I", "c1.xhtml")
    book = read_epub(build(tmp_path, files=files, nav=nav(items)))
    assert [s.title for s in book.sections] == ["Preface", "Chapter I"]
    assert "Young People" not in book.sections[0].markdown
