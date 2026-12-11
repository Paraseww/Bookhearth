"""Speaker: symbols with no sound never disturb word times, one paragraph at a time, nothing to say is a 400."""
import asyncio
import os
import sys
import threading
import time

import numpy as np
import pytest

from app import config
from app.services.kokoro.engine import Speaker
from app.services.kokoro.timing import Token
from app.services.tts_service import TTSService

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts"))


class Engine:
    """One sound frame count (4) per phoneme id, like the real model's durations."""

    def speak(self, phonemes, voice):
        dur = np.full(len(phonemes) + 2, 4)
        return np.full(int(dur.sum()) * 600, 0.1, dtype=np.float32), dur


class Phonemes:
    """Words sound like themselves; symbols have no sound (as misaki gives them)."""

    def tokens(self, text):
        return [Token(w, w if w.isalnum() and w.isascii() else "", True) for w in text.split()]


def _speak(text):
    return Speaker(Engine(), Phonemes()).speak_paragraph(text, "af_heart")


@pytest.mark.parametrize("text, plain", [
    ("- item one", "item one"),
    ("one § two three", "one two three"),
    ("• § one two", "one two"),
    ("one two ©", "one two"),
    ("hello 日本語 there", "hello there"),
])
def test_symbols_never_disturb_word_times(text, plain):
    assert _speak(text)[1] == _speak(plain)[1]


def test_symbols_alone_make_no_sound():
    samples, words = _speak("* § *")
    assert len(samples) == 0 and words == []


def test_one_paragraph_at_a_time():
    now, most = [0], [0]

    class Slow(Phonemes):
        def tokens(self, text):
            now[0] += 1
            most[0] = max(most[0], now[0])
            time.sleep(0.02)
            now[0] -= 1
            return super().tokens(text)

    speaker = Speaker(Engine(), Slow())
    threads = [threading.Thread(target=speaker.speak_paragraph, args=("one", "v")) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most[0] == 1


def test_voices_load_once(tmp_path, monkeypatch):
    tts, loads = TTSService(audio_dir=str(tmp_path)), []

    def load():
        loads.append(1)
        time.sleep(0.02)
        return object()

    monkeypatch.setattr(tts, "_load_speaker", load)
    threads = [threading.Thread(target=lambda: tts.speaker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(loads) == 1


@pytest.mark.parametrize("text", ["* * *", "§\n\n©"])
def test_nothing_to_say_is_a_plain_error(tmp_path, text):
    tts = TTSService(audio_dir=str(tmp_path))
    tts._speaker = Speaker(Engine(), Phonemes())
    with pytest.raises(ValueError, match="no words to read aloud"):
        asyncio.run(tts.synthesize_and_store(str(tmp_path / "a.mp3"), [(text, "af_heart")]))
    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize("complete", [True, False])
def test_setup_says_when_espeak_is_missing(tmp_path, monkeypatch, capsys, complete):
    import setup_voices

    monkeypatch.setattr(setup_voices, "voices_complete", lambda root: complete)
    monkeypatch.setattr(setup_voices, "build", lambda root: None)
    monkeypatch.setattr(config, "espeak_path", lambda *a: None)
    setup_voices.main(str(tmp_path))
    assert "apt install espeak-ng" in capsys.readouterr().out


@pytest.mark.kokoro
def test_symbols_with_real_voice(tmp_path):
    from app.services.kokoro.engine import voices_complete

    if not voices_complete(config.KOKORO_DIR):
        pytest.skip("voices not set up (run scripts/download_models.py)")
    speaker = TTSService(audio_dir=str(tmp_path)).speaker
    _, words = speaker.speak_paragraph("- one two § three four © five", "af_heart")
    assert [w[2] for w in words] == ["one", "two", "three", "four", "five"]
