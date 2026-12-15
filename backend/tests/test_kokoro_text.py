"""Text to Kokoro phonemes: chunks Kokoro can take (<= 510 phonemes) and when each written word is spoken."""
import json
import os

import pytest

from app.services.kokoro.timing import Token, chunk_tokens, phonemes_of, word_times

FIXTURE = os.path.join(os.path.dirname(__file__), "data", "kokoro_timing_fixture.json")


def _fixture():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)["chunks"][0]


def _tokens(chunk):
    return [Token(t["text"], t["phonemes"], t["whitespace"]) for t in chunk["tokens"]]


def _word(n, phonemes="bˈɑ", ws=True):
    return Token(f"w{n}", phonemes, ws)


def test_phonemes_match_kokoro():
    chunk = _fixture()
    assert phonemes_of(_tokens(chunk)) == chunk["phonemes"]


def test_word_times_match_kokoro():
    chunk = _fixture()
    got = word_times(_tokens(chunk), chunk["durations"])
    want = [(t, s, e) for t, s, e in chunk["times"] if any(c.isalnum() for c in t)]
    assert got == [tuple(w) for w in want]


def test_written_text_kept():
    words = [w for w, _, _ in word_times(_tokens(_fixture()), _fixture()["durations"])]
    assert words == ["Why", "said", "the", "Doctor", "in", "1840", "the", "3rd", "parrot", "Polynesia",
                     "sang", "to", "Dab-Dab"]


def test_punctuation_not_a_word():
    words = [w for w, _, _ in word_times(_tokens(_fixture()), _fixture()["durations"])]
    assert not any(w in {",", "“", "”", "—", "."} for w in words)


def test_chunks_never_pass_limit():
    tokens = []
    for n in range(300):
        tokens.append(_word(n, "hˈɛloʊ", ws=n % 7 != 6))
        if n % 7 == 6:
            tokens.append(Token(".", ".", True))
    chunks = chunk_tokens(tokens)
    assert len(chunks) > 1
    assert all(len(phonemes_of(c)) <= 510 for c in chunks)
    assert [t for c in chunks for t in c] == tokens


def test_cut_after_sentence_end():
    tokens = []
    for n in range(150):
        tokens.append(_word(n, "hˈɛlo"))
        if n == 40:
            tokens.append(Token(".", ".", True))
    first = chunk_tokens(tokens)[0]
    assert first[-1].text == "."


def test_long_sentence_split_at_word():
    tokens = [_word(n, "abcde") for n in range(100)]  # 600 phonemes, no punctuation
    chunks = chunk_tokens(tokens)
    assert len(chunks) == 2
    assert all(len(phonemes_of(c)) <= 510 for c in chunks)
    assert [t for c in chunks for t in c] == tokens


def test_one_huge_token_truncated():
    chunks = chunk_tokens([Token("x" * 700, "a" * 700, False)])
    assert len(chunks) == 1 and len(phonemes_of(chunks[0])) == 510


@pytest.mark.kokoro
def test_phonemizer_real():
    from app import config
    from app.services.kokoro.espeak import EspeakProgram
    from app.services.kokoro.g2p import Phonemizer, spacy_model_dir

    folder = spacy_model_dir(config.KOKORO_DIR)
    if not folder:
        pytest.skip("spaCy model not set up (run scripts/download_models.py)")
    tokens = Phonemizer(folder, EspeakProgram(config.espeak_path())).tokens("Polynesia sat in Puddleby.")
    words = [t for t in tokens if any(c.isalnum() for c in t.text)]
    assert [t.text for t in words] == ["Polynesia", "sat", "in", "Puddleby"]
    assert all(t.phonemes for t in words)


def test_random_text_never_passes_limit():
    """Kokoro refuses a 511th phoneme; a space forgotten after a cut once let one through (The Prince and the Pauper)."""
    import random

    rnd = random.Random(1)
    for _ in range(1500):
        tokens = []
        for _ in range(rnd.randint(50, 300)):
            tokens.append(Token("w", "x" * rnd.randint(1, 12), True))
            if rnd.random() < 0.15:
                tokens[-1].whitespace = False
                tokens.append(Token(".", rnd.choice(".,;!—"), True))
        chunks = chunk_tokens(tokens)
        assert max(len(phonemes_of(c)) for c in chunks) <= 510
        assert [t for c in chunks for t in c] == tokens
