"""Detector 1: words RapidOCR was unsure of, found again in the chapter text."""
import pytest

from app.services.finding import DETECTORS, ocr_confidence
from app.services.finding.ocr_confidence import SCORE_MAX, find, find_in_lines
from tests.finding_scans import make_scan


def _line(sentence, scores=None):
    words = sentence.split()
    scores = scores or {}
    return ([(w, {"score": scores.get(w, 0.99)}) for w in words], {})


def test_unsure_word_is_marked_in_the_chapter_text():
    text = "## Rain\n\nThe rain kept falling all day."
    spots = find_in_lines(text, [_line("Rain"), _line("The rain kept fallirg all day.", {"fallirg": SCORE_MAX - 0.1})])
    assert [(text[s["start"]:s["end"]], s["kind"], s["detector"]) for s in spots] == [
        ("falling", "word", "ocr_confidence")]
    assert "score 0.40" in spots[0]["reason"]


def test_sure_words_give_no_spots():
    text = "The rain kept falling all day."
    assert find_in_lines(text, [_line("The rain kept falling all day.", {"rain": SCORE_MAX})]) == []


def test_unsure_word_the_chapter_lacks_gives_no_spot():
    text = "The rain kept falling all day."
    assert find_in_lines(text, [_line("The rain kept on falling all day.", {"on": 0.1})]) == []


def test_registered_detector():
    assert DETECTORS["ocr_confidence"] is find


def test_computer_made_pages_get_no_spots(sample_pdf, monkeypatch):
    monkeypatch.setattr(ocr_confidence, "read_page", lambda image: pytest.fail("must not read text pages"))
    assert find("Some text.", {"pdf_path": sample_pdf, "pages": [1, 2, 3]}) == []


def test_find_reads_each_scanned_page(tmp_path, monkeypatch):
    scan = make_scan(tmp_path / "scan.pdf", [["first"], ["second"]], dpi=100)
    pages = iter([[_line("Hello.")], [_line("The rain kept falling all day.", {"kept": 0.2})]])
    monkeypatch.setattr(ocr_confidence, "read_page", lambda image: next(pages))
    text = "Hello.\n\nThe rain kept falling all day."
    assert [text[s["start"]:s["end"]] for s in find(text, {"pdf_path": scan, "pages": [1, 2]})] == ["kept"]


def test_read_page_keeps_a_score_per_word(monkeypatch):
    class Result:
        word_results = ((("The", 0.99, None), ("rain", 0.42, None)), ())

    from app.services import scanned_layout

    monkeypatch.setattr(scanned_layout, "_engine", lambda kind: (lambda *a, **k: Result()) if kind == "words" else None)
    from PIL import Image

    lines = ocr_confidence.read_page(Image.new("RGB", (10, 10), "white"))
    assert lines == [([("The", {"score": 0.99}), ("rain", {"score": 0.42})], {})]


def test_ocr_confidence_is_opt_in():
    from app.services.finding import DEFAULT_DETECTORS, find_all

    assert "ocr_confidence" not in DEFAULT_DETECTORS and "second_reader" in DEFAULT_DETECTORS
    assert set(DEFAULT_DETECTORS) < set(DETECTORS)
    find_all("Some text.", {})  # runs only the default detectors
