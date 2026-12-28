import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

const SRC = join(import.meta.dirname, '..', 'src')

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? files(p) : /\.(tsx?|css)$/.test(name) ? [p] : []
  })
}

const STYLE_BANS: RegExp[] = [
  /bg-gradient|from-\w+-\d|via-\w+-\d|to-\w+-\d|backdrop-blur|blur-|shadow-2xl|animate-(pulse|ping|bounce)/,
  /\b(indigo|violet|cyan|pink|fuchsia)-\d{2,3}\b/,
  /\b(bg|text|border|ring|from|via|to|fill|stroke|decoration|outline|divide|placeholder|accent|caret)-(white|black|slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)\b/,
  /-\[#[0-9a-fA-F]{3,8}\]/,
  /shadow-(lg|xl)\b|animate-spin|drop-shadow/,
  /\becho-(primary|cyan|violet|pink)\b|\bsurface-\d+\b/,
]

const WORDS = /Gateway|Studio|Sanctuary|Cinematic|Neural|Intelligent/

// Allowed exceptions: "file-suffix::exact matched text" -> reason.
const ALLOWED_WORDS: Record<string, string> = {
  // Microsoft Edge TTS voice id sent to the backend; never shown to readers.
  'en-US-ChristopherNeural': 'TTS voice id, not UI text',
}

// Text a reader can see: string literals and JSX text (between > and <).
function visibleText(src: string): string[] {
  const out: string[] = []
  src = src.replace(/^\s*(import|export)\b[^\n]*\bfrom\s+['"][^'"]*['"]/gm, '') // import paths are not UI text
  for (const m of src.matchAll(/(['"`])((?:\\.|(?!\1)[^\\\n])*)\1/g)) out.push(m[2])
  for (const m of src.matchAll(/>([^<>{};=]+)</g)) out.push(m[1])
  return out
}

test('no AI-demo styling in src', () => {
  const bad: string[] = []
  for (const f of files(SRC)) {
    const s = readFileSync(f, 'utf8')
    for (const re of STYLE_BANS) {
      const m = s.match(re)
      if (m) bad.push(`${f.slice(SRC.length)}: ${m[0]}`)
    }
  }
  assert.deepEqual(bad, [])
})

test('no jargon words in visible text', () => {
  const bad: string[] = []
  for (const f of files(SRC)) {
    if (f.endsWith('.css')) continue
    for (const t of visibleText(readFileSync(f, 'utf8'))) {
      const m = t.match(WORDS)
      if (m && !ALLOWED_WORDS[t]) bad.push(`${f.slice(SRC.length)}: ${t.slice(0, 60)}`)
    }
  }
  assert.deepEqual(bad, [])
})

// One typeface on the shelf (user, 2026-12-21): covers, rings and the add spot use the same font as the rest of the page.
test('the shelf uses one typeface', () => {
  for (const name of ['BookCover.tsx', 'EchoBookshelf.tsx']) {
    const code = readFileSync(join(SRC, 'components', name), 'utf8')
    for (const re of [/font-cover/, /\bInter\b/, /\buppercase\b/]) assert.ok(!re.test(code), `${name}: ${re}`)
  }
  const config = readFileSync(join(SRC, '..', 'tailwind.config.ts'), 'utf8')
  assert.ok(!/\bcover:/.test(config), 'tailwind.config.ts still has a cover font family')
})

// Two fonts and one short list of sizes (user, 2026-12-28: "consistency"). Only drawings that are scaled have their own.
test('text sizes come from the one list, and only two fonts are named', () => {
  const drawn = ['BookCover.tsx', 'StampMark.tsx', 'EchoBookshelf.tsx']
  const dir = join(SRC, 'components')
  const odd = readdirSync(dir)
    .filter((n) => n.endsWith('.tsx') && !drawn.includes(n))
    .filter((n) => /text-\[[\d.]+(px|rem)\]/.test(readFileSync(join(dir, n), 'utf8')))
  assert.deepEqual(odd, [])
  const css = ['globals.css', 'tour.css'].map((n) => readFileSync(join(SRC, 'app', n), 'utf8')).join('\n')
  const first = [...css.matchAll(/font(?:-family)?:[^;{}]*?'([^']+)'/g)].map((m) => m[1])
  assert.deepEqual([...new Set(first)].sort(), ['Literata', 'Nunito Sans Variable'])
})

// A short ledge stretches on hover only when something after the hovered book slides (review, 2026-12-21).
test('a short ledge stretches only when a later item slides', () => {
  const css = readFileSync(join(SRC, 'app', 'globals.css'), 'utf8')
  const rules = css.split('\n').filter((l) => l.includes('.echo-ledge {') && l.includes(':has('))
  assert.equal(rules.length, 2)
  for (const r of rules) assert.ok(r.includes('.echo-shelf-book:not(:last-child)'), r)
})

// Page edges are plain paper with soft shading, not a grid of lines (user picked option B, 2026-12-21).
test('page edges are plain shaded paper, not repeated lines', () => {
  const code = readFileSync(join(SRC, 'components', 'BookCover.tsx'), 'utf8')
  assert.ok(!/<pattern\b/.test(code), 'BookCover.tsx still draws a repeated line pattern')
  assert.ok(/<linearGradient id=\{PAGE_EDGE_ID\}/.test(code), 'page edge shading missing')
})

test('the Voices panel shows no character list (user, 2026-12-21: not useful to readers)', () => {
  const code = readFileSync(new URL('../src/components/VoicesPanel.tsx', import.meta.url), 'utf8');
  assert.ok(!code.includes('aria-label="Characters"'));
  assert.ok(!code.includes('{c.voice_name}'));
});

test('the narrator voice is chosen with themed buttons, not a grey system dropdown (user, 2026-12-21)', () => {
  const read = (file: string) => readFileSync(new URL(`../src/components/${file}.tsx`, import.meta.url), 'utf8');
  for (const screen of ['VoicesPanel', 'ProfileSections']) {
    assert.ok(!read(screen).includes('<select'), screen);
    assert.match(read(screen), /<ChoiceButtons/);
  }
  assert.match(read('ChoiceButtons'), /role="radiogroup"/);
});

test('the Voices panel ends with a calm sound wave and one line (user picked C, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/VoicesPanel.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-voices-art/);
  assert.match(code, /Every story sounds better/);
});

test('an empty notebook shows a small highlight-and-note demo (user picked A, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/ReaderNotesDrawer.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-notebook-empty/);
  assert.match(code, /Nothing saved yet/);
  const css = readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /@keyframes echo-demo-sweep/);
  assert.match(css, /prefers-reduced-motion: no-preference\) \{[^}]*\.echo-demo/);
});

test('the Summary tab is an app-like player with soft boxes (user picked B, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/ReaderNotesDrawer.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-summary-player/);
  assert.match(code, /Short on time\?/);
  assert.match(code, /The main idea/);
  assert.match(code, /Make a 2-minute summary/);
});

test('notebook notes and highlights are chat bubbles (user picked B, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/ReaderNotesDrawer.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-book-bubble/);
  assert.match(code, /data-my-bubble/);
  assert.match(code, /data-hl-note-bubble style=\{\{ background: `var\(--hl-/);
  assert.ok(!/>\s*Remove\s*</.test(code), 'actions are small round icons, not words beside the card');
});

test('Text and colours: page swatches, pill switches and a live sample (user picked A, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/ReaderDisplayModal.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-text-sample/);
  assert.match(code, /<ThemeSwatches/);
  assert.match(readFileSync(new URL('../src/components/ThemeSwatches.tsx', import.meta.url), 'utf8'), /data-theme-swatch/);
  assert.match(code, /aria-label=\{`Line spacing: \$\{name\}`\}/);
});
