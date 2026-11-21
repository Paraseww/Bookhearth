"""Detector 5: layout rules (split paragraphs, split headings, list items in Notes, stray numbers)."""
from app.services.finding import DETECTORS
from app.services.finding.layout_rules import find


def _spots(text):
    return [(s["kind"], text[s["start"]:s["end"]]) for s in find(text, {})]


def test_clean_layout_has_no_spots():
    text = (
        "# Chapter 3: Men Go to Their Caves\n\n"
        "## COPING WITH STRESS\n\n"
        "He was quiet. She talked.\n\n"
        "Then they listened:\n\n"
        "- \"I'm not getting paid enough.\"\n"
        "- \"Our house is small.\"\n\n"
        "Only 5 percent of his mind was there.\n\n"
        "**Notes**\n\n"
        "- 1 A real footnote linked from the text.\n"
        "- * Another footnote."
    )
    assert find(text, {}) == []


def test_paragraph_split_mid_sentence():
    text = "He became distant and preoccupied in his\n\nrelationships. For example, at home."
    assert _spots(text) == [("layout", "his\n\nrelationships.")]


def test_paragraph_split_open_end_capital_start():
    text = "He talked to his wife,\n\nMary, about it."
    assert _spots(text) == [("layout", "wife,\n\nMary,")]


def test_complete_sentence_then_lowercase_quote_is_not_split():
    assert find("He was done.\n\nThen she spoke.", {}) == []


def test_heading_split_into_two():
    text = "## Chapter 3\n\n## Men Go to Their Caves\n\nText here."
    (spot,) = find(text, {})
    assert spot["kind"] == "layout"
    assert text[spot["start"]:spot["end"]] == "## Chapter 3\n\n## Men Go to Their Caves"


def test_part_then_chapter_label_is_not_a_split():
    assert find("# Part One\n\n## Chapter 1\n\nText.", {}) == []


def test_list_item_in_notes_without_footnote_marker():
    text = "Some text.\n\n**Notes**\n\n- · \"I'm not getting paid enough at work.\""
    assert _spots(text) == [("layout", "\"I'm not getting paid enough at work.\"")]


def test_stray_repeated_number():
    text = "## Chapter 3 3\n\nText."
    assert _spots(text) == [("word", "3")]
    (spot,) = find(text, {})
    assert spot["start"] == text.index("3 3") + 2


def test_lone_page_number_block_and_number_after_sentence():
    text = "He left.\n\n47\n\nShe stayed. 48 Then she went home."
    assert _spots(text) == [("word", "47"), ("word", "48")]


def test_registered_detector():
    assert DETECTORS["layout_rules"] is find


def test_blocks_match_split_blocks_with_one_char_block():
    from app.services.finding.spots import blocks_with_spans
    from app.services.quality_check import split_blocks

    text = "Para one.\n\n-\n\n**Notes**\n\n  \n\n- item\n"
    spans = list(blocks_with_spans(text))
    assert [b for _, _, b in spans] == split_blocks(text)
    assert all(text[s:e] == b for s, e, b in spans)
