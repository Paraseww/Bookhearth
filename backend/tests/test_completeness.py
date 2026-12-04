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


def test_common_phrase_inside_a_lost_passage_does_not_split_it():
    lost = ("The equation is an expression of the principle of conservation of energy in every closed system "
            "and it holds for every particle we can find.")
    kept_a = "We start with the first idea of this chapter and keep reading on."
    kept_b = "Later we return to the principle of conservation of energy once more here."
    pages = [(5, [kept_a, lost]), (6, [kept_b])]
    _, own, _, _ = _own(pages)
    text = kept_a + "\n\n" + kept_b
    gaps = find_gaps(own, text)
    assert len(gaps) == 1 and " ".join(w.text for w in gaps[0].words) == lost
    assert put_back(text, gaps) == "\n\n".join([kept_a, lost, kept_b])


def test_repeated_phrases_elsewhere_do_not_hide_a_lost_passage():
    # Karafyllidis page 19: the lost text says what other paragraphs of the chapter repeat many times.
    lost = ("We are only interested in whether the upper side is the one with the letter H or the one "
            "with the letter T. An ordinary coin is called a classical coin.")
    kept = ["Let us suppose that we have a coin on a table with two sides to look at.",
            "When the vector lies along the H axis, the upper side of the coin is the one with the letter H.",
            "Later we ask once more whether the upper side is the one with the letter H or the one with "
            "the letter T after a toss."]
    pages = [(5, [kept[0], lost]), (6, kept[1:])]
    _, own, _, _ = _own(pages)
    text = "\n\n".join(kept)
    fixed = put_back(text, find_gaps(own, text))
    assert fixed == "\n\n".join([kept[0] + " " + lost, kept[1], kept[2]]) \
        or fixed == "\n\n".join([kept[0], lost, kept[1], kept[2]])


def test_interleaved_two_column_lines_are_not_gaps():
    # pdfium can read a two-column page line by line across both columns; Docling reads each column whole.
    left = ["The left column begins with this first line", "and carries on with its second line here",
            "then closes with a third and final line."]
    right = ["Over in the right column a new idea starts", "which keeps going on the next line down",
             "and ends with the last words of the page."]
    pages = [(5, [x for pair in zip(left, right, strict=True) for x in pair])]
    _, own, _, _ = _own(pages)
    text = " ".join(left) + "\n\n" + " ".join(right)
    assert find_gaps(own, text) == []


def test_a_lost_line_sharing_phrases_with_another_sentence_is_still_lost():
    lost = ["A classical coin can be found with either letter facing up, and in that case we say",
            "that the coin is in the H state or in the T state."]
    kept = ["Let us suppose that we have a coin on a table with two sides to look at.",
            "Now suppose that we are somehow able to perceive and handle quantum things.",
            "As we have said, a classical coin can be found either in the H state or in the T state."]
    pages = [(5, [kept[0]] + lost + [kept[1]]), (6, [kept[2]])]
    _, own, _, _ = _own(pages)
    text = "\n\n".join(kept)
    gaps = find_gaps(own, text)
    assert [" ".join(w.text for w in g.words) for g in gaps] == [" ".join(lost)]


def test_restored_text_keeps_its_paragraphs_and_caption():
    lines = ["This is the first paragraph and its opening line runs right across the page,",
             "its second line also runs across the whole width of the printed page,",
             "and it ends here.",
             "Figure 1.1 The two sides of the coin.",
             "The second paragraph opens with another long line that runs across the page",
             "and closes on a short line."]
    pages = [(5, ["Opening words of the chapter stay where they are."] + lines),
             (6, ["The chapter goes on after the lost part right here."])]
    _, own, _, _ = _own(pages)
    text = "Opening words of the chapter stay where they are.\n\nThe chapter goes on after the lost part right here."
    blocks = put_back(text, find_gaps(own, text)).split("\n\n")
    assert blocks == [
        "Opening words of the chapter stay where they are.",
        " ".join(lines[:3]), lines[3], " ".join(lines[4:]),
        "The chapter goes on after the lost part right here.",
    ]


def test_equation_symbols_are_never_put_back():
    pages = [(5, ["We start the chapter with some ordinary words here.", "𝑖ℏ 𝜕𝑡 𝛹(𝑥,𝑡) c− ℏ! 2𝑚 𝜕𝑥! 𝑉(𝑥 (1.36)",
                  "And the chapter carries on with more ordinary words."])]
    _, own, _, _ = _own(pages)
    text = "We start the chapter with some ordinary words here.\n\nAnd the chapter carries on with more ordinary words."
    fixed, record = guard(text, [], own, [], [])
    assert fixed == text and record["gaps_repaired"] == 0
    assert record["unrepaired"] and record["unrepaired"][0].startswith("𝑖ℏ")


