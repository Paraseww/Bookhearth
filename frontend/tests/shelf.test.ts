import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  COVER_COLORS, coverColor, chapterPosition, parseLastChapters, recordChapter,
  shelfNote, resumeChapterId, coverText, latestEntry, COVER_TEXT, COVER_GOLD, coverOrnament, titleFontSize, columnsFor, estimateTitleLines,
  shelfColors, bookPose, arrangePlank, arrangeShelf, leanFor, WOOD, WOOD_LIGHT, WOOD_GRAIN,
  fitsSpine, titleBoxWidth, coverTitleBox, titleFits, TITLE_LINE_HEIGHT, TITLE_MIN_PX,
  POSE_MIN_W, POSE_MIN_H, POSE_MAX_W, POSE_MAX_H, LYING_EXTRA, LYING_TITLE_MAX,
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


test('a 92-char title fits the smallest cover at 7.5px or more (shared geometry)', () => {
  const title = 'Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex';
  assert.equal(title.length, 92);
  const box = coverTitleBox(POSE_MIN_W, POSE_MIN_H, title);
  let size = titleFontSize(title);
  while (size >= 7.5 && estimateTitleLines(title, size, box.width) * TITLE_LINE_HEIGHT * size > box.height) size -= 0.5;
  assert.ok(size >= 7.5, String(size));
});

const TITLE_200 = ('Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex and Getting '
  + 'What You Want in Your Relationships, With Practical Advice for Every Couple Who Wants to Lasts!');

test('a 200-char title (the cap) fits its cover at 7px or more', () => {
  assert.equal(TITLE_200.length, 200);
  // The largest pose holds it...
  assert.ok(titleFits(TITLE_200, POSE_MAX_W, POSE_MAX_H, TITLE_MIN_PX));
  // ...and every book with such a title gets a pose whose title box holds it.
  for (const id of randomIds(50, 13)) {
    const p = bookPose(id, TITLE_200);
    assert.ok(titleFits(TITLE_200, p.width, p.height, TITLE_MIN_PX), `${p.width}x${p.height}`);
  }
});


// ---- Task 10: a lived-in shelf ----

function randomIds(n: number, seed: number): string[] {
  let x = seed;
  return Array.from({ length: n }, () => {
    let id = '';
    for (let i = 0; i < 16; i++) {
      x = (Math.imul(x, 1103515245) + 12345) >>> 0;
      id += (x >>> 16 & 15).toString(16);
    }
    return id;
  });
}

test('shelfColors gives the two colliding books different colours', () => {
  assert.equal(coverColor('7319b8d884ed8aec'), coverColor('5add68d1d96b9819'));
  const [a, b] = shelfColors(['7319b8d884ed8aec', '5add68d1d96b9819']);
  assert.notEqual(a, b);
  assert.ok(COVER_COLORS.includes(a) && COVER_COLORS.includes(b));
});

test('shelfColors never repeats a colour next to itself and is deterministic', () => {
  const ids = randomIds(40, 7);
  const colors = shelfColors(ids);
  assert.equal(colors.length, 40);
  for (let i = 1; i < colors.length; i++) assert.notEqual(colors[i], colors[i - 1], `at ${i}`);
  assert.deepEqual(shelfColors(ids), colors);
  assert.equal(colors[0], coverColor(ids[0]));
  assert.deepEqual(shelfColors([]), []);
});

test('bookPose is deterministic and within its ranges', () => {
  for (const id of randomIds(200, 3)) {
    const p = bookPose(id, 'Short title');
    assert.deepEqual(bookPose(id, 'Short title'), p);
    assert.ok(p.width >= 104 && p.width <= 116, `width ${p.width}`);
    assert.ok(p.height >= 150 && p.height <= 164, `height ${p.height}`);
    assert.ok(p.height / p.width >= 1.2 && p.height / p.width <= 1.7, `shape ${p.width}x${p.height}`);
    assert.ok(p.turn >= -34 && p.turn <= -18, `turn ${p.turn}`);
    assert.ok(p.lean === 0 || p.lean === -8, `lean ${p.lean}`);
  }
});

