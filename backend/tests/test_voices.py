"""Echo's Kokoro voices: Female/Male narrators, character pools, and old Edge voice ids mapped instead of refused."""
import pytest

from app.services.voices import (
    ALL_VOICE_IDS,
    DEFAULT_VOICE,
    FEMALE_CHARACTER_VOICES,
    MALE_CHARACTER_VOICES,
    NARRATOR_VOICES,
    resolve_voice,
)


def test_narrators_are_female_and_male():
    assert [(v["id"], v["name"]) for v in NARRATOR_VOICES] == [("af_heart", "Female"), ("am_michael", "Male")]
    assert DEFAULT_VOICE == "af_heart"


def test_character_pools_best_first():
    assert [v["id"] for v in FEMALE_CHARACTER_VOICES] == ["af_bella", "af_nicole", "af_aoede", "af_kore", "af_sarah"]
    assert [v["id"] for v in MALE_CHARACTER_VOICES] == ["am_fenrir", "am_puck", "am_echo", "am_eric", "am_onyx"]
    assert len(ALL_VOICE_IDS) == 12


@pytest.mark.parametrize("old, new", [
    ("en-US-ChristopherNeural", "am_michael"),
    ("en-US-GuyNeural", "am_michael"),
    ("en-GB-RyanNeural", "am_michael"),
    ("en-US-JennyNeural", "af_heart"),
    ("en-GB-SoniaNeural", "af_heart"),
    ("nonsense", "af_heart"),
    (None, "af_heart"),
    ("", "af_heart"),
    ("am_puck", "am_puck"),
])
def test_old_edge_ids_map_by_gender(old, new):
    assert resolve_voice(old) == new


def test_character_pools_skip_narrator():
    from app.deps import cinematic_service

    chars = [{"name": "Polynesia", "gender": "female"}, {"name": "Dab-Dab", "gender": "female"},
             {"name": "Doctor", "gender": "male"}, {"name": "Matthew", "gender": "male"},
             {"name": "Narrator", "gender": "neutral"}]
    got = cinematic_service.assign_character_voices(chars, narrator_voice="af_heart")
    assert {k: v["voice_id"] for k, v in got.items()} == {
        "Polynesia": "af_bella", "Dab-Dab": "af_nicole", "Doctor": "am_fenrir", "Matthew": "am_puck",
        "Narrator": "af_heart",
    }
    assert got["Polynesia"]["voice_name"] == "Bella"


def test_voices_api_offers_female_and_male(client):
    res = client.get("/api/voices")
    assert res.status_code == 200
    data = res.json()
    assert [v["id"] for v in data["voices"]] == ["af_heart", "am_michael"]
    assert data["default_voice"] == "af_heart"
