"""Word timings for read-along: saved next to each audio file, shifted per chunk."""
import asyncio
import json
import os

from app.services.tts_service import TTSService, words_path


def _engine(calls):
    """Stands in for edge-tts: 600 bytes of audio (100 ms at 48 kbps) per word, one timing per word."""
    async def _fake(text, voice, rate):
        calls.append(text)
        words = text.split()
        return b"x" * (600 * len(words)), [[i * 100, i * 100 + 80, w] for i, w in enumerate(words)]
    return _fake


def test_timings_saved_and_shifted_per_chunk(tmp_path, monkeypatch):
    tts = TTSService(audio_dir=str(tmp_path))
    calls = []
    monkeypatch.setattr(tts, "synthesize_chunk", _engine(calls))
    monkeypatch.setattr(tts, "split_text_into_chunks", lambda text, **kw: ["one two", "three"])
    result = asyncio.run(tts.synthesize_chapter("b1", "c1", "one two three"))
    path = os.path.join(tmp_path, result["filename"])
    with open(words_path(path)) as f:
        data = json.load(f)
    assert data["v"] == 1
    # The second chunk starts after the first chunk's 1200 bytes = 200 ms.
    assert data["words"] == [[0, 80, "one"], [100, 180, "two"], [200, 280, "three"]]
    assert result["words_url"] == f"/api/audio/{result['filename']}/words"


def test_old_audio_without_timings_is_made_again(tmp_path, monkeypatch):
    tts = TTSService(audio_dir=str(tmp_path))
    calls = []
    monkeypatch.setattr(tts, "synthesize_chunk", _engine(calls))
    first = asyncio.run(tts.synthesize_chapter("b1", "c1", "hello there"))
    os.remove(words_path(os.path.join(tmp_path, first["filename"])))
    again = asyncio.run(tts.synthesize_chapter("b1", "c1", "hello there"))
    assert again["cached"] is False
    assert len(calls) == 2
    third = asyncio.run(tts.synthesize_chapter("b1", "c1", "hello there"))
    assert third["cached"] is True and len(calls) == 2