test('a title over 30 characters never lies down', () => {
  const long = 'A Title That Is Longer Than Thirty';
  assert.ok(long.length > 30);
  for (const id of randomIds(100, 11)) assert.equal(bookPose(id, long).lying, false);
});

test('spine titles: 20 chars fit the shortest spine, 30 chars never lie', () => {
  const shortest = POSE_MIN_W + LYING_EXTRA;
  assert.equal(LYING_TITLE_MAX, 20);
  assert.ok(fitsSpine('A Twenty Char Title!', shortest), `box ${titleBoxWidth(shortest)}`);
  assert.equal('A Twenty Char Title!'.length, 20);
  const t30 = 'Thirty Characters Of Title Ok!';
  assert.equal(t30.length, 30);
  assert.equal(fitsSpine(t30, shortest), false);
  for (const id of randomIds(100, 17)) assert.equal(bookPose(id, t30).lying, false);
  const t21 = 'Twenty One Characters';
  for (const id of randomIds(100, 19)) assert.equal(bookPose(id, t21).lying, false);
});

test('across 60 short-titled books some lie and some lean', () => {
  const poses = randomIds(60, 5).map((id) => bookPose(id, 'Deep Work'));
  const lying = poses.filter((p) => p.lying).length;
  const leaning = poses.filter((p) => p.lean !== 0).length;
  assert.ok(lying > 0 && lying < 30, `lying ${lying}`);
  assert.ok(leaning > 0 && leaning < 30, `leaning ${leaning}`);
});

test('arrangePlank merges consecutive lying books into stacks of at most 3', () => {
  const ids = ['a', 'b', 'c', 'd', 'e', 'f', 'g'];
  const lying = [false, true, true, true, true, false, true];
  assert.deepEqual(arrangePlank(ids, lying), [
    { kind: 'stand', id: 'a' },
    { kind: 'stack', ids: ['b', 'c', 'd'] },
    { kind: 'stack', ids: ['e'] },
    { kind: 'stand', id: 'f' },
    { kind: 'stack', ids: ['g'] },
  ]);
});

test('arrangePlank stands the first book when every book would lie', () => {
  assert.deepEqual(arrangePlank(['a', 'b', 'c'], [true, true, true]), [
    { kind: 'stand', id: 'a' },
    { kind: 'stack', ids: ['b', 'c'] },
  ]);
  assert.deepEqual(arrangePlank(['a'], [true]), [{ kind: 'stand', id: 'a' }]);
  assert.deepEqual(arrangePlank([], []), []);
});

test('leanFor: never on the first slot or right after a stack', () => {
  assert.equal(leanFor(0, null, -8), 0);
  assert.equal(leanFor(2, 'stack', -8), 0);
  assert.equal(leanFor(1, 'stand', -8), -8);
  assert.equal(leanFor(1, 'stand', 0), 0);
});

test('arrangeShelf keeps order and fills planks with at most `columns` slots', () => {
  const ids = randomIds(50, 9);
  const lying = ids.map((id) => bookPose(id, 'Deep Work').lying);
  for (const columns of [2, 3, 4]) {
    const planks = arrangeShelf(ids, lying, columns);
    const flat = planks.flat().flatMap((s) => (s.kind === 'stand' ? [s.id] : s.ids));
    assert.deepEqual(flat, ids);
    for (const p of planks) {
      assert.ok(p.length >= 1 && p.length <= columns, `plank of ${p.length}`);
      assert.ok(p.some((s) => s.kind === 'stand'), 'every plank has a standing book');
    }
  }
  assert.deepEqual(arrangeShelf([], [], 4), []);
});

test('wood colours', () => {
  assert.deepEqual([WOOD, WOOD_LIGHT, WOOD_GRAIN], ['#B98A5A', '#D2AA7A', '#8E6339']);
});
