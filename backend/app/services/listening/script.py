"""A chapter as a script of units: one narrator paragraph, or one paragraph of a character-voice turn.

Each unit is spoken (and cached) on its own; the pauses between units come from the script.
"""
import hashlib
import re
from dataclasses import dataclass
from typing import Callable, Dict, List

from app.services.tts_service import HEADING_GAP_S, PARAGRAPH_GAP_S, TURN_GAP_S, TTSService

ENGINE = "kokoro-2"  # 2: Roman numerals and glued footnote numbers said right (kokoro/spoken.py)


@dataclass(frozen=True)
class Unit:
    text: str
    voice: str
    gap_after_s: float
    key: str


def _key(voice: str, text: str) -> str:
    return hashlib.sha256(f"v1|{ENGINE}|{voice}|{text}".encode("utf-8")).hexdigest()[:32]


def _paragraphs(text: str) -> List[str]:
    paras = (" ".join(p.split()) for p in re.split(r"\n\s*\n", text))
    return [p for p in paras if p]


def _with_last_gap_zero(units: List[Unit]) -> List[Unit]:
    if units:
        last = units[-1]
        units[-1] = Unit(last.text, last.voice, 0.0, last.key)
    return units


def narrator_units(prepared_text: str, voice: str) -> List[Unit]:
    units = [
        Unit(p, voice, HEADING_GAP_S if TTSService._is_subheading_line(p) else PARAGRAPH_GAP_S, _key(voice, p))
        for p in _paragraphs(prepared_text)
    ]
    return _with_last_gap_zero(units)


def cinematic_units(segments: List[Dict], voice_of: Callable[[str], str]) -> List[Unit]:
    units: List[Unit] = []
    for seg in segments:
        voice = voice_of(seg.get("speaker", ""))
        paras = _paragraphs(seg.get("text", ""))
        for i, p in enumerate(paras):
            gap = PARAGRAPH_GAP_S if i < len(paras) - 1 else TURN_GAP_S
            units.append(Unit(p, voice, gap, _key(voice, p)))
    return _with_last_gap_zero(units)


def _words(text: str) -> List[str]:
    out = (re.sub(r"[^\w]|_", "", w.lower()) for w in text.split())
    return [w for w in out if w]


def find_start(units: List[Unit], snippet: str, fraction: float) -> int:
    """Index of the unit to start at: the snippet's unit nearest to ``fraction`` of the words, else the unit at that fraction."""
    if not units:
        return 0
    counts = [len(_words(u.text)) for u in units]
    total = sum(counts) or 1
    shares, before = [], 0
    for c in counts:
        shares.append(before / total)
        before += c
    target = min(max(fraction, 0.0), 1.0)
    snip = _words(snippet)
    if snip:
        hits = [i for i, u in enumerate(units) if _words(u.text)[: len(snip)] == snip]
        if hits:
            return min(hits, key=lambda i: abs(shares[i] - target))
    at = [i for i, s in enumerate(shares) if s <= target]
    return at[-1] if at else 0
