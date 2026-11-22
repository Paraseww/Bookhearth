"""Detector 2: Tesseract reads the scanned pages again; confident disagreements become spots."""
import shutil

import pytest

from app.services.finding import DETECTORS, second_reader
from app.services.finding.page_pictures import page_pictures, scanned_pages
from app.services.finding.second_reader import find, find_in_lines, tsv_lines
from tests.finding_scans import make_scan, render_lines

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(*lines):
    """lines: (block, par, line, [(word, conf), ...]) -> Tesseract TSV text, one line below the other."""
    rows = [HEADER, "1\t1\t0\t0\t0\t0\t0\t0\t100\t100\t-1\t"]
    for k, (block, par, line, words) in enumerate(lines):
        top = 100 + 40 * k
        rows.append(f"4\t1\t{block}\t{par}\t{line}\t0\t0\t{top}\t10\t30\t-1\t")
        for n, (word, conf) in enumerate(words, 1):
            rows.append(f"5\t1\t{block}\t{par}\t{line}\t{n}\t{20 * n}\t{top}\t10\t30\t{conf}\t{word}")
    return "\n".join(rows) + "\n"


def _words(sentence, conf=96.0):
    return [(w, conf) for w in sentence.split()]


def _spots(text, *lines):
    return find_in_lines(text, tsv_lines(_tsv(*lines), page=1))


def test_tsv_lines_group_words_by_line_and_drop_list_markers():
    lines = tsv_lines(_tsv((1, 1, 1, [("1.", 95), ("Pack", 96), ("the", 91)]), (1, 1, 2, _words("bags now"))), page=4)
    assert [[w for w, _ in words] for words, _ in lines] == [["Pack", "the"], ["bags", "now"]]
    assert lines[0][0][1][1] == {"conf": 91.0, "box": (60, 100, 10, 30)}
    assert lines[0][1] == {"page": 4, "block": 1, "par": 1, "line": 1, "edge": True, "top": 100, "line_words": 2}
    assert [info["edge"] for _, info in lines] == [True, True]  # first and last line of the page


def test_confident_disagreement_is_a_word_spot():
    text = "The train left the station at noon and he waved."
    spots = _spots(text, (1, 1, 1, _words("The train left the station at noon and be waved.")))
    assert [(text[s["start"]:s["end"]], s["kind"]) for s in spots] == [("he", "word")]
    assert "'be'" in spots[0]["reason"] and spots[0]["detector"] == "second_reader"


def test_unsure_disagreement_is_ignored():
    text = "The train left the station at noon and he waved."
    words = _words("The train left the station at noon and be waved.")
    words[8] = ("be", 60.0)  # Tesseract unsure: its own misreadings spread across low confidences
    assert _spots(text, (1, 1, 1, words)) == []


def test_a_much_rarer_reading_is_tesseracts_own_slip():
    text = "We walked over the bridge."
    assert _spots(text, (1, 1, 1, _words("We walked aver the bridge."))) == []


def test_a_non_word_in_the_chapter_is_marked():
    text = "She solved the probiems quickly."
    spots = _spots(text, (1, 1, 1, _words("She solved the problems quickly.")))
    assert [text[s["start"]:s["end"]] for s in spots] == ["probiems"]


def test_glued_words_are_marked():
    text = "A quiet understandingin the room."
    spots = _spots(text, (1, 1, 1, _words("A quiet understanding in the room.")))
    assert [text[s["start"]:s["end"]] for s in spots] == ["understandingin"]


def test_punctuation_case_quotes_and_line_end_hyphens_are_not_disagreements():
    text = "“Don’t go,” she said, and the example ended—quietly."
    lines = [(1, 1, 1, _words('"don\'t go" She said and the exam-')), (1, 1, 2, _words("ple ended - quietly"))]
    assert _spots(text, *lines) == []


def test_a_word_the_chapter_lacks_is_a_missing_point():
    text = "He opened the door and left."
    spots = _spots(text, (1, 1, 1, _words("Top line")), (2, 1, 1, _words("He opened the front door and left.")),
                   (3, 1, 1, _words("Bottom line")))
    assert len(spots) == 1
    assert spots[0]["start"] == spots[0]["end"] == text.index("the") + 3
    assert "'front'" in spots[0]["reason"]


def test_page_numbers_and_long_runs_are_not_missing_points():
    text = "He opened the door and left."
    lines = [(1, 1, 1, _words("He opened the door")), (2, 1, 1, _words("27")),
             (3, 1, 1, _words("and a footnote here left."))]
    assert _spots(text, *lines) == []


def test_words_tesseract_did_not_read_give_no_spot():
    text = "He opened the heavy old door and left."
    assert _spots(text, (1, 1, 1, _words("He opened the door and left."))) == []


