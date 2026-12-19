"""Echo's voices: Kokoro-82M American voices, spoken on the user's own computer.

Readers choose the narrator only as Female or Male (one clearest voice each, picked by ear on 2026-12-11).
The others are character voices for dialogue: the ten the user described by ear first, then the eight added later. Voice ids saved by older Echo versions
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

# Descriptions from the user, by ear (2026-12-19, ``scripts/make_voice_samples.py``): Claude reads them to choose the
# voice that suits a character. The youngest voices sound about 25-30: boys and young men get those.
FEMALE_CHARACTER_VOICES: List[Dict[str, str]] = [
    _voice(vid, name, "Female", "Character", description)
    for vid, name, description in [
        ("af_bella", "Bella", "young woman, sounds about 25-30"),
        ("af_nicole", "Nicole", "calm older lady, sounds about 50-60"),
        ("af_aoede", "Aoede", "sounds about 25-30"),
        ("af_kore", "Kore", "sounds about 30-40"),
        ("af_sarah", "Sarah", "sounds about 30-40"),
        # Added 2026-12-19 (user: "add all of those voices"): described by Claude from measured pitch, liveliness
        # and brightness, not by ear yet; Kokoro grades them C (Alloy, Nova), C- (Sky), D (River, Jessica).
        ("af_alloy", "Alloy", "low, dark, calm and flat, sounds about 35-50"),
        ("af_nova", "Nova", "low, dark and steady, sounds about 30-45"),
        ("af_sky", "Sky", "low, dark, fairly lively, sounds about 25-40"),
        ("af_river", "River", "steady and neutral, sounds about 25-35"),
        ("af_jessica", "Jessica", "high and lively, young, sounds about 20-30"),
    ]
]
MALE_CHARACTER_VOICES: List[Dict[str, str]] = [
    _voice(vid, name, "Male", "Character", description)
    for vid, name, description in [
        ("am_fenrir", "Fenrir", "young, sounds about 25-30 (for boys and young men)"),
        ("am_puck", "Puck", "sounds about 25-30"),
        ("am_echo", "Echo", "sounds about 30-40"),
        ("am_eric", "Eric", "sounds about 30-40"),
        ("am_onyx", "Onyx", "sounds about 50-60, but not old"),
        # Added 2026-12-19, described by Claude from measurements (see above); Kokoro grades Liam D, Santa D-,
        # Adam F+ (the lowest).
        ("am_santa", "Santa", "high, the liveliest, jolly and theatrical, older-sounding (a Santa Claus voice)"),
        ("am_adam", "Adam", "flat and steady, sounds about 30-45"),
        ("am_liam", "Liam", "lively, sounds about 20-30 (young men)"),
    ]
]


def _blend(a: str, b: str, name: str, gender: str, description: str) -> Dict[str, Any]:
    return {"id": f"blend_{a}_{b}", "name": name, "gender": gender, "mix": {a: 0.5, b: 0.5},
            "description": description}


# Blends: two character voices mixed 50/50 (their style vectors averaged), for more distinct characters. Only the
# blends the user picked by ear (2026-12-19, ``scripts/make_voice_samples.py``), with their descriptions.
BLEND_VOICES: List[Dict[str, Any]] = [
    _blend("af_bella", "af_nicole", "Bella + Nicole", "Female", "sounds about 30-40"),
    _blend("af_bella", "af_kore", "Bella + Kore", "Female", "sounds about 50-55"),
    _blend("af_bella", "af_sarah", "Bella + Sarah", "Female", "sounds about 30-40"),
    _blend("af_nicole", "af_aoede", "Nicole + Aoede", "Female", "sounds about 50-55"),
    _blend("af_nicole", "af_kore", "Nicole + Kore", "Female", "sounds about 50-65"),
    _blend("af_nicole", "af_sarah", "Nicole + Sarah", "Female", "aggressive, sounds about mid 50s"),
    _blend("af_aoede", "af_kore", "Aoede + Kore", "Female", "sounds about 50-55"),
    _blend("af_aoede", "af_sarah", "Aoede + Sarah", "Female", "sounds about 50-55"),
    _blend("af_kore", "af_sarah", "Kore + Sarah", "Female", "sounds about 50-55"),
    _blend("am_fenrir", "am_puck", "Fenrir + Puck", "Male", "young, sounds about 25-30 (for boys and young men)"),
    _blend("am_fenrir", "am_echo", "Fenrir + Echo", "Male",
           "calm, young, sounds about 25-30 (for boys and young men)"),
    _blend("am_fenrir", "am_onyx", "Fenrir + Onyx", "Male", "sounds about 30-40"),
    _blend("am_puck", "am_echo", "Puck + Echo", "Male", "a nice guy, sounds about 30-40"),
    _blend("am_puck", "am_eric", "Puck + Eric", "Male", "calm, sounds about 30-40"),
    _blend("am_puck", "am_onyx", "Puck + Onyx", "Male", "aggressive, sounds about 30-40"),
    _blend("am_echo", "am_eric", "Echo + Eric", "Male", "calm, young, sounds about 25-30 (for boys and young men)"),
    _blend("am_echo", "am_onyx", "Echo + Onyx", "Male", "calm, a bit royal, sounds about 30-40"),
    _blend("am_eric", "am_onyx", "Eric + Onyx", "Male", "calm, a bit royal, sounds about 30-40"),
]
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


def voice_descriptions() -> Dict[str, str]:
    """``{voice id: how it sounds}`` for every character voice and blend (never the narrator's): Claude chooses
    from these."""
    return {vid: _BY_ID[vid]["description"] for g in ("Female", "Male") for vid in character_pool(g)}


def voice_name(voice_id: str) -> str:
    """The display name of a voice, or the id itself when unknown."""
    v = _BY_ID.get(voice_id)
    return v["name"] if v else voice_id
