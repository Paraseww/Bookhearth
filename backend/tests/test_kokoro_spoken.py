"""What a written word should sound like when Kokoro would read it wrongly: Roman numerals (spelled out as
letters) and footnote numbers glued to a word (read aloud as part of it). The page text never changes."""
import pytest

from app.services.kokoro.spoken import respell


def _say(text):
    """Respellings for every token of a paragraph split on spaces."""
    words = text.split()
    return dict(zip(words, respell(words), strict=True))


@pytest.mark.parametrize("text,word,said", [
    ("Chapter IV", "IV", "4"),
    ("CHAPTER XII", "XII", "12"),
    ("Book II", "II", "2"),
    ("Part V", "V", "5"),
    ("Chapter I", "I", "1"),
    ("World War II", "II", "2"),
    ("Type II diabetes", "II", "2"),
    ("Act III, Scene", "III,", "3"),
])
def test_numeral_after_a_section_word_is_a_number(text, word, said):
    assert _say(text)[word] == said


@pytest.mark.parametrize("text,word,said", [
    ("IV", "IV", "4"),
    ("VIII", "VIII", "8"),
    ("I", "I", "1"),
    ("XIV.", "XIV.", "14"),
])
def test_numeral_alone_is_a_heading_number(text, word, said):
    assert respell([text]) == [said]


@pytest.mark.parametrize("text,word,said", [
    ("the dread Henry VIII said", "VIII", "the 8th"),
    ("Louis XIV ruled", "XIV", "the 14th"),
    ("KING GEORGE III", "III", "the 3rd"),
])
def test_numeral_after_a_name_is_an_ordinal(text, word, said):
    assert _say(text)[word] == said


@pytest.mark.parametrize("text", [
    "Then I said no",
    "Malcolm X spoke",
    "an IV drip",
    "MIX IT UP",
    "DID he go",
    "Henry V",            # one letter after a name: could be a person's initial
])
def test_ordinary_words_stay(text):
    assert all(s is None for s in respell(text.split()))


def test_numeral_token_keeps_punctuation_tokens_apart():
    assert respell(["Chapter", "IV", "."]) == [None, "4", None]


def test_the_word_before_skips_punctuation():
    assert respell(["Henry", ",", "VIII"]) == [None, None, None]
    assert respell(["Chapter", ":", "IV"]) == [None, None, "4"]


@pytest.mark.parametrize("word,said", [
    ("prentices1", "prentices"),
    ('grievously!"3', 'grievously!"'),
    ("ended.12", "ended."),
    ("Darcy’s4", "Darcy’s"),
    ("do.9", "do."),  # Prince and the Pauper ch XII: "none other may do.9" was read "do nine"
    ("go!4", "go!"),
])
def test_footnote_number_glued_to_a_word_is_not_read(word, said):
    assert respell([word]) == [said]


@pytest.mark.parametrize("word", ["CC0", "MP3", "COVID19", "covid-19", "B12", "H2O", "2007", "1.0", "3rd", "mp3", "No.5", "no.5", "v.2", "Ch.3", "pp.12", "vs.2"])
def test_names_with_digits_stay(word):
    assert respell([word]) == [None]


@pytest.fixture(scope="module")
def phonemizer():
    from app import config
    from app.services.kokoro.g2p import Phonemizer, spacy_model_dir

    folder = spacy_model_dir(config.KOKORO_DIR)
    if not folder:
        pytest.skip("spaCy model not set up (run scripts/download_models.py)")
    return Phonemizer(folder)


def _sound(phonemizer, text, word):
    return next(t.phonemes for t in phonemizer.tokens(text) if t.text == word)


def test_chapter_numeral_sounds_like_the_number(phonemizer):
    assert _sound(phonemizer, "Chapter IV", "IV") == _sound(phonemizer, "Chapter four", "four")


def test_king_numeral_sounds_like_an_ordinal(phonemizer):
    tokens = phonemizer.tokens("Henry VIII said")
    assert [t.text for t in tokens] == ["Henry", "VIII", "said"]  # the written word stays
    eighth = " ".join(t.phonemes for t in phonemizer.tokens("the eighth"))
    assert next(t.phonemes for t in tokens if t.text == "VIII") == eighth


def test_footnote_number_not_spoken(phonemizer):
    assert _sound(phonemizer, "the prentices1 ran", "prentices1") == _sound(phonemizer, "the prentices ran",
                                                                              "prentices")


def test_audio_made_before_the_fix_is_not_reused():
    import hashlib

    from app.services.listening.script import _key
    from app.services.tts_service import TTSService

    old_unit = hashlib.sha256("v1|kokoro-1|af_heart|Chapter IV".encode("utf-8")).hexdigest()[:32]
    assert _key("af_heart", "Chapter IV") != old_unit
    old_chapter = hashlib.sha256("v6-kokoro:af_heart:1.00:Chapter IV".encode("utf-8")).hexdigest()[:16]
    assert TTSService.generate_cache_key(TTSService.__new__(TTSService), "Chapter IV", "af_heart", 1.0) != old_chapter


@pytest.mark.parametrize("tokens,said", [
    # spaCy cuts 'livelihood."12' into 'livelihood.' + '"12': the number alone was read "twelve" (Prince ch XIV).
    (["livelihood.", "”12"], [None, "”"]),
    (["present.", "”14", "Then"], [None, "”", None]),
    (["it.", ")3"], [None, ")"]),
])
def test_note_number_after_a_closing_mark_is_not_read(tokens, said):
    assert respell(tokens) == said


def test_a_quoted_number_is_still_read():
    assert respell(["“", "12", "”"]) == [None, None, None]
