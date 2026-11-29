import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  COVER_COLORS, coverColor, chapterPosition, parseLastChapters, recordChapter,
  shelfNote, resumeChapterId, coverText, latestEntry, COVER_TEXT, COVER_GOLD, coverOrnament, titleFontSize, columnsFor, estimateTitleLines,
} from '../src/lib/shelf.ts';
import { contrastRatio } from '../src/lib/theme.ts';

const chapters = [
  { id: 'f', kind: 'front' },
  { id: 'c1', kind: 'chapter' },
  { id: 'c2' },
  { id: 'b', kind: 'back' },
];

test('coverColor is stable, in the palette, and varies', () => {
  const ids = Array.from({ length: 20 }, (_, i) => `book${i}abc`);
  for (const id of ids) {
    assert.equal(coverColor(id), coverColor(id));
    assert.ok(COVER_COLORS.includes(coverColor(id)));
  }
  assert.ok(new Set(ids.map(coverColor)).size > 1);
  assert.deepEqual([...COVER_COLORS], ['#6B2E22', '#2E3E46', '#56603A', '#8A5A1E', '#4A3A5C', '#5C3B2A', '#2F4A3C']);
});

test('chapterPosition counts only chapters', () => {
  assert.deepEqual(chapterPosition(chapters, 'c2'), { n: 2, m: 2 });
  assert.equal(chapterPosition(chapters, 'f'), null);
  assert.equal(chapterPosition(chapters, 'b'), null);
  assert.equal(chapterPosition(chapters, 'zzz'), null);
});

test('recordChapter and shelfNote', () => {
  let all = recordChapter({}, 'bk', chapters, 'c2', 5);
  assert.equal(shelfNote(all.bk), 'Chapter 2 of 2');
  assert.equal(all.bk.at, 5);
  const next = recordChapter(all, 'bk', chapters, 'b', 9);
  assert.notEqual(next, all);
  assert.equal(all.bk.chapter_id, 'c2');
  assert.equal(shelfNote(next.bk), 'Chapter 2 of 2');
  assert.equal(next.bk.chapter_id, 'b');
  assert.equal(next.bk.at, 9);
  assert.equal(shelfNote(undefined), 'New');
  assert.equal(shelfNote(recordChapter({}, 'x', chapters, 'f', 1).x), 'New');
});

test('parseLastChapters tolerates garbage', () => {
  assert.deepEqual(parseLastChapters('[1,2]'), {});
  assert.deepEqual(parseLastChapters('x'), {});
  assert.deepEqual(parseLastChapters(null), {});
  const all = recordChapter({}, 'bk', chapters, 'c1', 1);
  assert.deepEqual(parseLastChapters(JSON.stringify(all)), all);
});

test('resumeChapterId', () => {
  const e = { chapter_id: 'c1', n: 1, m: 2, at: 1 };
  assert.equal(resumeChapterId(e, chapters), 'c1');
  assert.equal(resumeChapterId({ ...e, chapter_id: 'gone' }, chapters), 'c1');
  assert.equal(resumeChapterId(undefined, chapters), 'c1');
  assert.equal(resumeChapterId(e, []), null);
  // No chapters at all (only front/back matter): fall back to the first entry.
  const matter = [{ id: 'f', kind: 'front' }, { id: 'b', kind: 'back' }];
  assert.equal(resumeChapterId(undefined, matter), 'f');
});

test('coverText keeps the full title, caps absurd input and clamps the author', () => {
  const long = 'word '.repeat(30).trim();
  assert.equal(coverText(long, 'Me').title, long);
  assert.ok(!coverText(long, 'Me').title.includes('…'));
  const t = coverText('x'.repeat(250), 'y'.repeat(50));
  assert.equal(t.title.length, 200);
  assert.ok(t.author.length <= 40 && t.author.endsWith('…'));
  assert.deepEqual(coverText('Short', 'Me'), { title: 'Short', author: 'Me' });
});

test('titleFontSize steps down with title length', () => {
  assert.equal(titleFontSize('Deep Work'), 12);
  assert.equal(titleFontSize('x'.repeat(55)), 10.5);
  assert.equal(titleFontSize('x'.repeat(80)), 9.5);
  assert.equal(titleFontSize('x'.repeat(120)), 8.5);
});

test('columnsFor: 4 wide, 3 medium, 2 narrow', () => {
  assert.equal(columnsFor(1280), 4);
  assert.equal(columnsFor(800), 3);
  assert.equal(columnsFor(375), 2);
});

test('latestEntry', () => {
  const all = {
    a: { chapter_id: 'x', n: 1, m: 2, at: 10 },
    b: { chapter_id: 'x', n: 1, m: 2, at: 30 },
    c: { chapter_id: 'x', n: 1, m: 2, at: 20 },
  };
  assert.equal(latestEntry(all, ['a', 'c']), 'c');
  assert.equal(latestEntry(all, ['a', 'b', 'c']), 'b');
  assert.equal(latestEntry(all, ['zz']), null);
});

test('shelfNote shows New for impossible positions', () => {
  const at = 1;
  for (const [n, m] of [[7, 5], [0, 2], [1.5, 3], [2, 2.5], [-1, 3]] as const) {
    assert.equal(shelfNote({ chapter_id: 'x', n, m, at }), 'New');
  }
  assert.equal(shelfNote({ chapter_id: 'x', n: 2, m: 5, at }), 'Chapter 2 of 5');
});

test('cover text is readable on every cover colour (4.5:1)', () => {
  for (const c of COVER_COLORS) {
    assert.ok(contrastRatio(COVER_TEXT, c) >= 4.5, `${c} -> ${contrastRatio(COVER_TEXT, c).toFixed(2)}`);
  }
});

test('cover gold and text colours', () => {
  assert.equal(COVER_GOLD, '#C9A253');
});

test('coverOrnament is stable and varies', () => {
  const ids = Array.from({ length: 30 }, (_, i) => `orn${i}zz`);
  for (const id of ids) {
    assert.equal(coverOrnament(id), coverOrnament(id));
    assert.ok(['rule', 'circle', 'diamond'].includes(coverOrnament(id)));
  }
  assert.ok(new Set(ids.map(coverOrnament)).size >= 2);
});


test('a 92-char title fits the title box at some size of 7.5px or more', () => {
  const title = 'Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex';
  assert.equal(title.length, 92);
  let size = titleFontSize(title);
  while (size >= 7.5 && estimateTitleLines(title, size, 67) * 1.15 * size > 81) size -= 0.5;
  assert.ok(size >= 7.5, String(size));
});
