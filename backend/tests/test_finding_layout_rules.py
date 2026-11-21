"""Detector 5: layout rules (split paragraphs, split headings, list items in Notes, stray numbers)."""
from app.services.finding import DETECTORS
from app.services.finding.layout_rules import find


def _spots(text):
    return [(s["kind"], text[s["start"]:s["end"]]) for s in find(text, {})]


def test_clean_layout_has_no_spots():
    text = (
        "# Part 2: A Walk by the River\n\n"
        "## THE MORNING\n\n"
        "The garden was quiet. The birds sang.\n\n"
        "They made a list:\n\n"
        "- \"We need more bread.\"\n"
        "- \"The fence is broken.\"\n\n"
        "Only 5 percent of the town was awake.\n\n"
        "**Notes**\n\n"
        "- 1 A real footnote linked from the text.\n"
        "- * Another footnote."
    )
    assert find(text, {}) == []


def test_paragraph_split_mid_sentence():
    text = "The boat drifted slowly towards the\n\nharbour. Nobody was waiting."
    assert _spots(text) == [("layout", "the\n\nharbour.")]


def test_paragraph_split_open_end_capital_start():
    text = "She wrote a letter to her cousin,\n\nAnna, about the trip."
    assert _spots(text) == [("layout", "cousin,\n\nAnna,")]


def test_split_after_lowercase_word_before_lowercase_start():
    text = "We packed the tent and\n\nthe stove before dawn."
    assert _spots(text) == [("layout", "and\n\nthe")]


def test_complete_sentence_then_capital_is_not_split():
    assert find("The rain stopped.\n\nThen the sun came out.", {}) == []


def test_heading_split_into_two():
    text = "## Chapter 7\n\n## The Long Road Home\n\nText here."
    (spot,) = find(text, {})
    assert spot["kind"] == "layout"
    assert text[spot["start"]:spot["end"]] == "## Chapter 7\n\n## The Long Road Home"


def test_heading_split_with_roman_part_and_lowercase_rest():
    assert len(find("# Part IV\n\n# Winter Comes\n\nText.", {})) == 1
    assert len(find("## The Shape of\n\n## things to come\n\nText.", {})) == 1


def test_part_then_chapter_label_is_not_a_split():
    assert find("# Part One\n\n## Chapter 1\n\nText.", {}) == []


def test_list_item_in_notes_without_footnote_marker():
    text = "Some text.\n\n**Notes**\n\n- · \"Please bring the blue umbrella.\""
    assert _spots(text) == [("layout", "\"Please bring the blue umbrella.\"")]


def test_paragraph_under_footnotes_heading_without_marker():
    text = "Body.\n\n## Footnotes\n\nThe river was cold that year.\n\n## Next Part\n\nMore body."
    assert _spots(text) == [("layout", "The river was cold that year.")]


def test_stray_repeated_number():
    text = "## Chapter 7 7\n\nText."
    assert _spots(text) == [("word", "7")]
    (spot,) = find(text, {})
    assert spot["start"] == text.index("7 7") + 2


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


def test_paragraph_continued_as_a_false_heading():
    text = "The garden was quiet and the birds sang from one\n\n## tree to the next. Nobody came.\n\nThe end."
    assert _spots(text) == [("layout", "one\n\n## tree to the next. Nobody came.")]


def test_long_sentence_heading_after_an_open_paragraph():
    text = "The garden was quiet and the birds sang from the\n\n## Old Oak Tree That Stood Beside The River Bank"
    assert [k for k, _ in _spots(text)] == ["layout"]


def test_real_heading_after_an_open_paragraph_is_kept():
    text = "They made a list of what to bring\n\n## The Morning\n\nThe garden was quiet."
    assert find(text, {}) == []


def _reason_names(text):
    return [s["reason"].split(":")[0] for s in find(text, {})]


def test_numbered_points_read_as_headings():
    text = "There are three kinds:\n\n## 1. Rest\n\n## 2. Food\n\n## 3. Play\n\nEach matters."
    assert _spots(text) == [("layout", "## 1. Rest\n\n## 2. Food\n\n## 3. Play")]
    assert _reason_names(text) == ["numbered_heading"]


def test_short_numbered_headings_with_short_text_between():
    text = "Kinds of need.\n\n## 1. Rest\n\nSleep well at night.\n\n## 2. Food\n\nEat with friends.\n\nThe end."
    assert _spots(text) == [("layout", "## 1. Rest\n\nSleep well at night.\n\n## 2. Food")]


def test_number_glued_to_the_heading_word():
    text = "Kinds of need.\n\n## 1.Rest\n\nSleep well at night."
    assert _spots(text) == [("layout", "## 1.Rest")]


def test_real_numbered_sections_are_kept():
    body = "The garden was quiet in the morning and the birds sang from tree to tree. " * 4
    text = (f"## 1. When the Morning Comes Early\n\n{body}\n\n{body}\n\n"
            f"## 2. When the Evening Comes Late\n\n{body}\n\n## 3. When the Night Falls\n\n{body}")
    assert find(text, {}) == []


def test_a_single_numbered_heading_is_kept():
    text = "## 1. Rest\n\nSleep well at night. Rest is the first need.\n\n## The Next Part\n\nMore text."
    assert find(text, {}) == []
