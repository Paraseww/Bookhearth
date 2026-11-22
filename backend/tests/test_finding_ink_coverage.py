"""Detector 3: lines of ink on a scanned page that no reading covers are dropped text."""
import shutil

import pytest

from app.services.finding import DEFAULT_DETECTORS, DETECTORS, ink_coverage, second_reader
from app.services.finding.ink_coverage import find, find_on_pages, ink_lines
from tests.finding_scans import make_scan, page_tsv, render_page

A = "The morning train left the station on time."
B = "Rain fell softly over the quiet green hills."
C = "A small boat drifted slowly along the river."
D = "Children played near the old stone bridge."
E = "Bright lanterns hung above the narrow street."
HEADING = "Second Part"


def _spots(text, *pages):
    """pages: (items, read, readings) per page -> spots, with Tesseract's TSV mocked from the drawn boxes."""
    built = []
    for number, (items, read, readings) in enumerate(pages, 1):
        image, lines = render_page(items)
        built.append((number, image, 150, page_tsv(lines, read, readings)))
    return find_on_pages(text, built)


def _at(text, word):
    return text.index(word) + len(word)


def test_ink_lines_sort_text_from_rules_pictures_and_marks():
    image, _ = render_page([("text", A), ("heading", HEADING), ("text", B), ("rule",), ("picture",),
                            ("text", C), ("number", "12")])
    lines = ink_lines(image, 150)
    assert [line.kind for line in lines] == ["text", "text", "text", "rule", "picture", "text", "mark"]
    heights = [line.height for line in lines]
    assert heights[1] > 1.5 * heights[0]  # the heading's letters are twice as tall


def test_ink_lines_on_a_tilted_page():
    image, _ = render_page([("text", A), ("text", B), ("text", C), ("text", D), ("text", E)], tilt=1.5)
    assert [line.kind for line in ink_lines(image, 150)] == ["text"] * 5


def test_a_line_nobody_read_is_a_missing_point():
    text = f"{A} {B} {D}"
    spots = _spots(text, ([("text", A), ("text", B), ("text", C), ("text", D)], {0, 1, 3}, None))
    assert [(s["start"], s["end"], s["kind"], s["detector"]) for s in spots] == [
        (_at(text, "hills"), _at(text, "hills"), "word", "ink_coverage")]
    assert "page 1" in spots[0]["reason"] and "heading?" not in spots[0]["reason"]


def test_a_line_tesseract_read_but_the_chapter_lacks_is_a_missing_point():
    text = f"{A} {B} {D}"
    spots = _spots(text, ([("text", A), ("text", B), ("text", C), ("text", D)], None, None))
    assert [s["start"] for s in spots] == [_at(text, "hills")]


def test_a_line_the_chapter_has_gives_no_spot():
    text = f"{A} {B} {C} {D}"
    items = [("text", A), ("text", B), ("text", C), ("text", D)]
    assert _spots(text, (items, {0, 1, 3}, None)) == []  # Tesseract missed it, the chapter has it
    assert _spots(text, (items, None, {2: "Xq zzv wrrk kkp qqd"})) == []  # misread, the chapter has it


def test_a_line_whose_neighbour_tesseract_misread_is_still_found():
    text = f"{A} {B} {D}"
    items = [("text", A), ("text", B), ("text", C), ("text", D)]
    spots = _spots(text, (items, {0, 1, 3}, {1: "Rain fell softly over the quiet green hilts."}))
    assert [s["start"] for s in spots] == [_at(text, "hills")]


def test_a_dropped_heading_says_heading():
    text = f"{A} {B}\n\n{C} {D}"
    items = [("text", A), ("text", B), ("heading", HEADING), ("text", C), ("text", D)]
    spots = _spots(text, (items, {0, 1, 3, 4}, None))
    assert [s["start"] for s in spots] == [_at(text, "hills")]
    assert "heading?" in spots[0]["reason"]


