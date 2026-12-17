"""Echo's voices: Kokoro-82M American voices, spoken on the user's own computer.

Readers choose the narrator only as Female or Male (one clearest voice each, picked by ear on 2026-12-11).
The other ten are character voices for dialogue, best-graded first. Voice ids saved by older Echo versions
(Microsoft Edge voices such as ``en-US-ChristopherNeural``) are mapped by gender instead of being refused.
"""
import re
from typing import Any, Dict, List, Optional


def _voice(vid: str, name: str, gender: str, style: str, description: str) -> Dict[str, str]:
    return {"id": vid, "name": name, "gender": gender, "locale": "en-US", "style": style, "description": description}


NARRATOR_VOICES: List[Dict[str, str]] = [
    _voice("af_heart", "Female", "Female", "Warm & clear", "A warm, clear woman's voice for the whole book."),
    _voice("am_michael", "Male", "Male", "Calm & clear", "A calm, clear man's voice for the whole book."),
]
DEFAULT_VOICE = "af_heart"
MALE_NARRATOR = "am_michael"

FEMALE_CHARACTER_VOICES: List[Dict[str, str]] = [
    _voice(vid, name, "Female", "Character", f"{name}, a character voice.")
    for vid, name in [("af_bella", "Bella"), ("af_nicole", "Nicole"), ("af_aoede", "Aoede"),
                      ("af_kore", "Kore"), ("af_sarah", "Sarah")]
]
MALE_CHARACTER_VOICES: List[Dict[str, str]] = [
    _voice(vid, name, "Male", "Character", f"{name}, a character voice.")
    for vid, name in [("am_fenrir", "Fenrir"), ("am_puck", "Puck"), ("am_echo", "Echo"),
                      ("am_eric", "Eric"), ("am_onyx", "Onyx")]
]

# Blends: two character voices mixed (their style vectors averaged), for more distinct characters. Only blends the
# user picked by ear join (backend/scripts/make_blend_samples.py makes the samples page); none picked yet.
BLEND_VOICES: List[Dict[str, Any]] = []
BLEND_MIX: Dict[str, Dict[str, float]] = {b["id"]: b["mix"] for b in BLEND_VOICES}

ALL_VOICES: List[Dict[str, str]] = NARRATOR_VOICES + FEMALE_CHARACTER_VOICES + MALE_CHARACTER_VOICES
FILE_VOICE_IDS = frozenset(v["id"] for v in ALL_VOICES)  # each has its own file in the voice folder
ALL_VOICE_IDS = FILE_VOICE_IDS | frozenset(BLEND_MIX)
_BY_ID = {**{v["id"]: v for v in ALL_VOICES}, **{b["id"]: b for b in BLEND_VOICES}}


def character_pool(gender: str) -> List[str]:
    """Character voices of one gender ("Female"/"Male"): the real voices first, then the picked blends."""
    real = FEMALE_CHARACTER_VOICES if gender == "Female" else MALE_CHARACTER_VOICES
    return [v["id"] for v in real] + [b["id"] for b in BLEND_VOICES if b["gender"] == gender]

# Microsoft Edge voice names Echo offered before Kokoro (and other common male Edge names).
_EDGE_MALE = {"christopher", "guy", "ryan", "eric", "davis", "tony", "jason", "andrew", "brian", "roger",
              "steffan", "thomas", "william", "liam", "connor", "mitchell", "prabhat"}
_EDGE_ID = re.compile(r"^[a-z]{2}-[A-Z]{2}-([A-Za-z]+?)(?:Multilingual)?Neural$")


def resolve_voice(voice_id: Optional[str]) -> str:
    """A Kokoro voice id for any saved or requested id: known ids stay, old Edge ids map by gender,
    anything else is the default (Female) narrator."""
    if voice_id and voice_id in ALL_VOICE_IDS:
        return voice_id
    m = _EDGE_ID.match(voice_id or "")
    if m and m.group(1).lower() in _EDGE_MALE:
        return MALE_NARRATOR
    return DEFAULT_VOICE


def voice_name(voice_id: str) -> str:
    """The display name of a voice, or the id itself when unknown."""
    v = _BY_ID.get(voice_id)
    return v["name"] if v else voice_id