def test_text_in_other_alphabets_is_put_back():
    lost = "Η κβαντική κατάσταση περιγράφεται από ένα διάνυσμα στον χώρο."
    pages = [(5, ["Ο κλασικός κόσμος είναι απλός και γνωστός σε όλους μας.", lost,
                  "Στο επόμενο κεφάλαιο θα δούμε περισσότερα παραδείγματα."])]
    _, own, _, _ = _own(pages)
    text = "Ο κλασικός κόσμος είναι απλός και γνωστός σε όλους μας.\n\nΣτο επόμενο κεφάλαιο θα δούμε περισσότερα παραδείγματα."
    assert lost in guard(text, [], own, [], [])[0]


def test_dash_style_does_not_matter():
    pages = [(5, ["Since energy is something we can measure—something real—the eigenvalues",
                  "of the matrix must also be real numbers in every case we meet."])]
    _, own, _, _ = _own(pages)
    text = ("Since energy is something we can measure-something real-the eigenvalues of the matrix must also be "
            "real numbers in every case we meet.")
    assert find_gaps(own, text) == []


def test_coverage_counts_words_not_equation_symbols():
    pages = [(5, ["We start the chapter with some ordinary words here.", "𝑖ℏ 𝜕𝑡 𝛹(𝑥,𝑡) c− ℏ! 2𝑚 𝜕𝑥! 𝑉(𝑥 (1.36)",
                  "And the chapter carries on with more ordinary words."])]
    _, own, _, _ = _own(pages)
    text = "We start the chapter with some ordinary words here.\n\nAnd the chapter carries on with more ordinary words."
    assert coverage(own, text) == 1.0


def test_a_lost_heading_whose_words_appear_elsewhere_comes_back():
    lost = ["1.1 Two-state quantum systems",
            "Let us suppose that we have a coin on a table that shows two letters on its two sides."]
    kept = ["We begin this chapter with a few words on what lies ahead for the reader.",
            "Later we return to two-state quantum systems and look at them in much more detail."]
    pages = [(5, [kept[0]] + lost), (6, [kept[1]])]
    _, own, _, _ = _own(pages)
    text = "\n\n".join(kept)
    assert put_back(text, find_gaps(own, text)).split("\n\n") == [kept[0], "## " + lost[0], lost[1], kept[1]]


def test_text_read_differently_is_not_lost():
    # The chapter has a misread version of the passage in its place: it is not added a second time.
    good = "The old letter was found in a drawer of the desk that stood by the window for years."
    misread = "Tbe o1d lettcr wa5 fonnd im a drawcr af tle dcsk tbat stoed by tbe wimdow far ycars."
    pages = [(5, ["We start the chapter with a few plain words here today.", good,
                  "And the chapter carries on with more plain words after it."])]
    _, own, _, _ = source_words(pages, set(), ocr_pages=frozenset({5}))
    text = ("We start the chapter with a few plain words here today.\n\n" + misread +
            "\n\nAnd the chapter carries on with more plain words after it.")
    fixed, record = guard(text, [], own, [], [])
    assert fixed == text and record["gaps_repaired"] == 0
    assert any("read differently" in n for n in record["notes"])


def test_record_counts_text_read_differently_as_not_lost():
    good = "The old letter was found in a drawer of the desk that stood by the window for years."
    misread = "Tbe o1d lettcr wa5 fonnd im a drawcr af tle dcsk tbat stoed by tbe wimdow far ycars."
    pages = [(5, ["We start the chapter with a few plain words here today.", good,
                  "And the chapter carries on with more plain words after it."])]
    _, own, _, _ = source_words(pages, set())
    text = ("We start the chapter with a few plain words here today.\n\n" + misread +
            "\n\nAnd the chapter carries on with more plain words after it.")
    record = guard(text, [], own, [], [])[1]
    assert record["coverage"] < 0.7  # matched word for word
    assert record["not_lost"] == 1.0  # but nothing is missing: the passage is there, read differently


