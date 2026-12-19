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


PICKED = {  # by ear, 2026-12-19
    "Female": {("af_bella", "af_nicole"), ("af_bella", "af_kore"), ("af_bella", "af_sarah"), ("af_nicole", "af_aoede"),
               ("af_nicole", "af_kore"), ("af_nicole", "af_sarah"), ("af_aoede", "af_kore"), ("af_aoede", "af_sarah"),
               ("af_kore", "af_sarah")},
    "Male": {("am_fenrir", "am_puck"), ("am_fenrir", "am_echo"), ("am_fenrir", "am_onyx"), ("am_puck", "am_echo"),
             ("am_puck", "am_eric"), ("am_puck", "am_onyx"), ("am_echo", "am_eric"), ("am_echo", "am_onyx"),
             ("am_eric", "am_onyx")},
}


def test_the_blends_picked_by_ear_are_on_as_even_mixes_of_their_gender():
    for gender, pairs in PICKED.items():
        mine = [b for b in voices.BLEND_VOICES if b["gender"] == gender]
        assert {tuple(b["mix"]) for b in mine} == pairs
        real = {v["id"] for v in (voices.FEMALE_CHARACTER_VOICES if gender == "Female" else voices.MALE_CHARACTER_VOICES)}
        for b in mine:
            assert b["id"] == "blend_" + "_".join(b["mix"]) and set(b["mix"]) <= real
            assert list(b["mix"].values()) == [0.5, 0.5]
            assert voices.resolve_voice(b["id"]) == b["id"]
        assert len(voices.character_pool(gender)) == {"Female": 10 + 9, "Male": 8 + 9}[gender]  # voices + blends


def test_every_character_voice_has_its_description_and_narrators_are_not_offered():
    notes = voices.voice_descriptions()
    assert set(notes) == set(voices.character_pool("Female")) | set(voices.character_pool("Male"))
    assert all(n and "a character voice" not in n for n in notes.values())
    assert "50-60" in notes["af_nicole"] and "25-30" in notes["am_fenrir"]
    assert "royal" in notes["blend_am_echo_am_onyx"]
    assert not {"af_heart", "am_michael"} & set(notes)
