import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { forgetProgress, type Spots } from '../src/lib/reading.ts';
import { forgetChapters, readShares, tickedChapters, type ChapterRead } from '../src/lib/tocProgress.ts';
import { forgetEnding, markEndingSeen, seenEnding } from '../src/lib/bookEnd.ts';

// A removed book that is added again starts as a new one (user, 2026-12-29: old chapter ticks came back).
const spot = { chapter_id: 'c14', para: 3, snippet: 'x', percent: 97, at: 5 };
const note = { id: 'n1', chapter_id: 'c1', text: 'mine', at: 1 };

test('the place in the book goes, other books stay', () => {
  const spots = { a: { here: spot, audio: spot, marks: [spot], removed: [], restart: 2 }, b: { here: spot } } as Spots;
  const out = forgetProgress(spots, { a: { chapter_id: 'c14' }, b: { chapter_id: 'c1' } }, 'a');
  assert.deepEqual(out, { spots: { b: { here: spot } }, lastChapters: { b: { chapter_id: 'c1' } } });
});

test('the reader’s own highlights and notes stay', () => {
  const spots = { a: { here: spot, chapter_notes: [note], highlights: [], cn_removed: [] } } as unknown as Spots;
  assert.deepEqual(forgetProgress(spots, {}, 'a').spots, { a: { chapter_notes: [note] } });
});

test('chapters read and chapters marked by hand are both forgotten', () => {
  const all: ChapterRead = { a: { c1: { share: 1, at: 1 }, c2: { share: 0, at: 0, ticked: 4 } }, b: { c1: { share: 1, at: 1 } } };
  const next = forgetChapters(all, 'a');
  const chapters = [{ id: 'c1', word_count: 10 }, { id: 'c2', word_count: 10 }];
  assert.deepEqual(readShares(next, 'a', chapters), readShares({}, 'a', chapters));
  assert.equal(tickedChapters(next, 'a', chapters).size, 0);
  assert.deepEqual(next.b, all.b);
});

test('its ending can be a surprise again', () => {
  const raw = markEndingSeen(markEndingSeen(null, 'a'), 'b');
  assert.equal(seenEnding(forgetEnding(raw, 'a'), 'a'), false);
  assert.equal(seenEnding(forgetEnding(raw, 'a'), 'b'), true);
  assert.equal(forgetEnding(null, 'a'), '[]');
});

test('removing a book, and adding one that is not on the shelf, both forget it', () => {
  const page = readFileSync(new URL('../src/app/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /await deleteBook\(book\.id\);\s*forgetBook\(book\.id\);/);
  assert.match(page, /if \(readingSynced && !libraryBooks\.some\([^\n]*\) forgetBook\(/);
});
