"""Voice blends: a mix of two Kokoro voices (style vectors averaged), picked by ear (2026-12-17)."""
import numpy as np

from app.services import voices
from app.services.kokoro.engine import KokoroEngine

BLEND = {"id": "blend_af_bella_af_sarah", "name": "Bella-Sarah", "gender": "Female",
         "mix": {"af_bella": 0.5, "af_sarah": 0.5}}


def _engine(tmp_path):
    folder = tmp_path / "kokoro"
    (folder / "voices").mkdir(parents=True)
    np.save(folder / "voices" / "af_bella.npy", np.full((510, 1, 256), 1.0, dtype=np.float32))
    np.save(folder / "voices" / "af_sarah.npy", np.full((510, 1, 256), 3.0, dtype=np.float32))
    engine = KokoroEngine.__new__(KokoroEngine)
    engine.folder, engine._voices = folder, {}
    return engine


def test_blend_style_is_average(tmp_path, monkeypatch):
    monkeypatch.setattr(voices, "BLEND_MIX", {BLEND["id"]: BLEND["mix"]})
    style = _engine(tmp_path)._style(BLEND["id"])
    assert style.shape == (510, 1, 256) and np.allclose(style, 2.0)


def test_blend_ids_resolve(monkeypatch):
    monkeypatch.setattr(voices, "ALL_VOICE_IDS", voices.ALL_VOICE_IDS | {BLEND["id"]})
    assert voices.resolve_voice(BLEND["id"]) == BLEND["id"]


def test_blends_need_no_voice_file_and_join_the_character_pools_last():
    assert voices.FILE_VOICE_IDS <= voices.ALL_VOICE_IDS
    assert not any(v.startswith("blend_") for v in voices.FILE_VOICE_IDS)
    pool = voices.character_pool("Female")
    assert pool[: len(voices.FEMALE_CHARACTER_VOICES)] == [v["id"] for v in voices.FEMALE_CHARACTER_VOICES]
    assert all(b["id"] in pool for b in voices.BLEND_VOICES if b["gender"] == "Female")
