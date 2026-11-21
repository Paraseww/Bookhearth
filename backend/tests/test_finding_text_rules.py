"""Detector 4: dictionary and OCR-pattern rules over chapter words."""
from app.services.finding import DETECTORS, combine
from app.services.finding.text_rules import find


def _flagged(text):
    return [text[s["start"]:s["end"]] for s in find(text, {})]


def test_clean_prose_has_no_spots():
    text = (
        "# Chapter 3: Men Go to Their Caves\n\n"
        "Men and women cope with stress differently. \"Are you okay?\" she asked. "
        "He said, \"I'm fine, and I don't need help.\" Only 5 percent of his mind was there in 1990.\n\n"
        "- a bullet point with the 3rd item\n\n"
        "Zorblax the Martian visited www.example.com on Mondays."
    )
    assert find(text, {}) == []


def test_non_word_is_flagged():
    assert _flagged("He talked about his probiems every day.") == ["probiems"]


def test_capitalised_and_repeated_rare_words_are_ignored():
    # Capitalised (a name) and a rare word the chapter uses twice are not mistakes.
    text = "Qwzork came home. The flurbish was big. Another flurbish fell."
    assert find(text, {}) == []


def test_glued_lowercase_words():
    spots = find("They need understandingin greater detail.", {})
    assert [(s["kind"], s["detector"]) for s in spots] == [("word", "text_rules")]
    assert "glued" in spots[0]["reason"]


def test_one_used_as_pronoun_i():
    assert _flagged("Why do you think 1 am trying to solve this?") == ["1"]
    assert find("He waited 1 day and then 1 more.", {}) == []


def test_l_or_t_for_capital_i():
    assert _flagged('She said, "T\'m not getting paid enough."') == ["T'm"]
    assert _flagged("lt was late. lf only.") == ["lt", "lf"]


def test_rn_for_m_and_letter_confusions():
    assert _flagged("He wanted rnore time.") == ["rnore"]
    assert _flagged("She asked what was bothering het, then left.") == ["het"]


def test_digits_inside_words():
    assert _flagged("He needed he1p with the 2nd task.") == ["he1p"]


def test_spot_offsets_point_at_the_word():
    text = 'One "probiems," two.'
    (spot,) = find(text, {})
    assert text[spot["start"]:spot["end"]] == "probiems"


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
