"""One MP3 encoder per listening session: the parts it hands out, joined, are one valid MP3.

libsndfile writes MP3 frames while it encodes, and at close it goes back to the start to fill in the first
frame (a LAME "Info" header). That frame was already sent as a silent frame, so the rewrite is dropped.

ENCODER_DELAY_MS (measured 2026-12-12, Chromium MediaSource and decodeAudioData, and libsndfile): the sound
of input sample N plays at (N + 1681) / 24000 s on the joined stream (one silent 576-sample header frame +
LAME's 1105-sample delay), the same for every part, no drift over 90 s.
"""
import numpy as np
import soundfile as sf

from app.services.kokoro.engine import SAMPLE_RATE
from app.services.tts_service import MP3_RATE

ENCODER_DELAY_SAMPLES = 1681
ENCODER_DELAY_MS = 70  # 1681 samples at 24 kHz = 70.04 ms


class _Tail:
    """A write-only file for libsndfile that keeps only bytes not yet handed out."""

    def __init__(self):
        self._pending = bytearray()
        self._sent = 0  # bytes already handed out
        self._pos = 0
        self._size = 0

    def write(self, data) -> int:
        data = bytes(data)
        start, end = self._pos, self._pos + len(data)
        if end > self._sent:  # bytes before ``sent`` are gone (the header rewrite at close)
            skip = max(0, self._sent - start)
            at = start + skip - self._sent
            if at > len(self._pending):
                self._pending.extend(b"\0" * (at - len(self._pending)))
            self._pending[at:at + len(data) - skip] = data[skip:]
        self._pos = end
        self._size = max(self._size, end)
        return len(data)

    def seek(self, offset: int, whence: int = 0) -> int:
        self._pos = {0: offset, 1: self._pos + offset, 2: self._size + offset}[whence]
        return self._pos

    def tell(self) -> int:
        return self._pos

    def read(self, n: int = -1) -> bytes:
        return b""

    def take(self) -> bytes:
        out = bytes(self._pending)
        self._sent += len(out)
        self._pending.clear()
        return out


class StreamEncoder:
    """``add`` returns the MP3 bytes made since the last call; ``finish`` the rest."""

    def __init__(self):
        self._out = _Tail()
        self._file = sf.SoundFile(self._out, "w", SAMPLE_RATE, 1, format="MP3", subtype="MPEG_LAYER_III",
                                  compression_level=MP3_RATE, bitrate_mode="CONSTANT")

    def add(self, samples: np.ndarray) -> bytes:
        if len(samples):
            self._file.write(np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0))
        return self._out.take()

    def finish(self) -> bytes:
        if not self._file.closed:
            self._file.close()
        return self._out.take()