def test_a_dropped_first_line_of_the_chapter():
    text = f"{A} {B} {C}"
    spots = _spots(text, ([("heading", HEADING), ("text", A), ("text", B), ("text", C)], {1, 2, 3}, None))
    assert [(s["start"], s["end"]) for s in spots] == [(0, 0)]


def test_a_dropped_line_at_a_page_break():
    text = f"{A} {B} {C} {D}"
    spots = _spots(text, ([("text", A), ("text", B), ("text", E)], {0, 1}, None),
                   ([("text", C), ("text", D)], None, None))
    assert [s["start"] for s in spots] == [_at(text, "hills")]
    assert "page 1" in spots[0]["reason"]


def test_rules_pictures_and_page_numbers_give_no_spots():
    text = f"{A} {B} {C}"
    items = [("text", A), ("rule",), ("text", B), ("picture",), ("text", C), ("number", "12")]
    assert _spots(text, (items, {0, 2, 4}, None)) == []
    assert _spots(text, (items, None, None)) == []  # the page number read as well


def test_a_repeated_running_header_gives_no_spot():
    text = f"{A} {B} {C} {D}"
    header = ("text", "Quiet Hills Journal")
    assert _spots(text, ([header, ("gap",), ("text", A), ("text", B)], None, None),
                  ([header, ("gap",), ("text", C), ("text", D)], None, None)) == []
    assert _spots(text, ([header, ("gap",), ("text", A), ("text", B)], {2, 3}, None),
                  ([header, ("gap",), ("text", C), ("text", D)], {2, 3}, None)) == []  # unread as well


def test_a_dropped_first_line_of_a_later_page_is_found():
    text = f"{A} {B} {D} {E}"
    spots = _spots(text, ([("text", A), ("text", B)], None, None),
                   ([("text", C), ("text", D), ("text", E)], {1, 2}, None))
    assert [s["start"] for s in spots] == [_at(text, "hills")]
    assert "page 2" in spots[0]["reason"]


def test_registered_detector():
    assert DETECTORS["ink_coverage"] is find
    assert "ink_coverage" in DEFAULT_DETECTORS


def test_computer_made_pages_get_no_spots(sample_pdf, monkeypatch):
    monkeypatch.setattr(second_reader, "run_tesseract", lambda *a: pytest.fail("must not read text pages"))
    assert find("Some text.", {"pdf_path": sample_pdf, "pages": [1, 2, 3]}) == []


def test_tesseract_reads_each_page_once_for_both_detectors(tmp_path, monkeypatch):
    scan = make_scan(tmp_path / "scan.pdf", [["first page"], ["second page"]], dpi=100)
    calls = []

    def fake(image, dpi):
        calls.append(dpi)
        return page_tsv([])

    monkeypatch.setattr(second_reader, "run_tesseract", fake)
    monkeypatch.setattr(second_reader, "tesseract_path", lambda: "/usr/bin/tesseract")
    context = {"pdf_path": scan, "pages": [1, 2]}
    second_reader.find("first page\n\nsecond page", context)
    ink_coverage.find("first page\n\nsecond page", context)
    assert calls == [100, 100]


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_real_tesseract_on_a_generated_scan(tmp_path):
    image, _ = render_page([("text", A), ("text", B), ("text", C), ("text", D)], dpi=200)
    scan = tmp_path / "scan.pdf"
    image.convert("RGB").save(str(scan), "PDF", resolution=200)
    context = {"pdf_path": str(scan), "pages": [1]}
    assert find(f"{A} {B} {C} {D}", context) == []
    text = f"{A} {B} {D}"
    assert [s["start"] for s in find(text, context)] == [_at(text, "hills")]


def test_a_line_moved_elsewhere_in_the_chapter_is_not_missing():
    moved = "Small boats drifted by."
    text = f"{A} {B} {D}\n\nNotes\n\n- {moved}"  # the line's text turns up further on (moved, not lost)
    assert _spots(text, ([("text", A), ("text", B), ("text", moved), ("text", D)], None, None)) == []
