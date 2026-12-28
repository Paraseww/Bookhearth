"""Free e-books (Project Gutenberg and others): clean chapter titles, title pages and licences are not chapters."""
from app.services.chapter_detector import KIND_BACK, KIND_CHAPTER, KIND_FRONT
from app.services.epub_book import read_epub
from app.services.epub_ingest import build_book
from tests.epub_samples import make_epub
from tests.test_epub_sections import link, nav, page

STORY = "<p>" + "The rabbit ran across the field and nobody saw it go. " * 40 + "</p>"
HEADER = ('<header id="pg-header"><h2>The Project Gutenberg eBook of Sample</h2><p>This eBook is for the use of anyone.</p>'
          "<div><span>*** START OF THE PROJECT GUTENBERG EBOOK SAMPLE ***</span></div></header>")
FOOTER = ('<footer id="pg-footer"><div><span>*** END OF THE PROJECT GUTENBERG EBOOK SAMPLE ***</span></div>'
          '<div>Updated editions will replace the previous one.</div>'
          '<h2 id="lic">THE FULL PROJECT GUTENBERG™ LICENSE</h2><p>Section 1. General Terms of Use.</p></footer>')


def sections(tmp_path, files, items, title="Sample", **kw):
    path = make_epub(tmp_path / "b.epub", title=title, files=files, spine=list(files), nav=nav(items) if items else None, **kw)
    return read_epub(path).sections


def summary(found):
    return [(s.title, s.kind) for s in found]


def test_a_picture_caption_inside_a_heading_is_not_part_of_the_chapter_title(tmp_path):
    files = {"a.xhtml": page(f'<h2 id="c1">CHAPTER I.</h2>{STORY}<h2 id="c2"><span class="caption">He rode a black horse.</span><br/>'
                             f"CHAPTER II.</h2>{STORY}")}
    found = sections(tmp_path, files, link("CHAPTER I.", "a.xhtml#c1") + link("He rode a black horse. CHAPTER II.", "a.xhtml#c2"))
    assert [s.title for s in found] == ["CHAPTER I.", "CHAPTER II."]
    assert "He rode a black horse." in found[1].markdown and "He rode a black horse." in found[1].html  # nothing lost
    assert found[1].markdown.startswith("## CHAPTER II.\n")
    assert "He rode" not in found[0].markdown


def test_a_heading_that_is_only_a_caption_keeps_its_words(tmp_path):
    files = {"a.xhtml": page(f'<h2><span class="caption">The Map</span></h2>{STORY}'), "b.xhtml": page(f"<h2>Two</h2>{STORY}")}
    found = sections(tmp_path, files, link("The Map", "a.xhtml") + link("Two", "b.xhtml"))
    assert found[0].title == "The Map" and found[0].markdown.startswith("## The Map")


def test_a_number_glued_to_the_word_chapter_is_parted(tmp_path):
    files = {"a.xhtml": page(f"<h2>CHAPTERXXVII.</h2>{STORY}"), "b.xhtml": page(f"<h2>CHAPTERS OF MY LIFE</h2>{STORY}")}
    found = sections(tmp_path, files, link("CHAPTERXXVII.", "a.xhtml") + link("CHAPTERS OF MY LIFE", "b.xhtml"))
    assert [s.title for s in found] == ["CHAPTER XXVII.", "CHAPTERS OF MY LIFE"]


def test_title_pages_before_the_first_chapter_are_front_pages(tmp_path):
    files = {"t.xhtml": page('<h1 id="a">Peter Pan</h1><h3 id="b">[PETER AND WENDY]</h3><h2>by Jane Doe</h2><p>An edition made in 1991.</p>'),
             "c1.xhtml": page(f"<h2>Chapter I. PETER</h2>{STORY}"), "c2.xhtml": page(f"<h2>Chapter II. THE SHADOW</h2>{STORY}")}
    items = (link("Peter Pan", "t.xhtml#a") + link("[PETER AND WENDY]", "t.xhtml#b") + link("Chapter I. PETER", "c1.xhtml")
             + link("Chapter II. THE SHADOW", "c2.xhtml"))
    found = sections(tmp_path, files, items, title="Peter Pan")
    assert summary(found)[0] == ("Title page", KIND_FRONT) and [s.kind for s in found[1:]] == [KIND_CHAPTER, KIND_CHAPTER]
    assert found[0].markdown.index("Peter Pan") < found[0].markdown.index("WENDY") < found[0].markdown.index("1991")


