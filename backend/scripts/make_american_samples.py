"""Samples of all 20 of Kokoro's American voices to compare by ear (2026-12-19): the 8 Echo did not have yet
(downloaded into models/kokoro/voices, not offered to characters until the user picks them) and the 12 it has,
with their current descriptions. Same two lines as scripts/make_voice_samples.py. Writes WAV files and an
index.html with players, a notes box per voice, a "Use this voice" tick for the new ones, and a Copy button.

    .venv/bin/python scripts/make_american_samples.py /mnt/c/EchoTest/american-voices
"""
import html
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from make_voice_samples import CALM, EMOTIONAL, GAP_S, _wav  # noqa: E402

from app import config  # noqa: E402
from app.services import voices  # noqa: E402
from app.services.kokoro.engine import SAMPLE_RATE, load_speaker  # noqa: E402

NEW = [("af_alloy", "Alloy"), ("af_jessica", "Jessica"), ("af_nova", "Nova"), ("af_river", "River"),
       ("af_sky", "Sky"), ("am_adam", "Adam"), ("am_liam", "Liam"), ("am_santa", "Santa")]


def _items():
    """(section, gender, id, name, current description or None, new?)."""
    out = [("New voices (not in Echo yet)", "Female" if v.startswith("af") else "Male", v, n, None, True)
           for v, n in NEW]
    notes = voices.voice_descriptions()
    for v in voices.NARRATOR_VOICES:
        out.append(("Voices Echo already has", v["gender"], v["id"], f"Narrator: {v['name']}",
                    "narrator only", False))
    for gender, real in (("Female", voices.FEMALE_CHARACTER_VOICES), ("Male", voices.MALE_CHARACTER_VOICES)):
        out += [("Voices Echo already has", gender, v["id"], v["name"], notes.get(v["id"], ""), False) for v in real]
    return out


def main(out: str) -> None:
    os.makedirs(out, exist_ok=True)
    speaker = load_speaker(config.KOKORO_DIR, config.espeak_path())
    items = _items()
    gap = np.zeros(int(SAMPLE_RATE * GAP_S), dtype=np.float32)
    for n, (_, gender, vid, name, _, _) in enumerate(items, 1):
        calm, _ = speaker.speak_paragraph(CALM, vid)
        loud, _ = speaker.speak_paragraph(EMOTIONAL, vid)
        _wav(os.path.join(out, f"{vid}.wav"), np.concatenate([calm, gap, loud]))
        print(f"{n:2}/{len(items)} {gender:6} {name}", flush=True)
    _page(out, items)


def _page(out: str, items) -> None:
    body, section = [], None
    for sec, gender, vid, name, current, new in items:
        if sec != section:
            if section is not None:
                body.append("</div>")
            body.append(f"<h2>{html.escape(sec)}</h2><div class='grid'>")
            section = sec
        tag = "♀ Female" if gender == "Female" else "♂ Male"
        now = f"<div class='now'>Your words now: {html.escape(current)}</div>" if current else ""
        tick = f"<label class='tick'><input type='checkbox' data-use='{vid}'> Use this voice</label>" if new else ""
        body.append(f"<div class='card' data-id='{vid}' data-name='{html.escape(name)}' data-gender='{gender}'>"
                    f"<div class='name'>{html.escape(name)} <span class='g'>{tag}</span> <code>{vid}</code></div>"
                    f"{now}<audio controls preload='none' src='{vid}.wav'></audio>{tick}"
                    f"<textarea data-note='{vid}' rows='2' placeholder='How old it sounds, its tone, who it suits'>"
                    f"</textarea></div>")
    body.append("</div>")
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Echo: all American voices</title>
<style>
body {{ font-family: Georgia, serif; background: #F4ECDA; color: #3A2E24; max-width: 1100px; margin: 2rem auto;
       padding: 0 1rem; }}
h1 {{ font-weight: normal; }} h2 {{ font-weight: normal; margin-top: 2rem; border-bottom: 1px solid #D9C9AA; }}
.lines {{ background: #FBF6EA; border: 1px solid #D9C9AA; padding: .6rem 1rem; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: .8rem; }}
.card {{ background: #FBF6EA; border: 1px solid #D9C9AA; padding: .6rem; }}
.name {{ margin-bottom: .3rem; font-size: 1.1em; }} code {{ color: #6B5A47; font-size: .75em; }}
.g {{ font-size: .8em; color: #6B5A47; }} .now {{ font-size: .9em; font-style: italic; color: #6B5A47; }}
audio {{ width: 100%; margin-top: .3rem; }}
textarea {{ width: 100%; box-sizing: border-box; font: inherit; margin-top: .3rem; }}
.tick {{ display: block; margin-top: .3rem; }}
.bar {{ position: sticky; top: 0; background: #F4ECDA; padding: .6rem 0; border-bottom: 1px solid #D9C9AA; }}
button {{ font: inherit; padding: .3rem .9rem; border: 1px solid #3A2E24; background: #FBF6EA; cursor: pointer; }}
#done {{ margin-left: .6rem; font-style: italic; color: #6B5A47; }}
</style></head><body>
<h1>All 20 American voices</h1>
<p>Kokoro has 20 American voices. Echo had 12; the other 8 are downloaded and shown first. Each voice reads the
same two lines as last time:</p>
<div class="lines"><p>1. {html.escape(CALM)}</p><p>2. {html.escape(EMOTIONAL)}</p></div>
<p>For the <b>new</b> voices: tick <b>Use this voice</b> on the ones worth adding and write a few words (how old
it sounds, its tone, who it suits). Listen especially for older-sounding ones. For voices Echo <b>already has</b>,
your current words are shown; write only if you want to change them. Notes stay in this browser if you close the
page. When you are done, press <b>Copy my notes</b> and paste them to Claude.</p>
<div class="bar"><button id="copy">Copy my notes</button><span id="done"></span></div>
{''.join(body)}
<script>
const KEY = 'echo-american-voices-v1';
let saved = {{}};
try {{ saved = JSON.parse(localStorage.getItem(KEY) || '{{}}'); }} catch (e) {{}}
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
  try {{ localStorage.setItem(KEY, JSON.stringify({{notes, use}})); }} catch (e) {{}}
  saved = {{notes, use}};
}}
document.getElementById('copy').addEventListener('click', async () => {{
  save();
  const lines = [];
  document.querySelectorAll('.card').forEach(card => {{
    const id = card.dataset.id, note = (saved.notes || {{}})[id], used = (saved.use || {{}})[id];
    if (!note && !used) return;
    lines.push(`${{card.dataset.gender}} | ${{card.dataset.name}} (${{id}})${{used ? ' [use this voice]' : ''}}: ${{note || ''}}`);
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
    main(sys.argv[1] if len(sys.argv) > 1 else "american-voices")
