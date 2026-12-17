"""Samples of voice blends to pick by ear (2026-12-17): every pair of same-gender character voices mixed 50/50,
plus the real voices, each saying the same line. Writes WAV files and an index.html with players.

    .venv/bin/python scripts/make_blend_samples.py /mnt/c/EchoTest/blend-samples

Picked blends go into ``BLEND_VOICES`` in app/services/voices.py.
"""
import html
import itertools
import os
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config  # noqa: E402
from app.services import voices  # noqa: E402
from app.services.kokoro.engine import SAMPLE_RATE, load_speaker  # noqa: E402

LINE = ("\"Let me in, I beg thee!\" cried the boy. \"I have walked all night, and the rain is cold. "
        "Will no one open the gate?\"")


def _wav(path: str, samples: np.ndarray) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.tobytes())


def main(out: str) -> None:
    os.makedirs(out, exist_ok=True)
    speaker = load_speaker(config.KOKORO_DIR, config.espeak_path())
    rows = []
    for gender, real in (("Female", voices.FEMALE_CHARACTER_VOICES), ("Male", voices.MALE_CHARACTER_VOICES)):
        ids = [v["id"] for v in real]
        names = {v["id"]: v["name"] for v in real}
        items = [(vid, names[vid], None) for vid in ids]
        items += [(f"blend_{a}_{b}", f"{names[a]} + {names[b]}", {a: 0.5, b: 0.5})
                  for a, b in itertools.combinations(ids, 2)]
        for vid, name, mix in items:
            if mix:
                voices.BLEND_MIX[vid] = mix
            samples, _ = speaker.speak_paragraph(LINE, vid)
            _wav(os.path.join(out, f"{vid}.wav"), samples)
            rows.append((gender, vid, name, mix is not None))
            print(f"{gender:6} {name:18} {len(samples) / SAMPLE_RATE:.1f} s", flush=True)
    body = []
    for gender in ("Female", "Male"):
        body.append(f"<h2>{gender}</h2><table>")
        for g, vid, name, blend in rows:
            if g == gender:
                kind = "blend" if blend else "voice"
                body.append(f"<tr class='{kind}'><td>{html.escape(name)}</td><td><code>{vid}</code></td>"
                            f"<td><audio controls preload='none' src='{vid}.wav'></audio></td></tr>")
        body.append("</table>")
    page = ("<!doctype html><meta charset='utf-8'><title>Echo voice blends</title><style>"
            "body{font-family:Georgia,serif;background:#F4ECDA;color:#3A2E24;max-width:760px;margin:2em auto}"
            "td{padding:4px 10px}tr.voice td:first-child{font-weight:bold}</style>"
            "<h1>Echo voice blends</h1><p>Real voices in bold, then every 50/50 mix of two. "
            "Tell Claude which mixes sound like a new person.</p>" + "".join(body))
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("wrote", os.path.join(out, "index.html"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "blend-samples")
