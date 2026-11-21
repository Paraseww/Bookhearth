"""Detector 4: dictionary and OCR-pattern rules over chapter words (neutral, made-up text)."""
import pytest

from app.services.finding import DETECTORS, combine
from app.services.finding.text_rules import find


def _flagged(text):
    return [text[s["start"]:s["end"]] for s in find(text, {})]


def _reasons(text):
    return [s["reason"].split(":")[0] for s in find(text, {})]


def test_clean_prose_has_no_spots():
    text = (
        "# Part 2: A Walk by the River\n\n"
        "The garden was quiet in the morning. \"Is it raining?\" she asked. "
        "He said, \"I'm fine, and I don't need an umbrella.\" Only 5 percent of the town was awake in 1990.\n\n"
        "- a bullet point with the 3rd item and 5km to go\n\n"
        "Qwelrin the baker visited www.example.com on Mondays."
    )
    assert find(text, {}) == []


@pytest.mark.parametrize("word", ["kitchcn", "gardcn", "yesterdav", "walkecl"])
def test_non_word_is_flagged(word):
    assert _flagged(f"They sat in the {word} for a while.") == [word]


def test_capitalised_and_repeated_rare_words_are_ignored():
    # Capitalised (a name) and a rare word the chapter uses twice are not mistakes.
    text = "Qwzork came home. The flurbish was big. Another flurbish fell."
    assert find(text, {}) == []


@pytest.mark.parametrize("word", ["becausethe", "windowand", "readingthe"])
def test_glued_lowercase_words(word):
    spots = find(f"She stopped {word} rain started.", {})
    assert [(s["kind"], s["detector"]) for s in spots] == [("word", "text_rules")]
    assert spots[0]["reason"].startswith("glued")


@pytest.mark.parametrize("text", ["Why do you think 1 am late?", "Then 1 think we should go.", "Yes, 1 was there."])
def test_one_used_as_pronoun_i(text):
    assert _flagged(text) == ["1"]


def test_one_as_a_number_is_kept():
    assert find("He waited 1 day and then 1 more.", {}) == []


def test_l_or_t_for_capital_i():
    assert _flagged('She said, "T\'m busy today."') == ["T'm"]
    assert _flagged("We met; l've heard of you.") == ["l've"]
    assert _flagged("lt was late. Tf only.") == ["lt", "Tf"]


@pytest.mark.parametrize(
    "word, meant",
    [("rnore", "more"), ("sornething", "something"), ("vvhen", "when"), ("cloes", "does"),
     ("tbe", "the"), ("aud", "and")],
)
def test_ocr_letter_swaps(word, meant):
    spots = find(f"We will see {word} it comes.", {})
    assert [s["reason"] for s in spots] == [f"letter_swap: '{word}' may be '{meant}'"]


def test_common_words_with_swappable_letters_are_kept():
    assert find("A modern clock can turn and burn.", {}) == []


@pytest.mark.parametrize("word", ["he1p", "f1ower", "rnay0r"])
def test_digits_inside_words(word):
    assert word in _flagged(f"They needed {word} with the 2nd task.")


def test_spot_offsets_point_at_the_word():
    text = 'One "kitchcn," two.'
    (spot,) = find(text, {})
    assert text[spot["start"]:spot["end"]] == "kitchcn"


def test_registered_detector():
    assert DETECTORS["text_rules"] is find


def test_combine_merges_overlapping_spots():
    spots = [
        {"start": 0, "end": 5, "kind": "word", "detector": "a", "reason": "x"},
        {"start": 3, "end": 8, "kind": "word", "detector": "b", "reason": "y"},
        {"start": 20, "end": 22, "kind": "word", "detector": "a", "reason": "z"},
    ]
    merged = combine(spots)
    assert [(s["start"], s["end"], s["detector"]) for s in merged] == [(0, 8, "a+b"), (20, 22, "a")]


@pytest.mark.parametrize("word", ["theHarbour", "ofGardens", "andWindows"])
def test_glued_word_with_a_capital_inside(word):
    spots = find(f"They walked past {word} slowly.", {})
    assert [s["reason"].split(":")[0] for s in spots] == ["glued"]


def test_names_with_a_capital_inside_are_kept():
    assert find("She bought an iPhone at McDonald's and watched YouTube with DeShawn.", {}) == []


@pytest.mark.parametrize("word", ["Im", "dont", "cant", "Ive", "theyre", "thats"])
def test_missing_apostrophe(word):
    spots = find(f"Well, {word} sure about the garden.", {})
    assert [(t["reason"].split(":")[0]) for t in spots] == ["apostrophe"]


def test_words_that_are_fine_without_an_apostrophe_are_kept():
    text = "Its roof was red. We were well, and the shed lets light in. Hell froze. Years passed."
    assert find(text, {}) == []


def test_t_or_l_for_i_without_the_apostrophe():
    assert _flagged("Then Tm going home.") == ["Tm"]
