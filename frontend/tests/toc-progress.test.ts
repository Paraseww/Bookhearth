import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { chapterShares, rowNote, listSummary } from '../src/lib/tocProgress.ts';

const book = [
  { id: 'toc', kind: 'front', word_count: 100 },
  { id: 'a', kind: 'chapter', word_count: 1500 },
  { id: 'b', kind: 'chapter', word_count: 3000 },
  { id: 'c', kind: 'chapter', word_count: 1500 },
  { id: 'notes', kind: 'back', word_count: 900 },
];

test('chapters before the reader are read, the one they are in is part read', () => {
  // 1500 + 1500 of 6000 words = 50%: a read, b half, c not started
  assert.deepEqual(chapterShares(book, 50), { a: 1, b: 0.5, c: 0 });
  assert.deepEqual(chapterShares(book, 0), { a: 0, b: 0, c: 0 });
  assert.deepEqual(chapterShares(book, 100), { a: 1, b: 1, c: 1 });
  assert.equal(chapterShares(book, 50).toc, undefined, 'front matter has no share');
});

test('row notes', () => {
  assert.equal(rowNote(book[2], 0), '20 min');
  assert.equal(rowNote(book[2], 0.5), '10 min left');
  assert.equal(rowNote(book[2], 1), 'Read');
  assert.equal(rowNote(book[0], undefined), '1 min');
});

test('the list summary', () => {
  assert.equal(listSummary(book, chapterShares(book, 50)), '1 of 3 chapters read · about 20 min to go');
  assert.equal(listSummary(book, chapterShares(book, 100)), '3 of 3 chapters read · finished');
  const long = [{ id: 'x', kind: 'chapter', word_count: 60000 }];
  assert.equal(listSummary(long, {}), '0 of 1 chapter read · about 6 h 40 min to go');
});

test('the chapter list shows each chapter with its progress line', () => {
  const code = readFileSync(new URL('../src/components/ReaderTocDrawer.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-chapter-progress/);
  assert.ok(!code.includes('className="block truncate">{chapter.title}'), 'names wrap instead of "…"');
});
