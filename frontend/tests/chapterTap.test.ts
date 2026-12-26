import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { seekForWord, type Word } from '../src/lib/readalong.ts';

const read = (p: string) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');
// The session began at page word 10; the voice said its title first (-1), and words up to page word 14 are made.
const words: Word[] = [[0, 300, 'Title'], [500, 700, 'then'], [700, 900, 'the'], [900, 1300, 'rain'], [1400, 1600, 'it'], [1600, 1900, 'fell']];
const map = [-1, 10, 11, 12, 13, 14];

test('a line already made: go to its first word', () => {
  assert.equal(seekForWord(words, map, 13), 1400);
  assert.equal(seekForWord(words, map, 10), 500);
});

test('a line before the start, or not made yet: a new start is needed', () => {
  assert.equal(seekForWord(words, map, 4), null);
  assert.equal(seekForWord(words, map, 15), null);
  assert.equal(seekForWord([], [], 0), null);
  assert.equal(seekForWord(words, [-1, -1, -1, -1, -1, -1], 3), null);
});

test('a tap waits for a double click, and leaves selecting, highlights and links alone', () => {
  const canvas = read('components/ReaderCanvas.tsx');
  assert.match(canvas, /e\.detail > 1/);
  assert.match(canvas, /pageHl\.tapAt\(e\.clientX, e\.clientY\)\) return;\s+tapToListen/);
});
