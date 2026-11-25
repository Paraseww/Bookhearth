"""Applying layout edits: the pure op on blocks, and through the fix store with Undo."""
import pytest

from app.services.docling_service import DoclingService
from app.services.fixing.layout_fix import apply_edit

CH = "b_ch_1"


def test_join_with_space():
    assert apply_edit(["a", "b", "c"], {"op": "join", "first": 0, "last": 1, "sep": " "}) == (0, 1, ["a b"])


def test_join_drops_hyphen_when_sep_empty():
    assert apply_edit(["x exam-", "ple y"], {"op": "join", "first": 0, "last": 1, "sep": ""}) == (0, 1, ["x example y"])


def test_join_heading_keeps_first_level():
    assert apply_edit(["## One", "### Two"], {"op": "join_heading", "first": 0, "last": 1}) == (0, 1, ["## One Two"])


def test_plain_strips_marks():
    assert apply_edit(["a", "## b"], {"op": "plain", "first": 1, "last": 1, "join_prev": False}) == (1, 1, ["b"])


def test_plain_join_prev():
    assert apply_edit(["a", "## b"], {"op": "plain", "first": 1, "last": 1, "join_prev": True}) == (0, 1, ["a b"])


def test_to_list():
    got = apply_edit(["## One", "## Two"], {"op": "to_list", "first": 0, "last": 1})
    assert got == (0, 1, ["1. One\n2. Two"])


def test_remove_collapses_spaces():
    assert apply_edit(["a 12 b"], {"op": "remove", "first": 0, "last": 0, "text": "12", "at": 2}) == (0, 0, ["a b"])


def test_remove_number_only_block_drops_it():
    assert apply_edit(["a", "12"], {"op": "remove", "first": 1, "last": 1, "text": "12", "at": 0}) == (1, 1, [])


def test_remove_text_not_at_place_raises():
    with pytest.raises(ValueError):
        apply_edit(["1 and 1"], {"op": "remove", "first": 0, "last": 0, "text": "1", "at": 2})


def test_remove_needs_word_boundary():
    with pytest.raises(ValueError):
        apply_edit(["a 123 b"], {"op": "remove", "first": 0, "last": 0, "text": "12", "at": 2})


def test_remove_keeps_other_double_spaces():
    got = apply_edit(["a  b 12 c"], {"op": "remove", "first": 0, "last": 0, "text": "12", "at": 5})
    assert got == (0, 0, ["a  b c"])


def test_drop_notes_with_other_item_raises():
    blocks = ["p0", "**Notes**", "1 one", "2 two"]
    with pytest.raises(ValueError):
        apply_edit(blocks, {"op": "move", "first": 2, "last": 2, "to": 0, "drop_notes": True})


def test_drop_notes_without_heading_raises():
    with pytest.raises(ValueError):
        apply_edit(["p0", "p1", "item"], {"op": "move", "first": 2, "last": 2, "to": 0, "drop_notes": True})


def test_move_over_table_raises():
    with pytest.raises(ValueError):
        apply_edit(["p0", "| t |", "item"], {"op": "move", "first": 2, "last": 2, "to": 0})


def test_plain_join_prev_at_block_zero_raises():
    with pytest.raises(ValueError):
        apply_edit(["## a"], {"op": "plain", "first": 0, "last": 0, "join_prev": True})


def test_move_up_and_down():
    assert apply_edit(["p0", "p1", "n"], {"op": "move", "first": 2, "last": 2, "to": 0}) == (0, 2, ["p0", "n", "p1"])
    assert apply_edit(["n", "p1", "p2"], {"op": "move", "first": 0, "last": 0, "to": 1}) == (0, 1, ["p1", "n"])


def test_move_drop_notes_takes_heading_and_rule():
    blocks = ["p0", "p1", "---", "**Notes**", "1 item"]
    lo, hi, new = apply_edit(blocks, {"op": "move", "first": 4, "last": 4, "to": 0, "drop_notes": True})
    assert (lo, hi, new) == (0, 4, ["p0", "1 item", "p1"])


def test_reorder_permutes():
    got = apply_edit(["a", "b", "c"], {"op": "reorder", "first": 0, "last": 2, "order": [2, 1, 0]})
    assert got == (0, 2, ["c", "b", "a"])


def test_reorder_keeps_table_in_place():
    got = apply_edit(["a", "| t |", "c", "d"], {"op": "reorder", "first": 2, "last": 3, "order": [3, 2]})
    assert got == (2, 3, ["d", "c"])


def test_reorder_refuses_moving_a_table():
    with pytest.raises(ValueError):
        apply_edit(["a", "| t |", "c"], {"op": "reorder", "first": 0, "last": 2, "order": [1, 0, 2]})


def test_reorder_refuses_non_permutation():
    with pytest.raises(ValueError):
        apply_edit(["a", "b"], {"op": "reorder", "first": 0, "last": 1, "order": [0, 0]})


def test_apply_edit_refuses_table_pure():
    with pytest.raises(ValueError):
        apply_edit(["a", "| t |"], {"op": "join", "first": 0, "last": 1, "sep": " "})


def test_missing_block_raises():
    with pytest.raises(ValueError):
        apply_edit(["a"], {"op": "join", "first": 0, "last": 1, "sep": " "})


def _svc(tmp_path, text):
    service = DoclingService(storage_dir=str(tmp_path))
    with open(service._cache_path("b", CH), "w", encoding="utf-8") as f:
        f.write(text)
    return service


JOIN = {"op": "join", "first": 1, "last": 2, "sep": " "}


