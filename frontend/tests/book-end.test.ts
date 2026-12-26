import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { bookEnding, listeningLength, seenEnding, markEndingSeen } from '../src/lib/bookEnd.ts';

// "The End" after the book's last real chapter (user picked mockup A, 2026-12-22).
const book = [
  { id: 'f', kind: 'front', estimated_listening_minutes: 3 },
  { id: 'c1', kind: 'chapter', estimated_listening_minutes: 150 },
  { id: 'c2', kind: 'chapter', estimated_listening_minutes: 210 },
  { id: 'notes', kind: 'back', estimated_listening_minutes: 20 },
];

test('only the last real chapter ends the book; back matter after it does not count', () => {
  assert.equal(bookEnding(book, 'c1'), null);
  assert.equal(bookEnding(book, 'notes'), null);
  assert.equal(bookEnding(book, 'f'), null);
  assert.deepEqual(bookEnding(book, 'c2'), { chapters: 2, listening: 'about 6 h of listening' });
});

test('a book with sections of unknown kind counts them as chapters', () => {
  const plain = [{ id: 'a', word_count: 1500 }, { id: 'b', word_count: 3000 }];
  assert.deepEqual(bookEnding(plain, 'b'), { chapters: 2, listening: 'about 26 min of listening' });
});

test('the listening length reads naturally', () => {
  assert.equal(listeningLength(0.4), 'less than a minute of listening');
  assert.equal(listeningLength(45), 'about 45 min of listening');
  assert.equal(listeningLength(80), 'about 1 h 20 min of listening');
  assert.equal(listeningLength(361), 'about 6 h of listening');
  assert.equal(listeningLength(390), 'about 6 h 30 min of listening');
});

test('the words fade in only the first time a book is finished', () => {
  assert.equal(seenEnding(null, 'b1'), false);
  const raw = markEndingSeen(null, 'b1');
  assert.equal(seenEnding(raw, 'b1'), true);
  assert.equal(seenEnding(raw, 'b2'), false);
  assert.equal(seenEnding('not json', 'b1'), false);
});

test('the reader draws The End with a way back to the shelf', () => {
  const code = readFileSync(new URL('../src/components/ReaderCanvas.tsx', import.meta.url), 'utf8');
  assert.match(code, /The End/);
  assert.match(code, /Back to your shelf/);
});

test('the last chapter shows The End instead of the "end of chapter" line', () => {
  const code = readFileSync(new URL('../src/components/ReaderCanvas.tsx', import.meta.url), 'utf8');
  assert.match(code, /\{!preparing && !ending && \(/);
});

test('The End waits until the last chapter is prepared (user, 2026-12-26)', () => {
  const reader = readFileSync(new URL('../src/components/ReaderCanvas.tsx', import.meta.url), 'utf8');
  assert.match(reader, /\{ending && !preparing && <BookEnd /);
  // Nor does it count as seen before its text is there, or its one fade-in would be lost.
  const page = readFileSync(new URL('../src/app/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /const endingInfo = activeChapterId && !needsEnhancement \? bookEnding/);
});

test('the page keeps room under it for the listening bar on every screen (user, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/ReaderCanvas.tsx', import.meta.url), 'utf8');
  const main = code.match(/<main className="([^"]+)"/)![1];
  assert.match(main, /\bpb-44\b/);
  assert.ok(!/\b(sm|md|lg):(py|pb)-/.test(main), 'no wider-screen rule may shrink the bottom space');
});