def test_paragraph_split_in_the_chapter_is_a_layout_spot():
    text = "The rain kept falling all day.\n\nThe river rose over the old wall."
    lines = [(1, 1, 1, _words("The rain kept falling all day.")), (1, 1, 2, _words("The river rose over the old wall."))]
    spots = _spots(text, *lines)
    assert [(text[s["start"]:s["end"]], s["kind"]) for s in spots] == [("day.\n\nThe", "layout")]


def test_real_paragraph_break_and_heading_give_no_layout_spot():
    text = "The rain kept falling all day.\n\n## Morning\n\nThe river rose over the old wall."
    lines = [(1, 1, 1, _words("The rain kept falling all day.")), (1, 2, 1, _words("Morning")),
             (1, 2, 2, _words("The river rose over the old wall."))]
    assert _spots(text, *lines) == []


def test_page_break_gives_no_layout_spot():
    text = "The rain kept falling all day.\n\nThe river rose over the old wall."
    lines = tsv_lines(_tsv((1, 1, 1, _words("The rain kept falling all day."))), page=1)
    lines += tsv_lines(_tsv((1, 1, 1, _words("The river rose over the old wall."))), page=2)
    assert find_in_lines(text, lines) == []


def test_registered_detector():
    assert DETECTORS["second_reader"] is find


def test_computer_made_pages_get_no_spots(sample_pdf, monkeypatch):
    monkeypatch.setattr(second_reader, "run_tesseract", lambda *a: pytest.fail("must not read text pages"))
    assert find("Some text.", {"pdf_path": sample_pdf, "pages": [1, 2, 3]}) == []


def test_scanned_pages_only(tmp_path, sample_pdf):
    scan = make_scan(tmp_path / "scan.pdf", [["One line of text."], ["Another line."]])
    assert scanned_pages({"pdf_path": scan, "pages": [1, 2]}) == [1, 2]
    assert scanned_pages({"pdf_path": scan, "pages": [2]}) == [2]
    assert scanned_pages({"pdf_path": sample_pdf, "pages": [1, 2, 3]}) == []
    assert scanned_pages({}) == []


def test_page_pictures_use_the_embedded_picture_at_its_own_resolution(tmp_path, sample_pdf):
    scan = make_scan(tmp_path / "scan.pdf", [["One line of text."]], dpi=150)
    [(page, image, dpi)] = list(page_pictures(scan, [1]))
    assert (page, dpi) == (1, 150)
    assert image.size == render_lines(["One line of text."], dpi=150).size
    import pypdfium2

    width = pypdfium2.PdfDocument(sample_pdf)[0].get_width()
    [(_, rendered, dpi)] = list(page_pictures(sample_pdf, [1]))  # not a single picture: rendered
    assert dpi == 300 and abs(rendered.width - width / 72 * 300) <= 1


def test_find_reads_each_scanned_page_with_tesseract(tmp_path, monkeypatch):
    scan = make_scan(tmp_path / "scan.pdf", [["first page"], ["second page"]], dpi=100)
    seen = []

    def fake(image, dpi):
        seen.append(dpi)
        return _tsv((1, 1, 1, _words("The train left at noon and be waved." if len(seen) == 2 else "Hello.")))

    monkeypatch.setattr(second_reader, "run_tesseract", fake)
    monkeypatch.setattr(second_reader, "tesseract_path", lambda: "/usr/bin/tesseract")
    text = "Hello.\n\nThe train left at noon and he waved."
    spots = find(text, {"pdf_path": scan, "pages": [1, 2]})
    assert seen == [100, 100]
    assert [text[s["start"]:s["end"]] for s in spots] == ["he"]


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_real_tesseract_reads_a_generated_page():
    image = render_lines(["The quiet garden was full of", "yellow flowers in the summer."], dpi=300)
    lines = tsv_lines(second_reader.run_tesseract(image, 300), page=1)
    read = " ".join(w for words, _ in lines for w, _ in words)
    assert "garden" in read and "flowers" in read
    assert find_in_lines("The quiet garden was full of yellow flowers in the summer.", lines) == []


def test_far_more_plausible_reading_needs_less_confidence():
    text = "She walked to the market and bougbt some bread."
    words = _words("She walked to the market and bought some bread.")
    words[6] = ("bought", 82.0)
    assert [text[s["start"]:s["end"]] for s in _spots(text, (1, 1, 1, words))] == ["bougbt"]
    words[6] = ("bought", 75.0)
    assert _spots(text, (1, 1, 1, words)) == []


def test_similar_plausibility_still_needs_high_confidence():
    text = "The train left the station at noon and he waved."
    words = _words("The train left the station at noon and be waved.")
    words[8] = ("be", 85.0)
    assert _spots(text, (1, 1, 1, words)) == []