def test_a_title_page_does_not_take_the_first_chapter_number(tmp_path):
    files = {"t.xhtml": page("<h1>Sample</h1><p>by Jane Doe</p>"), "c1.xhtml": page(f"<h2>Down the Hole</h2>{STORY}"),
             "c2.xhtml": page(f"<h2>The Pool</h2>{STORY}")}
    path = make_epub(tmp_path / "b.epub", files=files, spine=list(files),
                     nav=nav(link("Sample", "t.xhtml") + link("Down the Hole", "c1.xhtml") + link("The Pool", "c2.xhtml")))
    _, chapters, _ = build_book(path, "x", "b.epub")
    assert [(c.title, c.chapter_number) for c in chapters] == [("Title page", None), ("Down the Hole", 1), ("The Pool", 2)]


def test_a_long_first_story_named_like_the_book_stays_a_chapter(tmp_path):
    files = {"a.xhtml": page(f"<h2>Sample</h2>{STORY}"), "b.xhtml": page(f"<h2>Another Story</h2>{STORY}")}
    found = sections(tmp_path, files, link("Sample", "a.xhtml") + link("Another Story", "b.xhtml"))
    assert [s.kind for s in found] == [KIND_CHAPTER, KIND_CHAPTER]


def test_a_short_first_chapter_with_a_name_of_its_own_stays_a_chapter(tmp_path):
    files = {"a.xhtml": page("<h2>The Letter</h2><p>I never came home that night, and you know why.</p>"),
             "b.xhtml": page(f"<h2>The Answer</h2>{STORY}")}
    found = sections(tmp_path, files, link("The Letter", "a.xhtml") + link("The Answer", "b.xhtml"))
    assert [s.kind for s in found] == [KIND_CHAPTER, KIND_CHAPTER]


def test_a_preface_behind_the_title_page_is_a_part_of_its_own(tmp_path):
    files = {"t.xhtml": page(f'<h1 id="t">Sample</h1><p>by Jane Doe</p><h2>PREFACE.</h2>{STORY}'),
             "c1.xhtml": page(f"<h2>Chapter I.</h2>{STORY}"), "c2.xhtml": page(f"<h2>Chapter II.</h2>{STORY}")}
    found = sections(tmp_path, files, link("Sample", "t.xhtml#t") + link("Chapter I.", "c1.xhtml") + link("Chapter II.", "c2.xhtml"))
    assert summary(found)[:3] == [("Title page", KIND_FRONT), ("PREFACE.", KIND_CHAPTER), ("Chapter I.", KIND_CHAPTER)]
    assert "rabbit" not in found[0].markdown and "rabbit" in found[1].markdown and "rabbit" in found[1].html


def test_the_gutenberg_licence_is_one_back_page_and_the_story_ends_where_it_ends(tmp_path):
    files = {"c1.xhtml": page(HEADER + f"<h2 id='c'>Chapter I.</h2>{STORY}"), "c2.xhtml": page(f"<h2>Chapter II.</h2>{STORY}<p>The end.</p>"),
             "l.xhtml": page(FOOTER)}
    items = link("Chapter I.", "c1.xhtml#c") + link("Chapter II.", "c2.xhtml") + link("THE FULL PROJECT GUTENBERG™ LICENSE", "l.xhtml#lic")
    found = sections(tmp_path, files, items)
    assert [s.kind for s in found] == [KIND_FRONT, KIND_CHAPTER, KIND_CHAPTER, KIND_BACK]
    assert found[2].markdown.endswith("The end.") and "END OF" not in found[2].html
    for text in (found[3].markdown, found[3].html):
        assert text.index("*** END OF") < text.index("Updated editions") < text.index("General Terms")


def test_an_older_file_with_the_licence_inside_the_last_chapter_is_cut_there(tmp_path):
    old = ("<p>End of the Project Gutenberg EBook of Sample, by Jane Doe</p><p>*** END OF THIS PROJECT GUTENBERG EBOOK SAMPLE ***</p>"
           "<p>Section 1. General Terms of Use.</p>")
    files = {"c1.xhtml": page(f"<h2>Chapter I.</h2>{STORY}"), "c2.xhtml": page(f"<h2>Chapter II.</h2>{STORY}<p>The end.</p>{old}")}
    for items in (link("Chapter I.", "c1.xhtml") + link("Chapter II.", "c2.xhtml"), ""):  # with and without a contents list
        found = sections(tmp_path, files, items)
        assert [s.kind for s in found] == [KIND_CHAPTER, KIND_CHAPTER, KIND_BACK]
        assert found[1].markdown.endswith("The end.") and "Gutenberg" not in found[1].html
        assert "End of the Project" in found[2].markdown and "General Terms" in found[2].html


