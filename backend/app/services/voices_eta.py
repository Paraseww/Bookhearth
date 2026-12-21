"""A rough estimate of how long until a chapter's character voices are ready, for the note the reader sees while
waiting (user, 2026-12-21). Times are measured averages of the Claude calls (usage logs, 2026-12-17)."""
import math
from typing import Dict

GUIDE_PART_WORDS = 3000  # the guide reads a chapter in parts of about this size
GUIDE_PART_S = 9  # one guide call
GUIDE_JOIN_S = 8  # joining the parts' guides when there are several
FIX_S = 6  # the fix step (mostly no Claude at all; a few calls when it finds spots)
VOICES_S = 10  # casting a chapter of up to 5,000 words
VOICES_PER_5000_S = 5  # each further 5,000 words
FIRST_AUDIO_S = 4  # the first sentences in the new voices
MAX_WAIT_S = 180  # sessions.VOICES_WAIT_S: after this the narrator reads anyway


def _left(status: str, seconds: float) -> float:
    if status == "done":
        return 0.0
    return seconds / 2 if status == "running" else seconds


def estimate_voices_wait(steps: Dict[str, str], words: int, dwell_left: float) -> int:
    """Seconds until the voices are ready: what is left of the open-chapter wait plus each step not done yet."""
    parts = max(1, math.ceil(max(0, words) / GUIDE_PART_WORDS))
    guide = parts * GUIDE_PART_S + (GUIDE_JOIN_S if parts > 1 else 0)
    voices = VOICES_S + VOICES_PER_5000_S * max(0, math.ceil(max(0, words) / 5000) - 1)
    total = (max(0.0, dwell_left) + _left(steps.get("guide", "waiting"), guide)
             + _left(steps.get("fix", "waiting"), FIX_S) + _left(steps.get("voices", "waiting"), voices) + FIRST_AUDIO_S)
    return int(min(MAX_WAIT_S, round(total)))
