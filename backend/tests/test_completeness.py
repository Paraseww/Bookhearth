"""The completeness guard: a chapter is compared with the file's own words; lost text is put back."""
from app.services.completeness import (
    coverage, find_gaps, guard, put_back, running_lines, source_words, trim_neighbour,
)

SUMMARY = "This chapter presents two-state quantum systems, their basis states, and the concept of superposition."
SECTION = "Let us suppose that we have a coin on a table. This coin, like all coins, has two sides."
CAPTION = "Figure 1.1 The two sides of the coin."
LATER = "The state vector of the quantum coin exists in a two-dimensional space whose two axes correspond."
MORE = "In Figure 1.2, the vector shown by the thick red line is the state vector of the quantum coin."


def _pages():
    return [
        (19, ["Quantum Computing 19", "Chapter 1 Elements of Quantum Mechanics", "Summary", SUMMARY,
              "1.1 Two-state quantum systems", SECTION, CAPTION]),
        (20, ["20 Ioannis Karafyllidis", LATER, MORE]),
    ]


def _own(pages=None, **kw):
    pages = pages or _pages()
    before, own, after, notes = source_words(pages, running_lines(pages), **kw)
    return before, own, after, notes


def test_no_gap_when_complete():
    text = "\n\n".join(["# Chapter 1: Elements of Quantum Mechanics", "## Summary", SUMMARY,
                        "## 1.1 Two-state quantum systems", SECTION, CAPTION, LATER, MORE])
    _, own, _, _ = _own(start_marker="Chapter 1 Elements of Quantum Mechanics")
    assert find_gaps(own, text) == []
    assert coverage(own, text) == 1.0


def test_lost_page_is_found_and_put_back():
    # Karafyllidis: the cut dropped everything on page 19 after the heading.
    text = "\n\n".join(["# Chapter 1: Elements of Quantum Mechanics", LATER, MORE])
    before, own, after, notes = _own(start_marker="Chapter 1 Elements of Quantum Mechanics")
    fixed, record = guard(text, before, own, after, notes)
    assert fixed.split("\n\n") == [
        "# Chapter 1: Elements of Quantum Mechanics", "## Summary", SUMMARY, "## 1.1 Two-state quantum systems",
        SECTION + " " + CAPTION, LATER, MORE,
    ] or fixed.split("\n\n") == [
        "# Chapter 1: Elements of Quantum Mechanics", "## Summary", SUMMARY, "## 1.1 Two-state quantum systems",
        SECTION, CAPTION, LATER, MORE,
    ]
    assert record["gaps_found"] == 1 and record["gaps_repaired"] == 1
    assert record["coverage_before"] < 0.7 and record["coverage"] == 1.0


def test_gap_put_back_in_place():
    pages = [(5, ["Alpha one two three four.", "Bravo five six seven eight.", "Charlie nine ten eleven twelve."])]
    _, own, _, _ = _own(pages)
    text = "Alpha one two three four.\n\nCharlie nine ten eleven twelve."
    gaps = find_gaps(own, text)
    assert len(gaps) == 1
    assert put_back(text, gaps) == ("Alpha one two three four.\n\nBravo five six seven eight.\n\n"
                                    "Charlie nine ten eleven twelve.")


def test_gap_joins_its_paragraph():
    pages = [(5, ["The quick brown fox jumps over the lazy dog and then", "it runs far away into the deep dark",
                  "forest where nobody can ever find it again."])]
    _, own, _, _ = _own(pages)
    text = "The quick brown fox jumps over the lazy dog and then forest where nobody can ever find it again."
    fixed = put_back(text, find_gaps(own, text))
    assert fixed == ("The quick brown fox jumps over the lazy dog and then it runs far away into the deep dark "
                     "forest where nobody can ever find it again.")


def test_short_runs_ignored():
    pages = [(5, ["One two three four five six seven eight nine ten eleven twelve."])]
    _, own, _, _ = _own(pages)
    assert find_gaps(own, "One two three four five nine ten eleven twelve.") == []  # 3 words: OCR noise, a typo


def test_running_lines_are_not_gaps():
    header = "Chapter 1 Elements of Quantum Mechanics Explained"  # 7 words, atop every page
    pages = [(p, [header, f"Body text of page {p} goes on and on here."]) for p in range(1, 7)]
    running = running_lines(pages)
    _, own, _, _ = source_words(pages, running)
    text = "\n\n".join(f"Body text of page {p} goes on and on here." for p in range(1, 7))
    assert find_gaps(own, text) == []


