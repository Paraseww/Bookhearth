import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { spokenStartMs, type Word } from '../src/lib/readalong.ts';

const read = (p: string) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');
const page = ['the', 'rain', 'fell', 'key', 'points', 'the', 'lamps'];
const words: Word[] = [[0, 200, 'The'], [200, 500, 'rain'], [500, 900, 'fell.'], [1200, 1500, 'Key'], [1500, 1900, 'points.'], [2300, 2400, 'The'], [2400, 2900, 'lamps']];

test('a tapped line starts at its first spoken word, not at the same word earlier', () => {
  assert.equal(spokenStartMs(words, page, 0), 0);
  assert.equal(spokenStartMs(words, page, 3), 1200);
  assert.equal(spokenStartMs(words, page, 5), 2300);
});

test('a first word the voice says differently: the next one it knows', () => {
  assert.equal(spokenStartMs([[0, 100, 'Rain'], [400, 500, 'twenty'], [500, 700, 'ships']], ['rain', '20', 'ships'], 1), 500);
  assert.equal(spokenStartMs(words, page, 99), null);
  assert.equal(spokenStartMs([], page, 0), null);
});

test('the summary can be tapped, and its line dragged', () => {
  const drawer = read('components/ReaderNotesDrawer.tsx');
  assert.match(drawer, /aria-label="Seek in the summary"/);
  assert.match(drawer, /Tap a line to listen from there/);
  assert.match(read('app/page.tsx'), /spokenStartMs\(/);
});
