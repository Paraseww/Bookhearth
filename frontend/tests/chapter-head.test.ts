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

// Printed-page text (user picked mockup A, 2026-12-21).
import { openingIndexes } from '../src/lib/chapterHead.ts';

test('a short first line gets small capitals and the drop cap moves to the first real paragraph', () => {
  const paras = ['## Heading', 'Let us skip a number of years.', 'London was fifteen hundred years old, and was a great town—for that day. It had a hundred thousand inhabitants—some think double as many.', 'More.'];
  const prose = (p: string) => !p.startsWith('#');
  assert.deepEqual(openingIndexes(paras, prose, (p) => p), { lead: 1, drop: 2 });
});

test('a long first paragraph takes the drop cap itself, with no small-capital line', () => {
  const long = 'x'.repeat(200);
  assert.deepEqual(openingIndexes(['## h', long, 'next'], (p) => !p.startsWith('#'), (p) => p), { lead: -1, drop: 1 });
});

test('no prose at all: no opening marks', () => {
  assert.deepEqual(openingIndexes(['## h'], () => false, (p) => p), { lead: -1, drop: -1 });
});

test('the old Normal line spacing (1.8) becomes the new, tighter Normal', async () => {
  const { parseSavedSettings, DEFAULT_SETTINGS } = await import('../src/lib/settings.ts');
  assert.equal(DEFAULT_SETTINGS.lineHeight, 1.65);
  assert.equal(parseSavedSettings('{"lineHeight":1.8}').lineHeight, 1.65);
  assert.equal(parseSavedSettings('{"lineHeight":2.1}').lineHeight, 2.1);
});

test('prose is justified with word breaks; the short opening line is in small capitals', () => {
  const css = readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /\.echo-lead::first-line/);
  const code = readFileSync(new URL('../src/components/ReaderCanvas.tsx', import.meta.url), 'utf8');
  assert.match(code, /echo-lead/);
  assert.match(code, /hyphens-auto/);
});

test('a paragraph starting with a number never gets the drop cap (user, 2026-12-21: "5 Introduction A week…")', () => {
  const prose = (p: string) => !p.startsWith('#');
  const glued = '5 Introduction A week after our daughter Lauren was born, Bonnie and I were completely exhausted. Each night Lauren kept waking us up.';
  assert.deepEqual(openingIndexes([glued, 'next'], prose, (p) => p), { lead: -1, drop: -1 });
  assert.deepEqual(openingIndexes(['12.', glued], prose, (p) => p), { lead: -1, drop: -1 });
  const quoted = '“Well,” said Tom, and he went on walking down the long road towards the bridge, where the houses were tall and old and dark.';
  assert.deepEqual(openingIndexes([quoted], prose, (p) => p), { lead: -1, drop: 0 });
});

test('Echo’s own fixes are not marked on the page (user, 2026-12-21: a system thing)', () => {
  const code = readFileSync(new URL('../src/components/ReaderCanvas.tsx', import.meta.url), 'utf8');
  assert.ok(!code.includes('IssueMark'));
});

test('the top bar shows the chapter by its own name', async () => {
  const { barChapterName } = await import('../src/lib/chapterHead.ts');
  assert.equal(barChapterName('Chapter 8: Discovering Our Different Emotional Needs'), 'Discovering Our Different Emotional Needs');
  assert.equal(barChapterName('II: Tom’s Early Life'), 'Tom’s Early Life');
  assert.equal(barChapterName('Chapter 8'), 'Chapter 8');
  assert.equal(barChapterName('Introduction'), 'Introduction');
  assert.equal(barChapterName('1984'), '1984');
});

test('the top bar uses icons and puts the book above the chapter', () => {
  const code = readFileSync(new URL('../src/components/ReaderNavbar.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-bar-book/);
  assert.ok(!code.includes('>\n          Notebook\n'), 'Notebook is an icon now');
  assert.match(code, /aria-label="Notebook"/);
});

test('the top bar gives both sides equal room so the title is centred', () => {
  const code = readFileSync(new URL('../src/components/ReaderNavbar.tsx', import.meta.url), 'utf8');
  const sides = code.match(/data-bar-side className="flex flex-1 basis-0/g) ?? [];
  assert.equal(sides.length, 2);
});
