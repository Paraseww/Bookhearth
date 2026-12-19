"""Samples of the new 50/50 blends to pick by ear (2026-12-19): every pair of same-gender character voices with
at least one of the 8 voices added on 2026-12-19 (35 for women, 18 for men). Same lines, page and Copy button as
scripts/make_voice_samples.py, with its own saved notes. Ticked blends join ``BLEND_VOICES`` in
app/services/voices.py with the user's words.

    .venv/bin/python scripts/make_new_blend_samples.py /mnt/c/EchoTest/new-blends
"""
import itertools
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import make_voice_samples as base  # noqa: E402

from app import config  # noqa: E402
from app.services import voices  # noqa: E402
from app.services.kokoro.engine import SAMPLE_RATE, load_speaker  # noqa: E402

NEW = {"af_alloy", "af_nova", "af_sky", "af_river", "af_jessica", "am_santa", "am_adam", "am_liam"}


def _items():
    """(section, gender, blend id, name, mix): pairs holding at least one new voice."""
    out = []
    for gender, real in (("Female", voices.FEMALE_CHARACTER_VOICES), ("Male", voices.MALE_CHARACTER_VOICES)):
        names = {v["id"]: v["name"] for v in real}
        for a, b in itertools.combinations([v["id"] for v in real], 2):
            if a in NEW or b in NEW:
                out.append((f"New {gender.lower()} blends (tick the ones worth keeping)", gender, f"blend_{a}_{b}",
                            f"{names[a]} + {names[b]}", {a: 0.5, b: 0.5}))
    return out


def main(out: str) -> None:
    os.makedirs(out, exist_ok=True)
    speaker = load_speaker(config.KOKORO_DIR, config.espeak_path())
    items = _items()
    gap = np.zeros(int(SAMPLE_RATE * base.GAP_S), dtype=np.float32)
    for n, (_, gender, vid, name, mix) in enumerate(items, 1):
        voices.BLEND_MIX[vid] = mix
        calm, _ = speaker.speak_paragraph(base.CALM, vid)
        loud, _ = speaker.speak_paragraph(base.EMOTIONAL, vid)
        base._wav(os.path.join(out, f"{vid}.wav"), np.concatenate([calm, gap, loud]))
        print(f"{n:2}/{len(items)} {gender:6} {name}", flush=True)
    base._page(out, items)
    page = os.path.join(out, "index.html")
    with open(page, encoding="utf-8") as f:
        text = f.read()
    # Its own saved notes and title; the page is otherwise the same as last time.
    text = (text.replace("echo-voice-notes-v1", "echo-new-blends-v1")
            .replace("Echo voices: describe by ear", "Echo: new blends")
            .replace("Echo voices: describe them by ear", f"New blends with the 8 added voices ({len(items)})"))
    with open(page, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "new-blends")
