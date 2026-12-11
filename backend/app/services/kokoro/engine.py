"""Kokoro-82M on the user's computer: the ONNX file setup made (audio + one duration per phoneme) through
onnxruntime. Folder layout (``config.KOKORO_DIR``, made by scripts/setup_voices.py):

    kokoro-timings.onnx   config.json (vocab)   voices/<id>.npy   spacy/<en_core_web_sm>/...   VERSION
"""
import json
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import numpy as np

from app.services.kokoro.full_speed import ask_for_full_speed
from app.services.kokoro.g2p import Phonemizer, spacy_model_dir
from app.services.kokoro.timing import Token, chunk_tokens, phonemes_of, word_times
from app.services.voices import ALL_VOICE_IDS

FOLDER_VERSION = "1"
ONNX_NAME = "kokoro-timings.onnx"
VOICE_IDS = sorted(ALL_VOICE_IDS)
SAMPLE_RATE = 24000


def _filled(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def voices_complete(folder: Union[str, Path]) -> bool:
    """True when the folder holds everything Echo needs to speak without the internet."""
    root = Path(folder)
    return (
        _filled(root / ONNX_NAME)
        and _filled(root / "config.json")
        and (root / "VERSION").is_file()
        and (root / "VERSION").read_text().strip() == FOLDER_VERSION
        and all(_filled(root / "voices" / f"{vid}.npy") for vid in VOICE_IDS)
        and spacy_model_dir(os.fspath(root)) is not None
    )


SETUP_MESSAGE = "Voices are not set up: run scripts/download_models.py"


class VoicesNotReady(RuntimeError):
    """The Kokoro voice folder is missing or incomplete."""

    def __init__(self, message: str = SETUP_MESSAGE):
        super().__init__(message)


class KokoroEngine:
    """The ONNX model: phonemes + voice -> sound (24 kHz float32) and one duration (frames) per phoneme id."""

    def __init__(self, folder: Union[str, Path]):
        if not voices_complete(folder):
            raise VoicesNotReady()
        self.folder = Path(folder)
        self.vocab: Dict[str, int] = json.loads((self.folder / "config.json").read_text(encoding="utf-8"))["vocab"]
        self._voices: Dict[str, np.ndarray] = {}
        self._session = None
        self._lock = threading.Lock()

    def _load(self):
        if self._session is None:
            import onnxruntime as ort

            ask_for_full_speed()
            self._session = ort.InferenceSession(str(self.folder / ONNX_NAME), providers=["CPUExecutionProvider"])
        return self._session

    def _style(self, voice: str) -> np.ndarray:
        if voice not in self._voices:
            self._voices[voice] = np.load(self.folder / "voices" / f"{voice}.npy").astype(np.float32)
        return self._voices[voice]

    def speak(self, phonemes: str, voice: str) -> Tuple[np.ndarray, np.ndarray]:
        ids = [0, *[self.vocab[p] for p in phonemes if p in self.vocab], 0]
        if len(ids) <= 2:
            return np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.int64)
        with self._lock:
            pack = self._style(voice)
            style = pack[min(len(phonemes), len(pack)) - 1]
            audio, dur = self._load().run(None, {
                "input_ids": np.array([ids], dtype=np.int64), "style": style,
                "speed": np.array([1.0], dtype=np.float32),
            })
        return np.asarray(audio, dtype=np.float32).reshape(-1), np.asarray(dur).reshape(-1)


class Speaker:
    """Text of one paragraph -> sound and when each written word is spoken (ms)."""

    def __init__(self, engine: KokoroEngine, phonemizer: Phonemizer):
        self.engine, self.phonemizer = engine, phonemizer
        self._lock = threading.Lock()  # spaCy, misaki and the espeak cache are not thread-safe

    @staticmethod
    def _audible(tokens: List[Token]) -> List[Token]:
        """Only tokens with a sound: a silent symbol (a bullet, §) would put every later word's time off."""
        out: List[Token] = []
        for t in tokens:
            if t.phonemes:
                out.append(t)
            elif out and t.whitespace:
                out[-1].whitespace = True
        return out

    def speak_paragraph(self, text: str, voice: str) -> Tuple[np.ndarray, List[list]]:
        with self._lock:
            return self._speak_paragraph(text, voice)

    def _speak_paragraph(self, text: str, voice: str) -> Tuple[np.ndarray, List[list]]:
        parts: List[np.ndarray] = []
        words: List[list] = []
        offset = 0
        tokens = self.phonemizer.tokens(" ".join(text.split()))
        vocab = getattr(self.engine, "vocab", None)
        if vocab:  # one duration per known phoneme: unknown ones would shift every later word
            for t in tokens:
                t.phonemes = "".join(p for p in t.phonemes if p in vocab)
        for chunk in chunk_tokens(self._audible(tokens)):
            samples, durations = self.engine.speak(phonemes_of(chunk), voice)
            shift = offset / SAMPLE_RATE
            words += [[round((s + shift) * 1000), round((e + shift) * 1000), w]
                      for w, s, e in word_times(chunk, durations)]
            parts.append(samples)
            offset += len(samples)
        return (np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)), words


def load_speaker(folder: Union[str, Path], espeak: Optional[str]) -> Speaker:
    """Everything needed to speak; raises VoicesNotReady when setup has not been run."""
    from app.services.kokoro.espeak import EspeakProgram

    engine = KokoroEngine(folder)
    return Speaker(engine, Phonemizer(spacy_model_dir(os.fspath(folder)), EspeakProgram(espeak)))