def test_reordered_text_is_not_a_gap():
    pages = [(5, ["Left column words one two three four.", "Right column words five six seven eight."])]
    _, own, _, _ = _own(pages)
    text = "Right column words five six seven eight.\n\nLeft column words one two three four."
    assert find_gaps(own, text) == []


def test_notes_block_counts():
    pages = [(5, ["Body sentence with a note marker here 1.", "1 The footnote text itself sits at the bottom."])]
    _, own, _, _ = _own(pages)
    text = "Body sentence with a note marker here 1.\n\n---\n\n**Notes**\n\n1 The footnote text itself sits at the bottom."
    assert find_gaps(own, text) == []


def test_table_cells_count():
    pages = [(5, ["Name Age City", "Alice thirty Paris", "Bob forty London"])]
    _, own, _, _ = _own(pages)
    text = "| Name | Age | City |\n| --- | --- | --- |\n| Alice | thirty | Paris |\n| Bob | forty | London |"
    assert find_gaps(own, text) == []


def test_neighbour_words_never_repaired_in():
    pages = [(7, ["end of the previous chapter goes right here.", "Chapter 2 Mr Fix It", "Our chapter text starts now and runs on."]),
             (8, ["more of our chapter text goes here today.", "Chapter 3 Next One", "The next chapter text that is not ours."])]
    before, own, after, notes = _own(pages, start_marker="Chapter 2 Mr Fix It", end_marker="Chapter 3 Next One")
    text = "# Chapter 2: Mr Fix It\n\nOur chapter text starts now and runs on.\n\nmore of our chapter text goes here today."
    fixed, record = guard(text, before, own, after, notes)
    assert fixed == text and record["gaps_found"] == 0
    assert "previous" not in fixed and "next" not in fixed.lower().replace("text", "")


def test_trailing_neighbour_block_trimmed():
    pages = [(8, ["Our chapter text ends on this very line.", "Chapter 3 Next One", "The next chapter text that is not ours at all."])]
    before, own, after, notes = _own(pages, end_marker="Chapter 3 Next One")
    text = "Our chapter text ends on this very line.\n\nThe next chapter text that is not ours at all."
    assert trim_neighbour(text, before, after, own) == "Our chapter text ends on this very line."


def test_marker_not_found_notes_and_does_not_repair_that_side():
    pages = [(7, ["Some other text from the previous chapter.", "A heading Docling wrote differently", "Our text."])]
    before, own, after, notes = _own(pages, start_marker="Chapter Two The Real Heading")
    assert any("start marker not found" in n for n in notes)
    fixed, record = guard("# Chapter Two\n\nOur text.", before, own, after, notes)
    assert "previous chapter" not in fixed
    assert record["gaps_repaired"] == 0 and record["unrepaired"]


def test_ocr_page_needs_8_words():
    pages = [(5, ["one two three four five six seven alpha beta gamma delta eight nine ten eleven twelve"])]
    _, own, _, _ = source_words(pages, set(), ocr_pages=frozenset({5}))
    text = "one two three four five six seven eight nine ten eleven twelve"
    assert find_gaps(own, text) == []  # 4 words missing on an OCR page: noise


def test_repair_that_does_not_help_is_undone(monkeypatch):
    import app.services.completeness as c
    pages = [(5, ["Alpha one two three four.", "Bravo five six seven eight."])]
    before, own, after, notes = _own(pages)
    monkeypatch.setattr(c, "put_back", lambda text, gaps: text + "\n\nunrelated words that help nothing at all")
    fixed, record = guard("Alpha one two three four.", before, own, after, notes)
    assert fixed == "Alpha one two three four." and record["gaps_repaired"] == 0


def test_title_line_kept():
    pages = [(5, ["Chapter 9 The End", "Our text starts here and goes on."])]
    before, own, after, notes = _own(pages, start_marker="Chapter 9 The End")
    text = "# Chapter 9: The End\n\nOur text starts here and goes on."
    assert guard(text, before, own, after, notes)[0] == text
    assert trim_neighbour(text, before, after, own).startswith("# Chapter 9: The End")


def test_hyphen_at_line_end_is_one_word():
    pages = [(5, ["We give an exam-", "ple of a long sentence that keeps going."])]
    _, own, _, _ = _own(pages)
    assert find_gaps(own, "We give an example of a long sentence that keeps going.") == []
