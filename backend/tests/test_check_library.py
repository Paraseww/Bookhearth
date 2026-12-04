"""The test library's pass/fail rules (scripts/check_library.py)."""
import importlib.util
import os

_spec = importlib.util.spec_from_file_location(
    "check_library", os.path.join(os.path.dirname(__file__), "..", "scripts", "check_library.py"))
check_library = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_library)


def test_text_chapter_must_be_995():
    assert check_library.chapter_problems({"not_lost": 0.996, "ocr_pages": 0}) == []
    assert check_library.chapter_problems({"not_lost": 0.99, "ocr_pages": 0}) == ["not_lost 0.99 < 0.995"]


def test_scanned_chapter_must_be_97():
    assert check_library.chapter_problems({"not_lost": 0.975, "ocr_pages": 3}) == []
    assert check_library.chapter_problems({"not_lost": 0.95, "ocr_pages": 3}) == ["not_lost 0.95 < 0.97"]


def test_guard_error_and_lost_input_fail():
    assert check_library.chapter_problems({"error": "boom"}) == ["guard error: boom"]
    assert check_library.chapter_problems({"not_lost": 1.0, "ocr_pages": 0}, removed_input=["some words"]) == \
        ["guard removed text: some words"]


def test_contents_only_front_section_passes():
    assert check_library.chapter_problems({"notes": ["contents page only"]}) == []


def test_removed_input_words():
    before = "Alpha beta gamma delta epsilon.\n\nZeta eta theta iota kappa."
    assert check_library.removed_input(before, before + "\n\nNew words put back here.") == []
    assert check_library.removed_input(before, "Alpha beta gamma delta epsilon.") == ["zeta eta theta iota"]
