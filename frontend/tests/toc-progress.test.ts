import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { chapterShares, rowNote, listSummary, shareInChapter, recordRead, readShares, parseChapterRead } from '../src/lib/tocProgress.ts';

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
  assert.equal(rowNote(book[2], 0), '17 min');
  assert.equal(rowNote(book[2], 0.5), '9 min left');
  assert.equal(rowNote(book[2], 1), 'Read');
  assert.equal(rowNote(book[0], undefined), '1 min');
});

test('the list summary', () => {
  assert.equal(listSummary(book, chapterShares(book, 50)), '1 of 3 chapters read · about 17 min to the end');
  assert.equal(listSummary(book, chapterShares(book, 100)), '3 of 3 chapters read · finished');
  const long = [{ id: 'x', kind: 'chapter', word_count: 60000 }];
  assert.equal(listSummary(long, {}), '0 of 1 chapter read · about 5 h 43 min to the end');
});

test('the chapter list shows each chapter with its progress line', () => {
  const code = readFileSync(new URL('../src/components/ReaderTocDrawer.tsx', import.meta.url), 'utf8');
  assert.match(code, /data-chapter-progress/);
  assert.ok(!code.includes('className="block truncate">{chapter.title}'), 'names wrap instead of "…"');
});

test('skipped chapters are not read: only what was really reached counts (user, 2026-12-22)', () => {
  // the reader opens chapter c straight away and reads half of it
  let rec = recordRead({}, 'bk', 'c', shareInChapter(book, 'c', 87.5)!, 10);
  const shares = readShares(rec, 'bk', book);
  assert.deepEqual(shares, { a: 0, b: 0, c: 0.5 });
  assert.equal(listSummary(book, shares), '0 of 3 chapters read · about 30 min to the end');
  // reading further keeps the furthest point; going back does not lower it
  rec = recordRead(rec, 'bk', 'c', 1, 20);
  assert.equal(recordRead(rec, 'bk', 'c', 0.2, 30), rec);
  assert.deepEqual(readShares(rec, 'bk', book), { a: 0, b: 0, c: 1 });
});

test('where a spot is inside its own chapter', () => {
  assert.equal(shareInChapter(book, 'b', 50), 0.5);
  assert.equal(shareInChapter(book, 'a', 25), 1);
  assert.equal(shareInChapter(book, 'b', 10), 0);
  assert.equal(shareInChapter(book, 'notes', 100), null);
});

test('Read again starts the record over', () => {
  const rec = recordRead({}, 'bk', 'a', 1, 100);
  assert.deepEqual(readShares(rec, 'bk', book, 150), { a: 0, b: 0, c: 0 });
  assert.deepEqual(readShares(rec, 'bk', book, 50), { a: 1, b: 0, c: 0 });
});

test('a damaged saved record is ignored', () => {
  assert.deepEqual(parseChapterRead('nonsense'), {});
  assert.deepEqual(parseChapterRead('{"bk":{"a":{"share":"x","at":1},"b":{"share":0.4,"at":2}}}'), { bk: { b: { share: 0.4, at: 2 } } });
});

test('chapter list minutes use the measured voice speed and follow the listening speed', () => {
  const ch = { id: 'x', kind: 'chapter', word_count: 3500 }; // 3,500 words at 175 a minute = 20 min
  assert.equal(rowNote(ch, 0), '20 min');
  assert.equal(rowNote(ch, 0, 2), '10 min');
  assert.equal(listSummary([ch], {}, 2), '0 of 1 chapter read · about 10 min to the end');
});

test('the list line shows the time from here to the end, the same as the listening bar (user picked A, 2026-12-22)', () => {
  const ch = { id: 'x', kind: 'chapter', word_count: 3500 };
  assert.equal(listSummary([ch], {}, 1, 128), '0 of 1 chapter read · about 2 h 8 min to the end');
});

import { chapterMatches } from '../src/lib/tocProgress.ts';

test('chapter search: names, the shown label, and numbers (user, 2026-12-22)', () => {
  const ch8 = { title: 'Chapter 8: Discovering Our Different Emotional Needs', chapter_number: 8 };
  const ch10 = { title: 'Chapter 10: Scoring Points', chapter_number: 10 };
  const portrait = { title: 'Chapter I', chapter_number: 2 };
  assert.ok(chapterMatches(ch8, 'emotional'));
  assert.ok(chapterMatches(ch8, '  EMOTIONAL   needs '));
  assert.ok(chapterMatches(ch8, '8'));
  assert.ok(chapterMatches(ch8, 'chapter 8'));
  assert.ok(!chapterMatches(ch10, '1'), 'a number alone is that chapter, not every title with the digit');
  assert.ok(!chapterMatches(ch10, 'chapter 1'));
  assert.ok(chapterMatches(portrait, '2'), 'the number on the label finds it');
  assert.ok(chapterMatches(portrait, 'chapter 2'));
  assert.ok(chapterMatches(portrait, 'chapter i'));
  assert.ok(chapterMatches({ title: 'Contents' }, 'cont'));
  assert.ok(chapterMatches(ch8, ''));
  assert.ok(!chapterMatches(ch8, 'zzz'));
});

test('while searching, "Also in this book" shows only when one of its sections matches', () => {
  const code = readFileSync(new URL('../src/components/ReaderTocDrawer.tsx', import.meta.url), 'utf8');
  assert.match(code, /\(query\.trim\(\) \? shownOthers\.length > 0 : others\.length > 0\) &&/);
});
