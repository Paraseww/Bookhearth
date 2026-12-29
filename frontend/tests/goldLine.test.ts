import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// "One gold line" (user, 2026-12-29): the same thin line says that Echo is working, everywhere.
const read = (name: string) => readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8');
const css = read('app/globals.css');
const bar = read('components/ReaderAudioRibbon.tsx');
const shelf = read('components/EchoBookshelf.tsx');

test('while a book is read, the line goes round its box and scans are explained', () => {
  assert.match(shelf, /className="echo-line-round"/);
  assert.match(shelf, /Scanned books take longer/);
});

test('before the first sound, the line turns round the play button, without dots', () => {
  assert.match(bar, /echo-line-turn/);
  assert.doesNotMatch(bar, />…</);
});

test('while the voices get ready only the bar moves, not the button too', () => {
  assert.match(bar, /const turning = !voices && /);
});

test('the lines stand still for readers who turned animations off', () => {
  const still = [...css.matchAll(/@media \(prefers-reduced-motion: reduce\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]).join('\n');
  for (const name of ['echo-line-round', 'echo-line-turn', 'echo-progress-bar']) {
    assert.match(still, new RegExp(`\\.${name}[^{]*\\{[^}]*animation: none`), name);
  }
});