def test_glued_words_split_by_tesseract_need_little_confidence():
    text = "They walked past theHarbour slowly."
    words = _words("They walked past the Harbour. slowly.")
    words[3], words[4] = ("the", 93.0), ("Harbour.", 55.0)
    assert [text[s["start"]:s["end"]] for s in _spots(text, (1, 1, 1, words))] == ["theHarbour"]


def test_words_split_in_the_chapter_but_joined_by_tesseract_need_full_confidence():
    text = "They walked past the harbour slowly."
    words = _words("They walked past theharbour slowly.")
    words[3] = ("theharbour", 60.0)
    assert _spots(text, (1, 1, 1, words)) == []


def test_garbled_run_in_the_chapter_is_marked():
    text = "The morning was calm. ae se e ae e es ot. The end came."
    words = _words("The morning was calm. She opened the window and looked at the garden. The end came.")
    spots = _spots(text, (1, 1, 1, words))
    assert [text[s["start"]:s["end"]] for s in spots] == ["ae se e ae e es ot"]


def test_long_disagreement_of_real_words_is_not_marked():
    text = "The morning was calm and the river was very quiet today. The end came."
    words = _words("The morning was calm. She opened the window and looked at the garden. The end came.")
    assert _spots(text, (1, 1, 1, words)) == []


def test_apostrophes_count_in_the_comparison():
    text = "He said dont go."
    spots = _spots(text, (1, 1, 1, _words("He said don't go.")))
    assert [text[s["start"]:s["end"]] for s in spots] == ["dont"]


def test_running_header_and_footer_lines_give_no_missing_points():
    text = "He opened the door and left the house early."
    lines = tsv_lines(_tsv((1, 1, 1, _words("Rivers Contents")), (2, 1, 1, _words("He opened the door")),
                           (2, 1, 2, _words("and left the house early.")), (3, 1, 1, _words("Page xii"))), page=1)
    assert find_in_lines(text, lines) == []


def test_roman_page_numbers_are_page_numbers():
    text = "He opened the door and left the house early."
    lines = [(2, 1, 1, _words("He opened the door")), (2, 1, 2, _words("xiv")),
             (2, 1, 3, _words("and left the house early.")), (3, 1, 1, _words("Last line here"))]
    assert _spots(text, (1, 1, 1, _words("Top line")), *lines) == []


def test_a_missing_word_mid_page_is_still_found():
    text = "He opened the door and left."
    lines = [(1, 1, 1, _words("Top line")), (2, 1, 1, _words("He opened the front door and left.")),
             (3, 1, 1, _words("Bottom line"))]
    spots = _spots(text, *lines)
    assert [s["start"] == s["end"] for s in spots] == [True]


def test_rotated_or_transformed_picture_is_rendered(tmp_path):
    from tests.finding_scans import make_scan

    import pypdfium2

    scan = make_scan(tmp_path / "scan.pdf", [["One line of text."]], dpi=150)
    pdf = pypdfium2.PdfDocument(scan)
    pdf[0].set_rotation(90)
    pdf.save(str(tmp_path / "rot.pdf"))
    pdf.close()
    [(_, image, dpi)] = list(page_pictures(str(tmp_path / "rot.pdf"), [1]))
    assert dpi == 300 and image.width > image.height  # rendered as shown: turned a quarter


def test_a_number_read_against_words_is_no_evidence():
    text = "She was also smothering him with care."
    words = _words("She was 68 with care.")
    words[2] = ("68", 92.0)
    assert _spots(text, (1, 1, 1, words)) == []
    words[2] = ("68", 80.0)
    assert _spots(text, (1, 1, 1, words)) == []


def test_lower_bar_needs_an_equal_word_count():
    text = "She walked to the market and bougbt some bread."
    words = _words("She walked to the market and bou ght some bread.")
    words[6], words[7] = ("bou", 82.0), ("ght", 82.0)
    assert _spots(text, (1, 1, 1, words)) == []


def test_numbers_against_numbers_still_count():
    text = "The house was built in 1996 by the river."
    words = _words("The house was built in 1990 by the river.")
    assert [text[s["start"]:s["end"]] for s in _spots(text, (1, 1, 1, words))] == ["1996"]


def test_a_lowercase_word_like_a_roman_numeral_is_not_a_page_number():
    text = "He opened the door and left the house early."
    lines = [(1, 1, 1, _words("Top line")), (2, 1, 1, _words("He opened the door and mix left the house early.")),
             (3, 1, 1, _words("Bottom line"))]
    spots = _spots(text, *lines)
    assert [s["start"] == s["end"] for s in spots] == [True]
