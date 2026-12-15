"""Echo speaks with Kokoro: word times on one timeline, natural pauses, one MP3, clear 503 when not set up."""
import asyncio
import io
import json
import os
import sys

import numpy as np
import pytest
import soundfile as sf

from app import config
from app.services.kokoro.engine import SAMPLE_RATE, VoicesNotReady, voices_complete
from app.services.tts_service import HEADING_GAP_S, PARAGRAPH_GAP_S, TTSService, encode_mp3, words_path


class FakeSpeaker:
    """0.1 s of sound per word, each word timed 0-80 ms into its own 100 ms."""

    def __init__(self):
        self.calls = []

    def speak_paragraph(self, text, voice):
        self.calls.append((text, voice))
        words = text.split()
        samples = np.full(int(SAMPLE_RATE * 0.1) * len(words), 0.1, dtype=np.float32)
        return samples, [[i * 100, i * 100 + 80, w] for i, w in enumerate(words)]


def _tts(tmp_path, speaker=None):
    tts = TTSService(audio_dir=str(tmp_path))
    tts._speaker = speaker or FakeSpeaker()
    return tts


def test_words_shift_by_real_samples(tmp_path):
    tts = _tts(tmp_path)
    samples, words = asyncio.run(tts.synthesize_chunk("one two\n\nthree", "af_heart"))
    # paragraph 1 = 0.2 s, then a 0.35 s pause: "three" starts at 550 ms.
    assert words == [[0, 80, "one"], [100, 180, "two"], [550, 630, "three"]]
    assert len(samples) == round(SAMPLE_RATE * (0.2 + PARAGRAPH_GAP_S + 0.1))


def test_paragraph_and_heading_pauses(tmp_path):
    tts = _tts(tmp_path)
    samples, words = asyncio.run(tts.synthesize_chunk("Chapter Two\n\nIt rained.", "af_heart"))
    # "Chapter Two" is a heading line: 0.6 s after it.
    assert words[2][0] == round(1000 * (0.2 + HEADING_GAP_S))
    silence = samples[int(SAMPLE_RATE * 0.2):int(SAMPLE_RATE * (0.2 + HEADING_GAP_S))]
    assert silence.size and not silence.any()


def test_chunks_joined_with_gap(tmp_path):
    joined, words = TTSService.join_parts(
        [(np.ones(2400, dtype=np.float32), [[0, 50, "a"]]), (np.ones(2400, dtype=np.float32), [[0, 50, "b"]])],
        gap_s=0.25)
    assert words == [[0, 50, "a"], [350, 400, "b"]]
    assert len(joined) == 2400 * 2 + int(SAMPLE_RATE * 0.25)


def test_mp3_written_and_readable(tmp_path):
    tts = _tts(tmp_path)
    result = asyncio.run(tts.synthesize_chapter("b1", "c1", "one two three four five"))
    path = os.path.join(tmp_path, result["filename"])
    audio, rate = sf.read(path)
    assert rate == SAMPLE_RATE
    assert abs(len(audio) / rate - 0.5) < 0.1
    with open(words_path(path)) as f:
        data = json.load(f)
    assert data["v"] == 2 and [w[2] for w in data["words"]] == ["one", "two", "three", "four", "five"]


def test_encode_mp3_is_mp3():
    data = encode_mp3(np.zeros(SAMPLE_RATE, dtype=np.float32))
    assert data[:3] == b"ID3" or data[0] == 0xFF
    assert len(sf.read(io.BytesIO(data))[0]) > 0


def test_voice_not_set_up_is_503(client, monkeypatch):
    from app.deps import store, tts_service
    from app.models import BookMetadata, Chapter

    def not_ready():
        raise VoicesNotReady()

    monkeypatch.setattr(tts_service, "_load_speaker", not_ready)
    monkeypatch.setattr(tts_service, "_speaker", None)
    book = "voices_503_book"
    store.books[book] = {
        "metadata": BookMetadata(book_id=book, filename="x.pdf", title="X", author="Y", total_pages=1,
                                 total_chapters=1),
        "chapters": {"ch_1": Chapter(id="ch_1", index=1, title="One", start_page=1, end_page=1, word_count=2,
                                     estimated_listening_minutes=0.1, preview_text="Hi there.", text="Hi there.")},
        "file_path": None,
    }
    try:
        res = client.post(f"/api/books/{book}/chapters/ch_1/synthesize", json={})
        assert res.status_code == 503
        assert res.json()["detail"] == "Voices are not set up: run scripts/download_models.py"
    finally:
        store.books.pop(book, None)


def test_no_gpl_modules_after_synthesis(tmp_path):
    asyncio.run(_tts(tmp_path).synthesize_chapter("b1", "c1", "Hello there."))
    for name in ("phonemizer", "espeakng_loader", "misaki.espeak", "kokoro", "edge_tts"):
        assert name not in sys.modules


def test_edge_tts_gone():
    app_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app")
    for root, _, files in os.walk(app_dir):
        for name in files:
            if name.endswith(".py"):
                with open(os.path.join(root, name), encoding="utf-8") as f:
                    assert "edge_tts" not in f.read(), name


@pytest.mark.kokoro
def test_real_sentence(tmp_path):
    if not voices_complete(config.KOKORO_DIR):
        pytest.skip("voices not set up (run scripts/download_models.py)")
    tts = TTSService(audio_dir=str(tmp_path))
    tts._speaker = tts._load_speaker()
    result = asyncio.run(tts.synthesize_chapter("b1", "c1", "The parrot, Polynesia, stopped singing."))
    path = os.path.join(tmp_path, result["filename"])
    assert os.path.getsize(path) > 0
    with open(words_path(path)) as f:
        words = [w[2] for w in json.load(f)["words"]]
    assert words == ["The", "parrot", "Polynesia", "stopped", "singing"]


@pytest.mark.kokoro
def test_long_dash_is_never_glued_into_a_word(tmp_path):
    from app.services.kokoro.g2p import Phonemizer, spacy_model_dir

    model = spacy_model_dir(config.KOKORO_DIR)
    if model is None:
        pytest.skip("voices not set up (run scripts/download_models.py)")
    asked = []

    def fallback(token):
        asked.append(token.text)
        return "a", 2

    text = TTSService(audio_dir=str(tmp_path)).prepare_text_for_speech(
        "“Is it hot yet?’—in bird-language. How dumb!—Huh, glad!—It’s a horse—“only” you.")
    Phonemizer(model, fallback).tokens(text)
    assert asked == []


def test_mp3_keeps_one_data_rate_so_jumping_lands_where_the_words_are():
    """Players jump by a straight line from time to bytes: with a varying rate they landed up to 5 s off the words."""
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 0.1, SAMPLE_RATE * 3).astype(np.float32)
    data = encode_mp3(np.concatenate([noise, np.zeros(SAMPLE_RATE * 4, dtype=np.float32), noise]))
    rates = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
    pos, seen = data.index(b"\xff\xf3"), set()
    while pos + 4 <= len(data) and data[pos] == 0xFF:
        rate = rates[data[pos + 2] >> 4]
        seen.add(rate)
        pos += 72 * rate * 1000 // SAMPLE_RATE + ((data[pos + 2] >> 1) & 1)
    assert seen == {64}
