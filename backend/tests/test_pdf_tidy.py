"""PDFs of free e-books (printed web pages, scans): their chapters are found, and the licence is not one."""
from app.services.chapter_detector import (
    KIND_BACK, KIND_CHAPTER, KIND_FRONT, classify_title, detect_sections, is_toc_page, refine_sections,
)

STORY = [f"The rabbit ran across the field number {n} and nobody in the village saw it go away." for n in range(12)]


def body(n):
    return [f"On day {n} this happened: {line}" for line in STORY]


def titles(sections):
    return [(s["title"], s["start_page"], s["kind"]) for s in sections]


def test_chapter_headings_that_end_with_a_dot_are_found():
    pages = [(1, ["CHAPTER I.", "Down the Rabbit-Hole", *body(1)]), (2, body(2)), (3, ["CHAPTER II.", "The Pool of Tears", *body(3)]),
             (4, ["Chapter 3.", "The Race", *body(4)])]
    found = detect_sections(pages)
    assert titles(found) == [("Chapter I: Down the Rabbit-Hole", 1, KIND_CHAPTER), ("Chapter II: The Pool of Tears", 3, KIND_CHAPTER),
                             ("Chapter 3: The Race", 4, KIND_CHAPTER)]


def test_a_sentence_ending_with_a_chapter_reference_is_no_heading():
    pages = [(1, ["Chapter 1", "The Start", *body(1)]), (2, [*body(2), "as we have seen before in", "Chapter 2.", *body(2)]),
             (3, ["Chapter 2", "The Middle", *body(3)])]
    assert [s["start_page"] for s in detect_sections(pages)] == [1, 3]


def test_a_contents_page_without_page_numbers_gives_the_chapters():
    names = ["I. A Scandal in Bohemia", "II. The Red-Headed League", "III. A Case of Identity", "IV. The Boscombe Valley Mystery"]
    pages = [(1, ["The Adventures", "by Jane Doe"]), (2, ["Contents", *names])]
    page = 3
    for name in names:
        number, title = name.split(" ", 1)
        pages += [(page, [number, title.upper(), "I.", *body(page)]), (page + 1, [*body(page + 1)[:6], "II.", *body(page + 1)[6:]])]
        page += 2
    found = detect_sections(pages)
    assert titles(found) == [("Front Matter", 1, KIND_FRONT)] + [(n, 3 + 2 * i, KIND_CHAPTER) for i, n in enumerate(names)]


def test_a_page_of_prose_called_contents_is_no_contents_page():
    assert not is_toc_page(["Contents", *STORY])


def test_a_contents_list_starting_at_the_foot_of_a_page_starts_no_chapter():
    names = ["THE START", "THE SHADOW", "COME AWAY", "THE FLIGHT", "THE ISLAND", "THE HOUSE", "THE HOME"]
    roman = ["I", "II", "III", "IV", "V", "VI", "VII"]
    listed = [f"Chapter {r}. {n}" for r, n in zip(roman, names, strict=True)]
    pages = [(1, ["A Book", *body(1)[:4], "Contents", listed[0]]), (2, listed[1:6]), (3, listed[6:])]
    pages += [(4 + i, [f"Chapter {r}.", n, *body(i)]) for i, (r, n) in enumerate(zip(roman, names, strict=True))]
    found = [s for s in detect_sections(pages) if s["kind"] == KIND_CHAPTER]
    assert [s["start_page"] for s in found] == list(range(4, 11))
    assert found[0]["title"] == "Chapter I: THE START"


END = "*** END OF THE PROJECT GUTENBERG EBOOK PETER PAN ***"


def test_the_gutenberg_licence_is_a_back_page_when_headings_give_the_chapters():
    pages = [(1, ["Chapter 1", "One", *body(1)]), (2, ["Chapter 2", "Two", *body(2)]), (3, [*body(3), END, "Updated editions"]), (4, body(4))]
    found = detect_sections(pages)
    assert titles(found)[-1] == ("Project Gutenberg License", 3, KIND_BACK)
    assert (found[1]["end_page"], found[1]["end_marker"], found[2]["start_marker"]) == (3, END, END)


