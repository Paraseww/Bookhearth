"""Setup makes Echo's Kokoro voice folder once; the app can tell when it is complete."""
import os
import re
import sys

import numpy as np

from app.services.kokoro.engine import VOICE_IDS, voices_complete

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts")


def _complete_folder(root):
    (root / "voices").mkdir(parents=True)
    (root / "kokoro-timings.onnx").write_bytes(b"onnx")
    (root / "config.json").write_text('{"vocab": {}}')
    (root / "VERSION").write_text("1")
    for vid in VOICE_IDS:
        np.save(root / "voices" / f"{vid}.npy", np.zeros((510, 1, 256), dtype=np.float32))
    model = root / "spacy" / "en_core_web_sm" / "en_core_web_sm-3.8.0"
    model.mkdir(parents=True)
    (model / "config.cfg").write_text("[nlp]")
    return root


def test_voices_complete_needs_every_file(tmp_path):
    root = _complete_folder(tmp_path / "kokoro")
    assert voices_complete(root)
    (root / "voices" / "am_onyx.npy").unlink()
    assert not voices_complete(root)


def test_voices_complete_needs_spacy_model(tmp_path):
    root = _complete_folder(tmp_path / "kokoro")
    os.remove(root / "spacy" / "en_core_web_sm" / "en_core_web_sm-3.8.0" / "config.cfg")
    assert not voices_complete(root)


def test_empty_onnx_is_not_complete(tmp_path):
    root = _complete_folder(tmp_path / "kokoro")
    (root / "kokoro-timings.onnx").write_bytes(b"")
    assert not voices_complete(root)


def test_vendored_model_has_no_gpl_imports():
    folder = os.path.join(SCRIPTS, "kokoro_model")
    for name in os.listdir(folder):
        if name.endswith(".py"):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                code = f.read()
            assert not re.search(r"^\s*(from|import)\s+(phonemizer|espeak|espeakng_loader|misaki|kokoro)\b",
                                 code, re.M), name


def test_setup_skips_when_complete(tmp_path, monkeypatch, capsys):
    sys.path.insert(0, SCRIPTS)
    try:
        import setup_voices
    finally:
        sys.path.remove(SCRIPTS)
    root = _complete_folder(tmp_path / "kokoro")

    def boom(*a, **k):
        raise AssertionError("must not download when the folder is complete")

    monkeypatch.setattr(setup_voices, "build", boom)
    setup_voices.main(str(root))
    assert "already" in capsys.readouterr().out.lower()
