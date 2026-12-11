"""Echo's voices: Kokoro-82M American voices, spoken on the user's own computer.

Readers choose the narrator only as Female or Male (one clearest voice each, picked by ear on 2026-12-11).
The other ten are character voices for dialogue, best-graded first. Voice ids saved by older Echo versions
(Microsoft Edge voices such as ``en-US-ChristopherNeural``) are mapped by gender instead of being refused.
"""
import re
from typing import Dict, List, Optional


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

ALL_VOICES: List[Dict[str, str]] = NARRATOR_VOICES + FEMALE_CHARACTER_VOICES + MALE_CHARACTER_VOICES
ALL_VOICE_IDS = frozenset(v["id"] for v in ALL_VOICES)
_BY_ID = {v["id"]: v for v in ALL_VOICES}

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
