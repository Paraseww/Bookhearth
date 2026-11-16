"""Rule-based chapter detection: no PDF and no AI needed, only page lines."""
from app.services import chapter_detector as cd
from app.services.chapter_detector import (
    apply_chapter_heading,
    clean_text,
    detect_sections,
    refine_sections,
    trim_to_markers,
)

BODY = [
    "This is an ordinary paragraph line that is long enough to look like real body text in a book.",
    "It carries on with another full line of prose so that the page has a realistic amount of text.",
    "And a third line follows, because pages in a printed book are never just one or two lines long.",
]


def _page(no, head, *, number=True, body=BODY):
    lines = ([str(no)] if number else []) + list(head) + list(body)
    return (no, lines)


def _book():
    """A small scanned-style book: cover, contents, acknowledgments, intro and three chapters."""
    return [
        (1, ["A Novel", "Scanned by someone", "Date: 18 March 2004"]),
        (2, ["2", "Contents:", "Introduction ______________ i", "Chapter 1: The Long Road Home 1",
             "Chapter 2: A Storm and the Sea 4", "Chapter 3: What Came After 9"]),
        _page(3, ["Acknowledgments"]),
        _page(4, ["Introduction"]),
        _page(5, []),
        _page(6, ["Chapter 1", "The Long Road Home"]),
        _page(7, []),
        _page(8, ["Chapter 2", "A Storm and", "the Sea"]),
        _page(9, []),
        _page(10, ["Chapter 3: What Came After"]),
        _page(11, []),
    ]


def _summary(sections):
    return [(s["kind"], s["start_page"], s["end_page"], s["title"]) for s in sections]


def test_detects_chapters_front_matter_and_titles():
    sections = detect_sections(_book(), 11)
    assert _summary(sections) == [
        ("front", 1, 2, "Front Matter"),
        ("front", 3, 3, "Acknowledgments"),
        ("chapter", 4, 5, "Introduction"),
        ("chapter", 6, 7, "Chapter 1: The Long Road Home"),
        ("chapter", 8, 9, "Chapter 2: A Storm and the Sea"),
        ("chapter", 10, 11, "Chapter 3: What Came After"),
    ]
    assert [s["chapter_number"] for s in sections] == [None, None, None, 1, 2, 3]
    assert sections[3]["start_marker"] == "Chapter 1"
    assert all(s["end_marker"] == "" for s in sections)


def test_contents_page_is_never_a_chapter_start():
    sections = detect_sections(_book(), 11)
    assert not any(s["start_page"] == 2 and s["kind"] == "chapter" for s in sections)


def test_chapter_starting_mid_page_shares_the_page():
    pages = [
        _page(1, ["Chapter 1", "Arrival"]),
        _page(2, []),
        (3, ["3"] + BODY + BODY + ["Chapter 2", "Departure"] + BODY),
        _page(4, []),
        _page(5, ["Chapter 3", "Return"]),
    ]
    sections = detect_sections(pages, 5)
    assert _summary(sections) == [
        ("chapter", 1, 3, "Chapter 1: Arrival"),
        ("chapter", 3, 4, "Chapter 2: Departure"),
        ("chapter", 5, 5, "Chapter 3: Return"),
    ]
    assert sections[0]["end_marker"] == "Chapter 2"
    assert sections[1]["end_marker"] == ""


def test_sentences_and_running_headers_are_not_headings():
    pages = [
        _page(1, ["Chapter 1", "Arrival"]),
        # a sentence that starts with the word, a cross reference, and a running header
        (2, ["2", "Chapter 1"] + BODY + ["Chapter 2 will explain how all of this came to be in detail."] + BODY),
        (3, ["3"] + BODY + ["In chapter 2 we will explore the rest."] + BODY),
        _page(4, ["Chapter 2", "Departure"]),
        (5, ["5", "Chapter 2"] + BODY),
    ]
    sections = detect_sections(pages, 5)
    assert _summary(sections) == [
        ("chapter", 1, 3, "Chapter 1: Arrival"),
        ("chapter", 4, 5, "Chapter 2: Departure"),
    ]


def test_roman_and_word_numbers_and_parts():
    pages = [
        _page(1, ["PART ONE"], body=[]),
        _page(2, ["CHAPTER I", "The Call"]),
        _page(3, ["CHAPTER II", "The Road"]),
        _page(4, ["PART TWO"], body=[]),
        _page(5, ["Chapter Three", "The Gate"]),
        _page(6, ["Epilogue"]),
        _page(7, ["Index"]),
    ]
    sections = detect_sections(pages, 7)
    assert _summary(sections) == [
        ("chapter", 1, 2, "Chapter I: The Call"),
        ("chapter", 3, 3, "Chapter II: The Road"),
        ("chapter", 4, 5, "Chapter Three: The Gate"),
        ("chapter", 6, 6, "Epilogue"),
        ("back", 7, 7, "Index"),
    ]
    assert [s["chapter_number"] for s in sections] == [1, 2, 3, None, None]


