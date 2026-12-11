"""Kokoro-82M on the user's computer: the ONNX file setup made (audio + one duration per phoneme) through
onnxruntime. Folder layout (``config.KOKORO_DIR``, made by scripts/setup_voices.py):

    kokoro-timings.onnx   config.json (vocab)   voices/<id>.npy   spacy/<en_core_web_sm>/...   VERSION
"""
import os
from pathlib import Path
from typing import Union

from app.services.kokoro.g2p import spacy_model_dir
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
