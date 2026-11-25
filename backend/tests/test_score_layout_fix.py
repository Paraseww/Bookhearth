"""The "new errors made" matching of scripts/score_layout_fix.py, on tiny strings."""
from scripts.score_finding import answer_key
from scripts.score_layout_fix import compare

TRUTH = "The boat drifted past the mill and then the bridge came.\n\nThen they rested all day long by the water."


def _table(ocr, fixed):
    return compare(answer_key(TRUTH, ocr), ocr, answer_key(TRUTH, fixed), fixed)


def test_join_fixes_split_without_new_errors():
    ocr = "The boat drifted past the mill and\n\nthen the bridge came.\n\nThen they rested all day long by the water."
    fixed = TRUTH
    t = _table(ocr, fixed)[("layout", "split")]
    assert (t["before"], t["after"], t["fixed"], t["left"], t["new"]) == (1, 0, 1, 0, [])


def test_unchanged_error_is_left_not_new():
    ocr = "The boat drifted past the mill and\n\nthen the bridge came.\n\nThen they rested all day long by the water."
    t = _table(ocr, ocr)[("layout", "split")]
    assert (t["fixed"], t["left"], t["new"]) == (0, 1, [])


def test_new_break_is_a_new_error():
    broken = TRUTH.replace("then the bridge", "then\n\nthe bridge")
    t = _table(TRUTH, broken)[("layout", "split")]
    assert (t["before"], t["after"], len(t["new"])) == (0, 1, 1)


def test_word_error_counted_once_in_both():
    ocr = TRUTH.replace("mill", "rnill")
    t = _table(ocr, ocr.replace("and then", "and\n\nthen"))
    assert t[("word", "replace")]["left"] == 1 and t[("word", "replace")]["new"] == []
    assert len(t[("layout", "split")]["new"]) == 1