def test_subsection_names_inside_chapters_are_ignored():
    pages = [
        _page(1, ["Chapter 1: Basics"]),
        _page(2, ["Introduction"]),
        _page(3, ["References"]),
        _page(4, ["Chapter 2: More"]),
        _page(5, ["Conclusion"]),
        _page(6, ["Chapter 3: Last"]),
        _page(7, ["References"]),
    ]
    sections = detect_sections(pages, 7)
    assert _summary(sections) == [
        ("chapter", 1, 3, "Chapter 1: Basics"),
        ("chapter", 4, 5, "Chapter 2: More"),
        ("chapter", 6, 6, "Chapter 3: Last"),
        ("back", 7, 7, "References"),
    ]


def test_creative_titles_found_through_contents_page():
    pages = [
        (1, ["Contents", "The Boy Who Lived ........ 1", "The Vanishing Glass ........ 18",
             "The Letters from No One ........ 31"]),
        _page(2, ["The Boy Who Lived"]),
        _page(3, []),
        _page(4, ["The Vanishing Glass"]),
        _page(5, ["The Letters from", "No One"]),
    ]
    sections = detect_sections(pages, 5)
    assert _summary(sections) == [
        ("front", 1, 1, "Front Matter"),
        ("chapter", 2, 3, "The Boy Who Lived"),
        ("chapter", 4, 4, "The Vanishing Glass"),
        ("chapter", 5, 5, "The Letters from No One"),
    ]


def test_no_headings_means_no_sections():
    slides = [(n, [f"Slide {n}", "Some bullet", "Another bullet"]) for n in range(1, 30)]
    assert detect_sections(slides, 29) == []
    assert detect_sections([], 0) == []


def test_refine_sections_adds_front_matter_kinds_and_mid_page_markers():
    pages = [
        (1, ["Title Page"]),
        _page(2, ["Copyright"]),
        _page(3, ["The Opening"]),
        (4, ["4"] + BODY + BODY + ["The Middle"] + BODY),
        _page(5, ["Index"]),
    ]
    bookmarks = [
        {"title": "Copyright", "start_page": 2, "end_page": 2},
        {"title": "The Opening", "start_page": 3, "end_page": 3},
        {"title": "The Middle", "start_page": 4, "end_page": 4},
        {"title": "Index", "start_page": 5, "end_page": 5},
    ]
    sections = refine_sections(bookmarks, pages, 5)
    assert _summary(sections) == [
        ("front", 1, 1, "Front Matter"),
        ("front", 2, 2, "Copyright"),
        ("chapter", 3, 4, "The Opening"),
        ("chapter", 4, 4, "The Middle"),
        ("back", 5, 5, "Index"),
    ]
    assert sections[2]["end_marker"] == "The Middle"
    assert sections[3]["start_marker"] == "The Middle"


def test_clean_text_repairs_broken_font_artifacts():
    raw = "Mr.\xa0 Fix-\xad‐‑It \xa0said, \"ʺI don'ʹt  know.\"ʺ"
    assert clean_text(raw) == 'Mr. Fix-It said, "I don\'t know."'


def test_page_number_detection():
    assert cd.is_page_number("12") and cd.is_page_number("- 12 -") and cd.is_page_number("xiv")
    assert cd.is_page_number("Page 3 of 90")
    assert not cd.is_page_number("civil") and not cd.is_page_number("12 men") and not cd.is_page_number("Index")


def test_trim_to_markers_cuts_both_edges():
    text = "\n".join([
        "tail of the previous chapter", "", "## Chapter 2", "", "## Departure", "", "Body one.", "Body two.",
        "Body three.", "", "## Chapter 3", "", "Start of the next chapter.",
    ])
    out = trim_to_markers(text, "Chapter 2", "Chapter 3")
    assert out.startswith("## Chapter 2")
    assert out.endswith("Body three.")
    assert "previous chapter" not in out and "next chapter" not in out


def test_trim_to_markers_is_safe_when_marker_is_missing_or_ambiguous():
    text = "Body one.\nBody two.\nBody three."
    assert trim_to_markers(text, "Chapter 9", "Chapter 10") == text
    assert trim_to_markers(text, "", "") == text
    # "Chapter 1" must not match the "Chapter 10" line
    listing = "## Chapter 10\n\nBody."
    assert trim_to_markers(listing, "Chapter 1", "") == listing


def test_apply_chapter_heading_merges_split_headings():
    text = "## Chapter 1\n\n## Men Are from Mars Women Are from Venus\n\nImagine that men are from Mars."
    out = apply_chapter_heading(text, "Chapter 1: Men Are from Mars Women Are from Venus")
    assert out == "# Chapter 1: Men Are from Mars Women Are from Venus\n\nImagine that men are from Mars."
    # text without its heading still gets one
    assert apply_chapter_heading("Just body.", "Prologue") == "# Prologue\n\nJust body."
