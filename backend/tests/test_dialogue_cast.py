"""One cast per book: who speaks each quote, and each character's fixed voice."""
from app.services.dialogue.cast import apply_answer, assign_voices, new_cast, voice_of
from app.services.dialogue.quotes import Quote

FEMALE = ["af_bella", "af_nicole"]
MALE = ["am_fenrir", "am_puck"]


def _quotes(n):
    return [Quote(q=i) for i in range(1, n + 1)]


def _answer(chars, speakers):
    return {"characters": [{"name": n, "gender": g} for n, g in chars],
            "quotes": [{"q": q, "speaker": s} for q, s in speakers.items()]}


def test_new_character_gets_next_free_voice():
    cast = new_cast()
    who = apply_answer(cast, _answer([("Tom", "male"), ("Nan", "female")], {1: "Tom", 2: "Nan", 3: "Tom"}),
                       _quotes(3), "ch1")
    assert who == {1: "Tom", 2: "Nan", 3: "Tom"}
    assign_voices(cast, {"Tom", "Nan"}, FEMALE, MALE)
    assert voice_of(cast, "Tom", "af_heart") == "am_fenrir"
    assert voice_of(cast, "Nan", "af_heart") == "af_bella"


def test_voice_never_changes():
    cast = new_cast()
    apply_answer(cast, _answer([("Tom", "male")], {1: "Tom"}), _quotes(1), "ch1")
    assign_voices(cast, {"Tom"}, FEMALE, MALE)
    # A later chapter where a new man speaks far more than Tom: Tom keeps his voice.
    apply_answer(cast, _answer([("Edward", "male"), ("Tom", "male")], {q: "Edward" for q in range(1, 10)}),
                 _quotes(9), "ch2")
    assign_voices(cast, {"Edward"}, FEMALE, MALE)
    assert voice_of(cast, "Tom", "af_heart") == "am_fenrir"
    assert voice_of(cast, "Edward", "af_heart") == "am_puck"


def test_known_names_reused_case_insensitive():
    cast = new_cast()
    apply_answer(cast, _answer([("Prince Edward", "male")], {1: "Prince Edward"}), _quotes(1), "ch1")
    who = apply_answer(cast, _answer([("prince edward", "male")], {1: "PRINCE EDWARD"}), _quotes(1), "ch2")
    assert who == {1: "Prince Edward"}
    assert list(cast["characters"]) == ["Prince Edward"]
    assert cast["characters"]["Prince Edward"]["lines"] == 2


def test_pool_exhausted_shares_minor_voice_not_in_same_chapter():
    cast = new_cast()
    apply_answer(cast, _answer([("Tom", "male"), ("John", "male")], {1: "Tom", 2: "Tom", 3: "John"}), _quotes(3), "ch1")
    assign_voices(cast, {"Tom", "John"}, FEMALE, MALE)
    # ch2: a third man speaks with Tom; John is not in ch2, so the new man shares John's (minor) voice.
    apply_answer(cast, _answer([("Hugo", "male"), ("Tom", "male")], {1: "Hugo", 2: "Tom"}), _quotes(2), "ch2")
    assign_voices(cast, {"Hugo", "Tom"}, FEMALE, MALE)
    assert voice_of(cast, "Hugo", "af_heart") == voice_of(cast, "John", "af_heart") == "am_puck"
    assert voice_of(cast, "Tom", "af_heart") == "am_fenrir"


def test_unknown_speaker_is_narrator():
    cast = new_cast()
    who = apply_answer(cast, _answer([("Voice", "unknown")], {1: "narrator", 2: "Voice", 3: "Ghost", 4: ""}),
                       _quotes(4), "ch1")
    assign_voices(cast, set(who.values()), FEMALE, MALE)
    assert who[1] == "narrator" and who[4] == "narrator"
    assert voice_of(cast, "Voice", "af_heart") == "af_heart"  # no gender: the narrator reads it
    assert voice_of(cast, "Ghost", "af_heart") == "af_heart"  # a speaker not in the character list
    assert voice_of(cast, "narrator", "am_michael") == "am_michael"


def test_answers_for_quotes_not_in_the_chapter_are_ignored():
    cast = new_cast()
    who = apply_answer(cast, _answer([("Tom", "male")], {1: "Tom", 7: "Tom", "x": "Tom"}), _quotes(2), "ch1")
    assert who == {1: "Tom", 2: "narrator"}