def test_a_story_that_talks_about_project_gutenberg_is_not_cut(tmp_path):
    files = {"c1.xhtml": page(f"<h2>Chapter I.</h2>{STORY}"),
             "c2.xhtml": page(f"<h2>Chapter II.</h2><p>Nobody saw the end of the Project Gutenberg party.</p>{STORY}")}
    found = sections(tmp_path, files, link("Chapter I.", "c1.xhtml") + link("Chapter II.", "c2.xhtml"))
    assert [s.kind for s in found] == [KIND_CHAPTER, KIND_CHAPTER]


def test_links_into_the_last_chapter_still_lead_there(tmp_path):
    files = {"c1.xhtml": page(f'<h2>Chapter I.</h2><p>See <a href="c2.xhtml">the end</a>.</p>{STORY}'),
             "c2.xhtml": page(f"<h2>Chapter II.</h2>{STORY}{FOOTER}")}
    found = sections(tmp_path, files, link("Chapter I.", "c1.xhtml") + link("Chapter II.", "c2.xhtml"))
    assert 'data-echo-chapter="2"' in found[0].html


def test_the_notice_and_the_title_pages_are_one_part(tmp_path):
    files = {"n.xhtml": page(HEADER + '<h1 id="t">Sample;</h1><h2 id="o">or, the Sample Book Edition</h2><p>by Jane Doe</p>'),
             "k.xhtml": page('<h2>Contents</h2><p><a href="c1.xhtml">One</a></p><p><a href="c2.xhtml">Two</a></p><p><a href="n.xhtml#o">Title</a></p>'),
             "c1.xhtml": page(f"<h2>Chapter 1</h2>{STORY}"), "c2.xhtml": page(f"<h2>Chapter 2</h2>{STORY}")}
    items = (link("Sample;", "n.xhtml#t") + link("or, the Sample Book Edition", "n.xhtml#o") + link("Contents", "k.xhtml")
             + link("Chapter 1", "c1.xhtml") + link("Chapter 2", "c2.xhtml"))
    found = sections(tmp_path, files, items)
    assert [s.title for s in found] == ["Title page", "Contents", "Chapter 1", "Chapter 2"]
    assert 'data-echo-chapter="3"' in found[1].html and 'data-echo-chapter="1"' in found[1].html  # links follow the new places


def test_a_note_before_chapter_one_stays_in_the_book_without_a_number(tmp_path):
    files = {"n.xhtml": page(f"<h2>NOTE TO THE THIRD EDITION</h2>{STORY}"), "c1.xhtml": page(f"<h2>CHAPTER I</h2>{STORY}"),
             "c2.xhtml": page(f"<h2>CHAPTER II</h2>{STORY}")}
    path = make_epub(tmp_path / "b.epub", files=files, spine=list(files), nav=nav(
        link("NOTE TO THE THIRD EDITION", "n.xhtml") + link("CHAPTER I", "c1.xhtml") + link("CHAPTER II", "c2.xhtml")))
    meta, chapters, _ = build_book(path, "x", "b.epub")
    assert [(c.kind, c.chapter_number) for c in chapters] == [(KIND_CHAPTER, None), (KIND_CHAPTER, 1), (KIND_CHAPTER, 2)]
    assert meta.total_chapters == 2


def test_a_short_note_with_an_edition_in_its_name_is_no_title_page(tmp_path):
    note = "<p>" + "I thank the public for its kind words about this work of mine. " * 5 + "</p>"
    files = {"n.xhtml": page(f"<h2>NOTE TO THE THIRD EDITION</h2>{note}"), "c1.xhtml": page(f"<h2>CHAPTER I</h2>{STORY}"),
             "c2.xhtml": page(f"<h2>CHAPTER II</h2>{STORY}")}
    found = sections(tmp_path, files, link("NOTE TO THE THIRD EDITION", "n.xhtml") + link("CHAPTER I", "c1.xhtml") + link("CHAPTER II", "c2.xhtml"))
    assert [s.kind for s in found] == [KIND_CHAPTER] * 3


def test_a_caption_reads_as_a_caption_not_as_the_first_line_of_the_story(tmp_path):
    files = {"a.xhtml": page(f'<h2><span class="caption">He rode a black horse.</span> CHAPTER I.</h2>{STORY}'
                             f'<div class="figcenter"><div class="caption"><p>“He came down”</p></div></div>{STORY}'),
             "b.xhtml": page(f"<h2>CHAPTER II.</h2>{STORY}")}
    found = sections(tmp_path, files, link("CHAPTER I.", "a.xhtml") + link("CHAPTER II.", "b.xhtml"))
    for words in ("He rode a black horse.", "“He came down”"):
        assert f'<p data-align="center" data-size="sm">{words}</p>' in found[0].html
    assert found[0].html.count("data-size") == 2
