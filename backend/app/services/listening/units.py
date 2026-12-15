"""Spoken units kept on disk: ``<key>.flac`` (lossless 16-bit, so joining units is sample-exact) and
``<key>.words.json``. The words file is written first; the FLAC appearing marks the unit as ready."""
import json
import os
import re
import uuid
from typing import List, Optional

import numpy as np
import soundfile as sf

from app.services.kokoro.engine import SAMPLE_RATE
from app.services.tts_service import SpokenChunk, Word

_KEY_RE = re.compile(r"[A-Za-z0-9_-]+")


class UnitStore:
    def __init__(self, folder: str):
        self.folder = folder

    def _path(self, key: str, suffix: str) -> str:
        if not _KEY_RE.fullmatch(key or ""):
            raise ValueError(f"bad unit key: {key!r}")
        return os.path.join(self.folder, key + suffix)

    def get(self, key: str) -> Optional[SpokenChunk]:
        flac, words_file = self._path(key, ".flac"), self._path(key, ".words.json")
        try:
            with open(words_file, encoding="utf-8") as f:
                words = json.load(f)
            if os.path.getsize(flac) == 0:  # a unit with no sound (FLAC cannot hold zero samples)
                return np.zeros(0, dtype=np.float32), words
            samples, _ = sf.read(flac, dtype="float32")
        except (OSError, ValueError, RuntimeError):  # missing, half written or damaged: make it again
            return None
        return samples.reshape(-1), words

    def has(self, key: str) -> bool:
        """Whether the unit is ready (words file and FLAC both there), without reading its sound."""
        return os.path.isfile(self._path(key, ".words.json")) and os.path.isfile(self._path(key, ".flac"))

    def put(self, key: str, samples: np.ndarray, words: List[Word]) -> None:
        flac, words_file = self._path(key, ".flac"), self._path(key, ".words.json")
        os.makedirs(self.folder, exist_ok=True)
        tmp = os.path.join(self.folder, f".{key}.{uuid.uuid4().hex}.tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(words, f)
            os.replace(tmp, words_file)
            if len(samples):
                sf.write(tmp, np.clip(samples, -1.0, 1.0), SAMPLE_RATE, format="FLAC", subtype="PCM_16")
            else:
                open(tmp, "wb").close()
            os.replace(tmp, flac)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
