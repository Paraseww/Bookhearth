"""Samples of Echo's voices to describe by ear (2026-12-19): the 10 character voices, every 50/50 blend of two
same-gender character voices, and the 2 narrator voices for comparison. Each says the same calm line and the same
emotional line. Writes WAV files and an index.html with players, a notes box per voice, a "Use this blend" tick
for blends, and a button that copies every note (notes are kept in the browser while the page is open again).

    .venv/bin/python scripts/make_voice_samples.py /mnt/c/EchoTest/voice-samples

The notes become each voice's description, which Claude reads to choose a voice that suits a character; ticked
blends join ``BLEND_VOICES`` in app/services/voices.py.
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

CALM = "It was late in the evening when I came home. The house was quiet, and the fire had nearly gone out."
EMOTIONAL = "\"How dare you speak to me like that!\" she cried. \"Leave this house at once, and never come back!\""
GAP_S = 0.6


def _wav(path: str, samples: np.ndarray) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.tobytes())


def _items():
    """(section, gender, voice id, name, mix or None)."""
    out = []
    for v in voices.NARRATOR_VOICES:
        out.append(("Narrator voices (for comparison; never given to characters)", v["gender"], v["id"],
                    f"Narrator: {v['name']}", None))
    for gender, real in (("Female", voices.FEMALE_CHARACTER_VOICES), ("Male", voices.MALE_CHARACTER_VOICES)):
        for v in real:
            out.append((f"{gender} character voices", gender, v["id"], v["name"], None))
    for gender, real in (("Female", voices.FEMALE_CHARACTER_VOICES), ("Male", voices.MALE_CHARACTER_VOICES)):
        names = {v["id"]: v["name"] for v in real}
        for a, b in itertools.combinations([v["id"] for v in real], 2):
            out.append((f"{gender} blends (tick the ones worth keeping)", gender, f"blend_{a}_{b}",
                        f"{names[a]} + {names[b]}", {a: 0.5, b: 0.5}))
    return out


def main(out: str) -> None:
    os.makedirs(out, exist_ok=True)
    speaker = load_speaker(config.KOKORO_DIR, config.espeak_path())
    items = _items()
    gap = np.zeros(int(SAMPLE_RATE * GAP_S), dtype=np.float32)
    for n, (_, gender, vid, name, mix) in enumerate(items, 1):
        if mix:
            voices.BLEND_MIX[vid] = mix
        calm, _ = speaker.speak_paragraph(CALM, vid)
        loud, _ = speaker.speak_paragraph(EMOTIONAL, vid)
        _wav(os.path.join(out, f"{vid}.wav"), np.concatenate([calm, gap, loud]))
        print(f"{n:2}/{len(items)} {gender:6} {name}", flush=True)
    _page(out, items)


def _page(out: str, items) -> None:
    body, section = [], None
    for sec, gender, vid, name, mix in items:
        if sec != section:
            if section is not None:
                body.append("</div>")
            body.append(f"<h2>{html.escape(sec)}</h2><div class='grid'>")
            section = sec
        narrator = vid in {v["id"] for v in voices.NARRATOR_VOICES}
        tick = (f"<label class='tick'><input type='checkbox' data-use='{vid}'> Use this blend</label>"
                if mix else "")
        notes = "" if narrator else (f"<textarea data-note='{vid}' rows='2' "
                                     f"placeholder='A few words: age, tone, who it suits'></textarea>")
        body.append(f"<div class='card' data-id='{vid}' data-name='{html.escape(name)}' data-gender='{gender}'>"
                    f"<div class='name'>{html.escape(name)} <code>{vid}</code></div>"
                    f"<audio controls preload='none' src='{vid}.wav'></audio>{tick}{notes}</div>")
    body.append("</div>")
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Echo voices: describe by ear</title>
<style>
body {{ font-family: Georgia, serif; background: #F4ECDA; color: #3A2E24; max-width: 1100px; margin: 2rem auto;
       padding: 0 1rem; }}
h1 {{ font-weight: normal; }} h2 {{ font-weight: normal; margin-top: 2rem; border-bottom: 1px solid #D9C9AA; }}
.lines {{ background: #FBF6EA; border: 1px solid #D9C9AA; padding: .6rem 1rem; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: .8rem; }}
.card {{ background: #FBF6EA; border: 1px solid #D9C9AA; padding: .6rem; }}
.name {{ margin-bottom: .3rem; }} code {{ color: #6B5A47; font-size: .8em; }}
audio {{ width: 100%; }} textarea {{ width: 100%; box-sizing: border-box; font: inherit; margin-top: .3rem; }}
.tick {{ display: block; margin-top: .3rem; }}
.bar {{ position: sticky; top: 0; background: #F4ECDA; padding: .6rem 0; border-bottom: 1px solid #D9C9AA; }}
button {{ font: inherit; padding: .3rem .9rem; border: 1px solid #3A2E24; background: #FBF6EA; cursor: pointer; }}
#done {{ margin-left: .6rem; font-style: italic; color: #6B5A47; }}
</style></head><body>
<h1>Echo voices: describe them by ear</h1>
<p>Each voice reads the same two lines:</p>
<div class="lines"><p>1. {html.escape(CALM)}</p><p>2. {html.escape(EMOTIONAL)}</p></div>
<p>Write a few words for each character voice: how old it sounds, its tone, and what kind of character it suits
(for example "young boy, light, shy" or "older woman, proud, sharp"). For the blends, tick only the ones worth
keeping and describe those. Your notes stay in this browser if you close the page. When you are done, press
<b>Copy my notes</b> and paste them to Claude.</p>
<div class="bar"><button id="copy">Copy my notes</button><span id="done"></span></div>
{''.join(body)}
<script>
const KEY = 'echo-voice-notes-v1';
const saved = JSON.parse(localStorage.getItem(KEY) || '{{}}');
document.querySelectorAll('[data-note]').forEach(t => {{
  t.value = (saved.notes || {{}})[t.dataset.note] || '';
  t.addEventListener('input', save);
}});
document.querySelectorAll('[data-use]').forEach(c => {{
  c.checked = !!(saved.use || {{}})[c.dataset.use];
  c.addEventListener('change', save);
}});
function save() {{
  const notes = {{}}, use = {{}};
  document.querySelectorAll('[data-note]').forEach(t => {{ if (t.value.trim()) notes[t.dataset.note] = t.value.trim(); }});
  document.querySelectorAll('[data-use]').forEach(c => {{ if (c.checked) use[c.dataset.use] = true; }});
  localStorage.setItem(KEY, JSON.stringify({{notes, use}}));
}}
document.getElementById('copy').addEventListener('click', async () => {{
  save();
  const s = JSON.parse(localStorage.getItem(KEY) || '{{}}'), lines = [];
  document.querySelectorAll('.card').forEach(card => {{
    const id = card.dataset.id, note = (s.notes || {{}})[id], used = (s.use || {{}})[id];
    const blend = card.querySelector('[data-use]');
    if (blend && !used) return;
    if (!note && !used) return;
    lines.push(`${{card.dataset.gender}} | ${{card.dataset.name}} (${{id}})${{used ? ' [use this blend]' : ''}}: ${{note || ''}}`);
  }});
  const text = lines.join('\\n') || '(no notes yet)';
  try {{ await navigator.clipboard.writeText(text); document.getElementById('done').textContent = 'Copied ' + lines.length + ' voices.'; }}
  catch (e) {{ prompt('Copy these notes:', text); }}
}});
</script>
</body></html>
"""
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "voice-samples")
