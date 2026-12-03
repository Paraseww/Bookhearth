"""Detector 5: layout rules (split paragraphs, split headings, list items in Notes, stray numbers)."""
import pytest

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


@pytest.mark.parametrize("text", [
    "The computational basis is { | 0 0 ⟩, | 0 1 ⟩ , | 1 1 ⟩ } here.",
    "The initial state | 0 0 ⟩ is shown.",
    "The matrix rows are ( 1 1 ) and [ 0 0 ] in this case.",
    "The bits read 1 0 1 1 0 0 from left to right.",
])
def test_repeated_digit_inside_maths_is_not_a_page_number(text):
    # Qubit states and matrices set digits apart; a doubled page number stands between words.
    assert find(text, {}) == []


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


BODY = "Sleep well at night and the day goes better for everyone in the house, young and old alike. " * 3


def test_list_intro_then_numbered_points_with_paragraphs():
    text = (f"There are three needs:\n\n## 1. Rest\n\n{BODY}\n\n{BODY}\n\n## 2. Food\n\n{BODY}\n\n"
            f"## 3. Play\n\n{BODY}\n\nThe end.")
    spots = find(text, {})
    assert [text[s["start"]:s["end"]] for s in spots] == ["## 1. Rest", "## 2. Food", "## 3. Play"]
    assert {s["reason"].split(":")[0] for s in spots} == {"numbered_heading"}


def test_restarted_numbering_marks_both_point_runs():
    text = (f"Morning.\n\n## 1. Rest\n\n{BODY}\n\n## The Middle Part\n\n## 2. Food\n\n{BODY}\n\n"
            f"Evening.\n\n## 1. Rest\n\n{BODY}\n\n## 2. Food\n\n{BODY}")
    assert len([s for s in find(text, {}) if s["reason"].startswith("numbered_heading")]) == 4


def test_restarted_numbering_of_different_sections_is_kept():
    text = (f"Part one.\n\n## 1. Overview\n\n{BODY}\n\n## 2. Dataset\n\n{BODY}\n\n"
            f"Part two.\n\n## 1. Report\n\n{BODY}\n\n## 2. Code\n\n{BODY}")
    assert find(text, {}) == []


def test_a_markdown_link_line_is_not_repeated_text():
    assert find("See this.\n\n[https://example.com/a?id=12](https://example.com/a?id=12)\n\nText.", {}) == []


def test_short_numbered_sections_without_list_signals_are_kept():
    text = ("This report has three parts.\n\n## 1. Introduction\n\nWe set out the aim.\n\n"
            "## 2. Methods\n\nWe asked people.\n\n## 3. Results\n\nMost said yes.")
    assert find(text, {}) == []


def test_number_glued_to_the_heading_word_is_a_word_slip():
    text = "Kinds of need.\n\n## 1.Rest\n\nSleep well at night."
    assert [(s["kind"], text[s["start"]:s["end"]]) for s in find(text, {})] == [("word", "1.Rest")]


@pytest.mark.parametrize("text, part", [("## Garden Walk Garden Walk\n\nText.", "Garden Walk Garden Walk"),
                                        ("Intro.\n\n1.Rest 1. Rest\n\nText.", "1.Rest 1. Rest")])
def test_heading_or_short_line_repeated(text, part):
    spots = [s for s in find(text, {}) if s["reason"].startswith("repeated_text")]
    assert [(s["kind"], text[s["start"]:s["end"]]) for s in spots] == [("word", part)]


def test_author_repetition_without_numbers_in_a_line_is_kept():
    assert find("He knocked.\n\nKnock knock.\n\nBye bye.", {}) == []


def test_real_numbered_sections_are_kept():
    body = "The garden was quiet in the morning and the birds sang from tree to tree. " * 4
    text = (f"## 1. When the Morning Comes Early\n\n{body}\n\n{body}\n\n"
            f"## 2. When the Evening Comes Late\n\n{body}\n\n## 3. When the Night Falls\n\n{body}")
    assert find(text, {}) == []


def test_a_single_numbered_heading_is_kept():
    text = "## 1. Rest\n\nSleep well at night. Rest is the first need.\n\n## The Next Part\n\nMore text."
    assert find(text, {}) == []


def test_list_intro_points_too_far_apart_are_kept():
    long_body = "\n\n".join([BODY] * 6)  # about 1,750 characters between the points
    text = f"Contents:\n\n## 1. Rest\n\n{long_body}\n\n## 2. Food\n\n{long_body}"
    assert find(text, {}) == []
