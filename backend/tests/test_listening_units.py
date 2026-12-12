"""Units spoken chunk by chunk, cached losslessly, and one continuous MP3 per listening session."""
import io
import json
import os

import numpy as np
import soundfile as sf

from app.services.kokoro.engine import SAMPLE_RATE, Speaker
from app.services.kokoro.timing import WATERFALL, Token
from app.services.listening.encoder import ENCODER_DELAY_MS, StreamEncoder
from app.services.listening.units import UnitStore

MP3_FRAME = 576  # samples per MPEG-2 layer III frame at 24 kHz


class Engine:
    """One sound frame count (4) per phoneme id, like the real model's durations; remembers every call."""

    def __init__(self):
        self.calls = []

    def speak(self, phonemes, voice):
        self.calls.append(phonemes)
        dur = np.full(len(phonemes) + 2, 4)
        return np.linspace(-0.5, 0.5, int(dur.sum()) * 600).astype(np.float32), dur


class Phonemes:
    """Words sound like themselves; punctuation at a word's end is its own token (as misaki gives it)."""

    def tokens(self, text):
        out = []
        for w in text.split():
            core = w.rstrip(".,;:!?")
            if core:
                out.append(Token(core, core.lower(), core == w))
            for i, mark in enumerate(w[len(core):]):
                out.append(Token(mark, mark, i == len(w) - len(core) - 1))
        return out


def _speaker():
    return Speaker(Engine(), Phonemes())


def _join(chunks):
    samples, words, offset = [], [], 0
    for chunk_samples, chunk_words in chunks:
        shift = offset * 1000 / SAMPLE_RATE
        words += [[round(s + shift), round(e + shift), w] for s, e, w in chunk_words]
        samples.append(chunk_samples)
        offset += len(chunk_samples)
    return np.concatenate(samples), words


def _long_text(sentences=40):
    return " ".join(f"Sentence number {i} has quite a few plain words in it, sadly." for i in range(sentences))


def test_speak_chunks_matches_paragraph():
    text = _long_text()
    chunks = list(_speaker().speak_chunks(text, "af_heart"))
    assert len(chunks) > 1
    for _, words in chunks:  # words relative to their own chunk
        assert words[0][0] < 1000
    samples, words = _join(chunks)
    whole_samples, whole_words = _speaker().speak_paragraph(text, "af_heart")
    assert np.array_equal(samples, whole_samples)
    assert words == whole_words
    assert [w[2] for w in words] == [t for t in text.replace(",", "").replace(".", "").split()]


def test_first_limit_cuts_first_sentence():
    speaker = _speaker()
    text = "Short one here. " + _long_text()
    chunks = list(speaker.speak_chunks(text, "af_heart", first_limit=160))
    assert [w[2] for w in chunks[0][1]] == ["Short", "one", "here"]
    assert speaker.engine.calls[0].endswith(".")
    assert all(len(p) <= 510 for p in speaker.engine.calls)
    # The rest is chunked normally: same words, nothing lost.
    rest = [w[2] for _, words in chunks[1:] for w in words]
    assert rest == [w[2] for w in _speaker().speak_paragraph(_long_text(), "af_heart")[1]]


def test_first_limit_falls_back_to_waterfall_when_no_sentence_end_fits():
    speaker = _speaker()
    clause = "and then many more words kept on coming along,"
    text = " ".join([clause] * 8) + " the end. Next sentence."
    list(speaker.speak_chunks(text, "af_heart", first_limit=160))
    first = speaker.engine.calls[0]
    assert len(first) <= 160
    assert first.endswith(",")  # cut at a comma, the best mark that fits
    assert all(mark not in first for mark in WATERFALL[0])


def test_first_limit_none_is_normal_chunking():
    a, b = _speaker(), _speaker()
    list(a.speak_chunks(_long_text(), "af_heart"))
    b.speak_paragraph(_long_text(), "af_heart")
    assert a.engine.calls == b.engine.calls


def test_unit_store_round_trip(tmp_path):
    store = UnitStore(str(tmp_path / "units"))
    samples = np.sin(np.linspace(0, 200, SAMPLE_RATE)).astype(np.float32) * 0.8
    words = [[0, 120, "Hello"], [150, 400, "there"]]
    assert store.get("abc123") is None
    store.put("abc123", samples, words)
    got_samples, got_words = store.get("abc123")
    assert got_samples.dtype == np.float32
    assert len(got_samples) == len(samples)
    assert np.max(np.abs(got_samples - samples)) <= 1 / 32768 + 1e-6
    assert got_words == words
    assert sorted(os.listdir(tmp_path / "units")) == ["abc123.flac", "abc123.words.json"]


def test_unit_store_empty_unit(tmp_path):
    store = UnitStore(str(tmp_path))
    store.put("empty", np.zeros(0, dtype=np.float32), [])
    samples, words = store.get("empty")
    assert len(samples) == 0 and words == []


def test_unit_store_half_written_is_missing(tmp_path):
    store = UnitStore(str(tmp_path))
    with open(tmp_path / "half.words.json", "w", encoding="utf-8") as f:
        json.dump([[0, 10, "x"]], f)
    assert store.get("half") is None


def test_unit_store_refuses_odd_keys(tmp_path):
    store = UnitStore(str(tmp_path))
    for key in ("../x", "a/b", ""):
        try:
            store.put(key, np.zeros(10, dtype=np.float32), [])
        except ValueError:
            continue
        raise AssertionError(key)


def _clicks(blocks, seconds):
    rng = np.random.default_rng(3)
    out, clicks = [], []
    for i in range(blocks):
        b = rng.normal(0, 0.01, SAMPLE_RATE * seconds).astype(np.float32)
        at = SAMPLE_RATE // 2 + i * 37
        b[at], b[at + 1] = 0.9, -0.9
        clicks.append(i * SAMPLE_RATE * seconds + at)
        out.append(b)
    return out, clicks


def test_stream_encoder_bytes_decode():
    blocks, clicks = _clicks(6, 2)
    enc = StreamEncoder()
    pieces = [enc.add(b) for b in blocks]
    assert all(pieces[1:])  # bytes come out while encoding, not only at the end
    pieces.append(enc.finish())
    data = b"".join(pieces)
    assert data[:2] == b"\xff\xf3"
    decoded, rate = sf.read(io.BytesIO(data), dtype="float32")
    assert rate == SAMPLE_RATE
    total = sum(len(b) for b in blocks)
    delay = round(ENCODER_DELAY_MS * SAMPLE_RATE / 1000)
    assert abs(len(decoded) - (total + delay)) <= MP3_FRAME
    for c in clicks:  # every sample lands exactly the encoder delay later: no drift between pieces
        heard_at = c + int(np.argmax(np.abs(decoded[c:c + 2 * delay])))
        assert abs(heard_at - (c + delay)) <= 2


def test_stream_encoder_empty_add_and_finish():
    enc = StreamEncoder()
    assert enc.add(np.zeros(0, dtype=np.float32)) == b""
    assert isinstance(enc.finish(), bytes)


def test_unit_store_has(tmp_path):
    store = UnitStore(str(tmp_path))
    assert not store.has("abc")
    store.put("abc", np.zeros(100, dtype=np.float32), [])
    store.put("empty", np.zeros(0, dtype=np.float32), [])
    assert store.has("abc") and store.has("empty")
    with open(tmp_path / "half.words.json", "w", encoding="utf-8") as f:
        json.dump([], f)
    assert not store.has("half")  # words without the FLAC: not ready
    os.remove(tmp_path / "abc.words.json")
    assert not store.has("abc")  # FLAC without words: not ready