def test_apply_edit_stores_fix(tmp_path):
    svc = _svc(tmp_path, "# T\n\nfirst half,\n\nsecond half.\n\nend.")
    assert svc.apply_edit("b", CH, JOIN, "layout-1-2")
    assert svc.get_cached_markdown("b", CH) == "# T\n\nfirst half, second half.\n\nend."
    fix = svc._load_fixes("b", CH)["applied"][0]
    assert (fix["code"], fix["by"], fix["id"]) == ("layout_fix", "free", "layout-1-2")
    assert fix["before"] == ["first half,", "second half."]


def test_undo_join_restores_blocks(tmp_path):
    base = "# T\n\nfirst half,\n\nsecond half.\n\nthird,\n\nfourth."
    svc = _svc(tmp_path, base)
    assert svc.apply_edit("b", CH, {"op": "join", "first": 3, "last": 4, "sep": " "}, "layout-3-4")
    assert svc.apply_edit("b", CH, JOIN, "layout-1-2")
    assert svc.undo_fix("b", CH, "layout-1-2") == "# T\n\nfirst half,\n\nsecond half.\n\nthird, fourth."
    svc.undo_fix("b", CH, "layout-3-4")
    assert svc.get_cached_markdown("b", CH) == base


def test_undo_remove_number_only_block(tmp_path):
    base = "# T\n\ntext.\n\n12\n\nmore."
    svc = _svc(tmp_path, base)
    assert svc.apply_edit("b", CH, {"op": "remove", "first": 2, "last": 2, "text": "12", "at": 0}, "layout-1-1")
    assert svc.get_cached_markdown("b", CH) == "# T\n\ntext.\n\nmore."
    svc.undo_fix("b", CH, "layout-1-1")
    assert svc.get_cached_markdown("b", CH) == base


def test_apply_edit_refuses_table(tmp_path):
    svc = _svc(tmp_path, "a\n\n| t |\n\nb")
    assert not svc.apply_edit("b", CH, {"op": "join", "first": 0, "last": 1, "sep": " "}, "layout-0-1")
    assert svc._load_fixes("b", CH)["applied"] == []


def test_same_fix_id_twice_false(tmp_path):
    svc = _svc(tmp_path, "a\n\nb\n\nc\n\nd")
    assert svc.apply_edit("b", CH, {"op": "join", "first": 0, "last": 1, "sep": " "}, "layout-0-1")
    assert not svc.apply_edit("b", CH, {"op": "join", "first": 1, "last": 2, "sep": " "}, "layout-0-1")


def test_before_run_not_unique_false(tmp_path):
    svc = _svc(tmp_path, "a\n\nb\n\nx\n\na\n\nb")
    assert not svc.apply_edit("b", CH, {"op": "join", "first": 0, "last": 1, "sep": " "}, "layout-0-1")


def test_bad_edit_false(tmp_path):
    svc = _svc(tmp_path, "a\n\nb")
    assert not svc.apply_edit("b", CH, {"op": "join", "first": 0, "last": 5, "sep": " "}, "layout-0-5")


def test_undo_move_with_drop_notes(tmp_path):
    base = "p0\n\np1\n\n---\n\n**Notes**\n\n1 item"
    svc = _svc(tmp_path, base)
    assert svc.apply_edit("b", CH, {"op": "move", "first": 4, "last": 4, "to": 0, "drop_notes": True}, "layout-1-1")
    assert svc.get_cached_markdown("b", CH) == "p0\n\n1 item\n\np1"
    svc.undo_fix("b", CH, "layout-1-1")
    assert svc.get_cached_markdown("b", CH) == base


# --- word fixes located by content (resume after layout edits changed the block count) -------------
BASE_TEXT = "Alpha one.\n\nBeta two\n\nthree gamma.\n\nDelta four wrng here.\n\nEpsilon five."


def _word_svc(tmp_path):
    svc = DoclingService(storage_dir=str(tmp_path))
    with open(svc._cache_path("b", CH), "w", encoding="utf-8") as f:
        f.write(BASE_TEXT)
    return svc


def _span(text, needle):
    start = text.index(needle)
    return start, start + len(needle)


def test_resume_word_fix_after_layout_join_lands_in_right_block(tmp_path):
    svc = _word_svc(tmp_path)
    assert svc.apply_edit("b", CH, {"op": "join", "first": 1, "last": 2, "sep": " "}, "layout-1")
    start, end = _span(BASE_TEXT, "Delta four wrng here.")
    assert svc.apply_correction("b", CH, BASE_TEXT, start, end, "wrng", "wrong")
    assert svc.get_cached_markdown("b", CH) == (
        "Alpha one.\n\nBeta two three gamma.\n\nDelta four wrong here.\n\nEpsilon five.")


def test_word_fix_inside_joined_block_on_resume(tmp_path):
    svc = _word_svc(tmp_path)
    assert svc.apply_edit("b", CH, {"op": "join", "first": 1, "last": 2, "sep": " "}, "layout-1")
    start, end = _span(BASE_TEXT, "three gamma.")
    assert svc.apply_correction("b", CH, BASE_TEXT, start, end, "gamma", "gamme")
    assert "Beta two three gamme." in (svc.get_cached_markdown("b", CH) or "")


def test_word_fix_not_applied_to_other_block(tmp_path):
    svc = _word_svc(tmp_path)
    other = BASE_TEXT.replace("Epsilon five.", "Epsilon five.\n\nZeta six.")
    # the base block (index 4) has "five", but the current text has no such block and no containing one
    with open(svc._cache_path("b", CH), "w", encoding="utf-8") as f:
        f.write(BASE_TEXT.replace("Epsilon five.", "Other words five."))
    start, end = _span(other, "Epsilon five.")
    before = svc.get_cached_markdown("b", CH)
    assert svc.apply_correction("b", CH, other, start, end, "five", "six") is False
    assert svc.get_cached_markdown("b", CH) == before
