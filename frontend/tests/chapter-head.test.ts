import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { numberWord, dropChapterNumber, firstIndex } from '../src/lib/chapterHead.ts';

// The chapter opening like a printed novel (user picked mockup A, 2026-12-21).
test('chapter numbers are spelled out up to ninety-nine', () => {
  assert.equal(numberWord(2), 'Two');
  assert.equal(numberWord(13), 'Thirteen');
  assert.equal(numberWord(40), 'Forty');
  assert.equal(numberWord(57), 'Fifty-Seven');
  assert.equal(numberWord(120), '120');
});

test('a number in front of the title that repeats the chapter number is dropped', () => {
  assert.equal(dropChapterNumber('II: Tom’s Early Life', 2), 'Tom’s Early Life');
  assert.equal(dropChapterNumber('ii. Tom', 2), 'Tom');
  assert.equal(dropChapterNumber('2 - The Start', 2), 'The Start');
  assert.equal(dropChapterNumber('XIV — Storm', 14), 'Storm');
  assert.equal(dropChapterNumber('1984', 3), '1984');
  assert.equal(dropChapterNumber('III: Not this one', 2), 'III: Not this one');
  assert.equal(dropChapterNumber('I Am Legend', 1), 'I Am Legend');
  assert.equal(dropChapterNumber('II', 2), 'II');
});

test('firstIndex finds the first prose paragraph', () => {
  assert.equal(firstIndex(['## h', 'text', 'more'], (s) => !s.startsWith('#')), 1);
  assert.equal(firstIndex(['## h'], (s) => !s.startsWith('#')), -1);
});

test('the opening has an ornament, minutes to listen and a drop cap; no word count', () => {
  const code = readFileSync(new URL('../src/components/ReaderCanvas.tsx', import.meta.url), 'utf8');
  assert.match(code, /min listen/);
  assert.match(code, /echo-dropcap/);
  assert.ok(!code.includes('words · about'), 'word count gone from the opening');
  assert.match(readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8'), /\.echo-dropcap::first-letter/);
});
