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


@pytest.mark.parametrize(
    "text",
    ["Yesterday 1 demonstrated the trick.", "Then 1 gave her the key.", "Let me show how 1 demonstrate it.",
     "When 1 walked in, the room fell silent.", "So 1 decided to stay home.",
     "Tomorrow 1 meet her at noon.", "Now 1 bring the bread."],
)
def test_one_before_a_verb_like_word(text):
    spots = find(text, {})
    assert [text[s["start"]:s["end"]] for s in spots] == ["1"]
    assert spots[0]["reason"].startswith("pronoun_i")


@pytest.mark.parametrize(
    "text",
    ["It took 1 day to dry.", "Read 1 page each night.", "Only 1 of them came.", "He had 1 point to make.",
     "There was only 1 left on the shelf.", "Step 1 showed the way.", "See page 1 explained in full.",
     "The score went 3 to 1 walked off the field.", "We sold 1 book and 1 hundred cards.", "They had 1 drink and 1 run.",
     "Phase 1 began in the spring.", "Exercise 1 helped the most.", "Group 1 learned fast.",
     "Apartment 1 faced the sea.", "They won 1 match.", "The plan was simple. Phase 1 began at once."],
)
def test_one_as_a_number_before_nouns_or_near_numbers_is_kept(text):
    assert find(text, {}) == []


@pytest.mark.parametrize(
    "text, run",
    [("The sign said wh e e e a e on the door.", "wh e e e a e"), ("## WH M O EN\n\nThe story begins.", "WH M O EN"),
     ("They saw it th rn e o b in the dark.", "th rn e o b")],
)
def test_garbled_run_of_letter_fragments(text, run):
    spots = find(text, {})
    assert [(text[s["start"]:s["end"]], s["reason"].split(":")[0]) for s in spots] == [(run, "garbled_run")]


@pytest.mark.parametrize(
    "text",
    ["So I am a fan of it.", "Do so if I do go, as we do.", "J. R. R. Tolkien wrote it.", "Pick A or B as you like.",
     "Mr. and Mrs. Day met Dr. Lee at 5 a.m. on a TV show.", "It is up to us, oh my, so be it.",
     "Use the keys W A S D to move.", "Watch it on TV, a DVD or a CD at home.", "Grade it A B C or D.",
     "Name the letters x y z here."],
)
def test_real_short_words_and_initials_are_not_garbled(text):
    assert find(text, {}) == []


def test_capitalised_label_seen_before_another_number_is_kept():
    text = "Phase 2 was long. Phase 1 began again."
    assert find(text, {}) == []


@pytest.mark.parametrize(
    "text",
    ["In my classes 1 demonstrate the knot.", "After lunch 1 walked to the lake.", "For many years 1 believed it.",
     "The rain stopped. During the night 1 heard an owl."],
)
def test_one_after_a_short_opening_phrase(text):
    assert _flagged(text) == ["1"]


@pytest.mark.parametrize(
    "text",
    ["In Room 1 stood a chair.", "After the long walk along the cold river 1 noticed the boat.",
     "In the plan they made 1 demonstrated it."],
)
def test_one_after_a_capitalised_label_long_or_verb_phrase_is_kept(text):
    assert find(text, {}) == []


@pytest.mark.parametrize(
    "text",
    ["On page 1 explained the rest.", "In step 1 opened the lid.", "At level 1 learned the steps.",
     "In week 1 covered the basics.", "On day 1 arrived the boxes.", "In verse 1 spoke the singer.",
     "With version 1 shipped, we slept.", "In chapter 1 demonstrated a trick."],
)
def test_one_after_a_number_neighbour_noun_in_an_opening_phrase_is_kept(text):
    assert find(text, {}) == []


@pytest.mark.parametrize(
    "text, flagged",
    [
        ("the basis ∣ 𝑣�⟩ to the basis", ["𝑣�⟩"]),
        ("a quantum gate 𝐺� from the start", ["𝐺�"]),
        ("the states { | 𝛣�� ⟩, | 𝛣�� ⟩ } here", ["𝛣��", "𝛣��"]),
        ("a lone � mark", ["�"]),
    ],
)
def test_unreadable_character_is_flagged(text, flagged):
    # U+FFFD means the PDF had no letter for a glyph (math subscripts in a font with a broken map).
    assert _flagged(text) == flagged
    assert set(_reasons(text)) == {"unreadable"}
