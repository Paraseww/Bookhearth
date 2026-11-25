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


def _damage(truth, ocr, edit):
    from scripts.score_layout_fix import apply_rows, damage
    rows = [{"status": "fixed", "edit": edit, "kind": "t", "reason": "r"}]
    fixed, accepted = apply_rows(ocr, rows)
    return damage(truth, ocr, fixed, accepted)


JOIN = {"op": "join", "first": 0, "last": 1, "sep": " "}


def test_wrong_join_is_a_new_error():
    out = _damage("A.\n\nB.", "A.\n\nB.", JOIN)
    assert [(e["kind"], e["what"]) for e in out] == [("layout", "merged")]


def test_right_join_is_not_new():
    assert _damage("A b.", "A\n\nb.", JOIN) == []


def _damage_edit(truth, ocr, edit, stats=None):
    from scripts.score_layout_fix import apply_rows, damage
    fixed, accepted = apply_rows(ocr, [{"status": "fixed", "edit": edit, "kind": "t", "reason": "r"}])
    return damage(truth, ocr, fixed, accepted, stats)


def test_misordered_move_is_a_new_error():
    text = "A one.\n\nB two.\n\nC three.\n\nD four."
    out = _damage_edit(text, text, {"op": "move", "first": 1, "last": 1, "to": 3})
    assert ("layout", "misordered") in [(e["kind"], e["what"]) for e in out]


def test_to_list_over_truth_blocks_is_a_new_error():
    out = _damage_edit("A one.\n\nB two.", "## A one.\n\n## B two.", {"op": "to_list", "first": 0, "last": 1})
    assert [(e["kind"], e["what"]) for e in out] == [("layout", "merged")]


def test_plain_join_prev_over_truth_break_is_a_new_error():
    out = _damage_edit("A one.\n\nB two.", "A one.\n\n## B two.", {"op": "plain", "first": 1, "last": 1, "join_prev": True})
    assert [(e["kind"], e["what"]) for e in out] == [("layout", "merged")]


def test_join_heading_over_truth_break_is_a_new_error():
    out = _damage_edit("# A one\n\n# B two", "# A one\n\n# B two", {"op": "join_heading", "first": 0, "last": 1})
    assert [(e["kind"], e["what"]) for e in out] == [("layout", "merged")]


def test_damage_counts_checked_and_skipped_boundaries():
    stats = {}
    _damage_edit("A one.\n\nB two.", "A one.\n\nB two.", JOIN, stats)
    assert stats == {"checked": 1, "skipped": 0}
    stats = {}
    assert _damage_edit("totally different", "A one.\n\nB two.", JOIN, stats) == []
    assert stats == {"checked": 0, "skipped": 1}