def test_chapter_own_running_header_is_not_a_gap():
    # Think Python: every other page of a chapter carries "2 Chapter 1. The way of the program" on top.
    pages = []
    for p in range(1, 9):
        top = [f"{p} Chapter 1. The way of the program"] if p % 2 == 0 else []
        pages.append((p, top + [f"Body text of page {p} goes on and on about programs here."]))
    _, own, _, _ = source_words(pages, running_lines(pages, min_count=2))
    text = "\n\n".join(f"Body text of page {p} goes on and on about programs here." for p in range(1, 9))
    assert find_gaps(own, text) == []


def test_header_docling_labelled_with_its_number_apart_is_not_a_gap():
    pages = [(5, ["24 A Long Running Header Line Of This Book", "Body words of the page go on and on and on here."])]
    _, own, _, _ = source_words(pages, {"a long running header line of this book"})
    assert find_gaps(own, "Body words of the page go on and on and on here.") == []


def test_headers_with_roman_page_numbers_are_not_gaps():
    pages = []
    for p, top in ((12, "xii Preface"), (13, "Preface xiii"), (14, "xiv Preface"), (15, "Preface xv")):
        pages.append((p, [top, f"Body of page {p} keeps telling the reader about the book here."]))
    _, own, _, _ = source_words(pages, running_lines(pages, min_count=2))
    text = "\n\n".join(f"Body of page {p} keeps telling the reader about the book here." for p in range(12, 16))
    assert find_gaps(own, text) == []


def test_chapter_heading_ending_in_a_number_is_not_a_page_header():
    pages = [(11, ["11", "Chapter\xa01", "Men Are from Mars", "The story starts on this very page with many words."])]
    before, own, after, notes = source_words(pages, set(), start_marker="Chapter 1")
    assert notes == [] and own[0].text == "Chapter"


def test_scattered_scraps_around_equations_are_not_lost_passages():
    # Inline maths: "from the basis |v> to the basis |u>" is shown as an equation picture; three-word scraps
    # of it do not line up word for word, but nothing is left behind.
    lines = []
    for k in range(6):
        lines += [f"Paragraph {k} explains the next step of the long derivation in plain words here.", "we obtain:"]
    pages = [(5, lines)]
    _, own, _, _ = source_words(pages, set())
    text = "\n\n".join(f"Paragraph {k} explains the next step of the long derivation in plain words here."
                       for k in range(6))
    record = guard(text, [], own, [], [])[1]
    assert record["coverage"] < 0.9
    assert record["not_lost"] == 1.0


def test_equation_runs_left_out_do_not_count_as_text_left_behind():
    pages = [(5, ["We start the chapter with some ordinary words here.",
                  "𝐶𝑁𝑂𝑇 0 0 0 0 1 0 0 0 0 1 0 1 0 z form in the basis 𝛣00 𝛣0' 𝛣'0 is: 𝑈P 𝐶𝑁𝑂𝑇 𝑈P 1 x 1",
                  "And the chapter carries on with more ordinary words."])]
    _, own, _, _ = source_words(pages, set())
    text = "We start the chapter with some ordinary words here.\n\nAnd the chapter carries on with more ordinary words."
    assert guard(text, [], own, [], [])[1]["not_lost"] == 1.0


def test_short_line_the_chapter_has_between_two_lost_passages_is_not_shown_twice():
    lost_a = "The first lost paragraph tells how the ship left the harbour in a storm at night."
    caption = "Figure 2.1 The old harbour."
    lost_b = "The second lost paragraph tells how the crew reached the island after many weeks."
    kept_a = "We start this chapter on the quiet shore where the story begins for everyone."
    kept_b = "The chapter goes on after the lost part with the crew walking up to the village."
    pages = [(5, [kept_a, lost_a, caption, lost_b, kept_b])]
    _, own, _, _ = _own(pages)
    text = "\n\n".join([kept_a, caption, kept_b])
    fixed, _ = guard(text, [], own, [], [])
    assert fixed.count("Figure 2.1 The old harbour") == 1
    assert lost_a in fixed and lost_b in fixed


def test_put_back_as_blocks_never_joins_a_paragraph():
    pages = [(5, ["The quick brown fox jumps over the lazy dog and then", "it runs far away into the deep dark",
                  "forest where nobody can ever find it again."])]
    _, own, _, _ = _own(pages)
    text = "The quick brown fox jumps over the lazy dog and then forest where nobody can ever find it again."
    fixed = put_back(text, find_gaps(own, text), inline=False)
    assert fixed.split("\n\n")[1] == "it runs far away into the deep dark"
