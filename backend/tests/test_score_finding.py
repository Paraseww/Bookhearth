"""Scoring harness: answer key from truth vs OCR, and found / missed / false-alarm counts."""
from scripts.score_finding import answer_key, hits, score

TRUTH = """# Chapter 3: Men Go to Their Caves

He talked about his problems with her, then he left.

Then they rested. He said "I'm tired."

- "I'm not getting paid enough at work."
- "Our house is small."

The end of it. They slept well that night and woke up early, ready for a new day of work and talk."""

OCR = """## Chapter 3 3

## Men Go to Their Caves

He talked about his probiems with het, then

he left.

Then they rested. He said "I’m tired."

- "Our house is small."

The endof it. They slept well that night and woke up early, ready for a new day of work and talk.

**Notes**

- · "T'm not getting paid enough at work.\""""


def _key(truth, ocr):
    return [(e["kind"], e["what"], ocr[e["start"]:e["end"]]) for e in answer_key(truth, ocr)]


def test_identical_text_has_no_errors():
    assert answer_key(TRUTH, TRUTH) == []


def test_formatting_differences_are_not_errors():
    truth = "# Title\n\nHe said 'I’m fine.'\n\n- one item"
    ocr = "## Title\n\nHe  said 'I'm fine.'\n\n* one item"
    assert answer_key(truth, ocr) == []


def test_answer_key_word_errors():
    word = [(what, text) for kind, what, text in _key(TRUTH, OCR) if kind == "word"]
    assert ("extra", "3") in word
    assert ("replace", "probiems") in word
    assert ("replace", "het") in word
    assert ("replace", "endof") in word
    # The moved list item is aligned with its truth text, so "T'm" is a word error too.
    assert ("replace", "T'm") in word
    assert len(word) == 5


def test_answer_key_layout_errors():
    layout = [(what, text) for kind, what, text in _key(TRUTH, OCR) if kind == "layout"]
    # Title split in two counts once; one paragraph split; one list item moved into Notes.
    assert [what for what, _ in layout] == ["split", "split", "moved"]
    assert layout[1][1] == "then\n\nhe"
    assert "getting paid enough" in layout[2][1]


def test_missing_word_is_a_point_error_matched_within_one_word():
    truth = "He walked to the old store."
    ocr = "He walked to the store."
    (err,) = answer_key(truth, ocr)
    assert err["what"] == "missing" and err["start"] == err["end"]
    at = ocr.index("store")
    assert hits({"start": at, "end": at + 5}, err)
    assert not hits({"start": 0, "end": 2}, err)


def test_score_counts_each_error_and_spot_once():
    errors = [
        {"start": 0, "end": 5, "kind": "word"},
        {"start": 10, "end": 15, "kind": "word"},
        {"start": 30, "end": 32, "kind": "layout"},
    ]
    spots = [
        {"start": 1, "end": 2, "kind": "word", "detector": "a", "reason": ""},
        {"start": 3, "end": 4, "kind": "word", "detector": "a", "reason": ""},  # same error again
        {"start": 50, "end": 52, "kind": "word", "detector": "a", "reason": ""},  # false alarm
        {"start": 31, "end": 31, "kind": "layout", "detector": "b", "reason": ""},
    ]
    result = score(errors, spots)
    assert result["word"]["found"] == 1 and result["word"]["errors"] == 2
    assert result["word"]["recall"] == 0.5
    assert result["word"]["spots"] == 3 and result["word"]["hits"] == 2
    assert result["word"]["precision"] == 2 / 3
    assert result["layout"]["recall"] == 1.0 and result["layout"]["precision"] == 1.0
    assert [s["start"] for s in result["false_alarms"]] == [50]
    assert [e["start"] for e in result["missed"]] == [10]