def test_the_gutenberg_licence_is_a_back_page_when_bookmarks_give_the_chapters():
    pages = [(1, ["One", *body(1)]), (2, ["Two", *body(2)]), (3, [*body(3), END, "Updated editions"]), (4, body(4))]
    marks = [{"title": "One", "start_page": 1}, {"title": "Two", "start_page": 2}]
    found = refine_sections(marks, pages, 4)
    assert titles(found)[-1] == ("Project Gutenberg License", 3, KIND_BACK)
    assert (found[1]["end_page"], found[1]["end_marker"]) == (3, END)
    listed = refine_sections([*marks, {"title": "THE FULL PROJECT GUTENBERG™ LICENSE", "start_page": 4}], pages, 4)
    assert [s["kind"] for s in listed].count(KIND_BACK) == 1  # not twice


def test_a_licence_title_is_never_a_chapter():
    assert classify_title("THE FULL PROJECT GUTENBERG™ LICENSE") == KIND_BACK
    assert classify_title("The Licence to Kill") == KIND_CHAPTER


def test_chapters_headed_by_a_number_and_a_name_are_found_without_a_contents_page():
    names = [("I.", "A SCANDAL"), ("II.", "THE RED LEAGUE"), ("III.", "A CASE")]
    pages = [(1, ["Some Adventures"])]
    for i, (number, name) in enumerate(names):
        pages += [(2 + 2 * i, [number, name, *body(i)]), (3 + 2 * i, body(i))]
    assert titles(detect_sections(pages))[1:] == [(f"{n} {t}", 2 + 2 * i, KIND_CHAPTER) for i, (n, t) in enumerate(names)]


def test_numbers_out_of_order_or_before_plain_text_make_no_chapters():
    assert detect_sections([(1, ["V.", "A SCANDAL", *body(1)]), (2, ["II.", "THE LEAGUE", *body(2)]), (3, ["IX.", "A CASE", *body(3)])]) == []
    assert detect_sections([(n, [f"{'I' * n}.", *body(n)]) for n in (1, 2, 3)]) == []


def test_names_come_from_the_contents_page_when_the_heading_was_read_badly():
    pages = [(1, ["by Jane Doe", "Contents", "I.", "A Scandal in Bohemia", "II. The Red League", "III. A Case", "IV. The Mystery", "V. The Pips",
                  "VI. The Man", "VII. The Stone", "VIII. The Band"]),
             (2, ["I.", "A SCANDALIN BOHEMIA", *body(2)]), (3, ["II.", "THE RED LEAGUE", *body(3)]), (4, ["III.", "ACASE", *body(4)])]
    assert [s["title"] for s in detect_sections(pages)][1:] == ["I. A Scandal in Bohemia", "II. The Red League", "III. A Case"]


def test_a_scanned_contents_page_is_read_to_its_end(monkeypatch, tmp_path):
    import pypdfium2
    from app.services import scanned_layout as sl
    pdf = pypdfium2.PdfDocument.new()
    pdf.new_page(300, 400)
    pdf.save(str(tmp_path / "scan.pdf"))
    whole = ["Contents", *[f"{n}. The Tale {n}" for n in range(1, 20)]]
    lines = [sl.TextLine(top=10.0 * n, bottom=10.0 * n + 6, left=100, right=200) for n in range(20)]
    monkeypatch.setattr(sl, "_detect_lines", lambda image: lines)
    monkeypatch.setattr(sl, "section_start_pages", lambda layouts: {1: "centred"})
    full = 400 * sl.READ_SCALE
    monkeypatch.setattr(sl, "_read", lambda image: whole if image.shape[0] >= full - 2 else whole[:6])
    assert sl.ocr_section_lines(str(tmp_path / "scan.pdf"), [1]) == {1: whole}
