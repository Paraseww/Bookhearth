import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  COVER_COLORS, coverColor, chapterPosition, parseLastChapters, recordChapter,
  shelfNote, resumeChapterId, coverText, latestEntry, COVER_TEXT, COVER_GOLD, coverOrnament, titleFontSize, estimateTitleLines,
  shelfColors, coverTitleBox, titleFits, TITLE_LINE_HEIGHT, TITLE_MIN_PX, bookSize, booksPerLedge, ledgeCapacity, hoverShift, displayTitle, chunkShelf, showOrnament,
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

test('bookSize: one size per screen width', () => {
  assert.deepEqual(bookSize(1280), { w: 148, h: 210 });
  assert.deepEqual(bookSize(800), { w: 132, h: 188 });
  assert.deepEqual(bookSize(375), { w: 112, h: 160 });
  for (const v of [375, 800, 1280]) {
    const { w, h } = bookSize(v);
    assert.ok(Math.abs(w / h - 0.7) < 0.02, `${w}x${h}`);
  }
});

test('booksPerLedge packs books a step of 0.62 x width apart', () => {
  assert.equal(booksPerLedge(1000, 148), 10);
  assert.equal(booksPerLedge(100, 148), 1);
});

test('ledgeCapacity keeps room for the hover shift so the last item never moves past the ledge', () => {
  // 1000 - 44 = 956 -> floor((956-148)/92)+1 = 9
  assert.equal(hoverShift(148), 44);
  assert.equal(ledgeCapacity(1000, 148), 956);
  assert.equal(booksPerLedge(ledgeCapacity(1000, 148), 148), 9);
  for (const inner of [300, 640, 912, 1200]) {
    for (const w of [112, 132, 148]) {
      const n = booksPerLedge(ledgeCapacity(inner, w), w);
      if (n > 1) assert.ok((n - 1) * Math.round(0.62 * w) + w + hoverShift(w) <= inner, `${inner}/${w}`);
    }
  }
  assert.equal(ledgeCapacity(10, 148), 0);
});

test('displayTitle drops bracketed site tags and keeps real brackets', () => {
  assert.equal(displayTitle('The 48 Laws Of Power ( Pdfdrive.Com )'), 'The 48 Laws Of Power');
  assert.equal(displayTitle('Deep Work [z-lib.org]'), 'Deep Work');
  assert.equal(displayTitle('Notes (2nd edition)'), 'Notes (2nd edition)');
  assert.equal(displayTitle('(pdfdrive.com)'), '(pdfdrive.com)');
  assert.equal(displayTitle('Atomic (www.anything.com) Habits'), 'Atomic Habits');
  assert.equal(displayTitle('  Two   spaces  '), 'Two spaces');
  assert.equal(displayTitle('Python (3.12)'), 'Python (3.12)');
  assert.equal(displayTitle('Guide (v2.0)'), 'Guide (v2.0)');
  assert.equal(displayTitle('Notes [1.2]'), 'Notes [1.2]');
  assert.equal(displayTitle('Title (pdfdrive.com).'), 'Title.');
  assert.equal(displayTitle('Title [z-lib.org], Part 2'), 'Title, Part 2');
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


const SMALL = bookSize(375);

test('a 92-char title fits without the ornament at the smallest book size, using the shared geometry', () => {
  const title = 'Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex';
  assert.equal(title.length, 92);
  assert.equal(showOrnament(title), false);
  const box = coverTitleBox(SMALL.w, SMALL.h, title);
  let size = titleFontSize(title);
  while (size >= 7.5 && estimateTitleLines(title, size, box.width) * TITLE_LINE_HEIGHT * size > box.height) size -= 0.5;
  assert.ok(size >= 7.5, String(size));
});

test('an 85-char title keeps its ornament and still fits at 7px or more at 112x160', () => {
  const t85 = 'Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding Opposites';
  assert.ok(t85.length <= 85 && showOrnament(t85));
  assert.ok(titleFits(t85, SMALL.w, SMALL.h, TITLE_MIN_PX));
});

const TITLE_200 = ('Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex and Getting '
  + 'What You Want in Your Relationships, With Practical Advice for Every Couple Who Wants to Lasts!');

test('a 200-char title (the cap) fits at 7px or more at 112x160, without the ornament', () => {
  assert.equal(TITLE_200.length, 200);
  assert.equal(showOrnament(TITLE_200), false);
  assert.ok(titleFits(TITLE_200, SMALL.w, SMALL.h, TITLE_MIN_PX));
});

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

test('chunkShelf fills ledges of `perLedge` books in order', () => {
  const ids = ['a', 'b', 'c', 'd', 'e', 'f', 'g'];
  assert.deepEqual(chunkShelf(ids, 3), [['a', 'b', 'c'], ['d', 'e', 'f'], ['g']]);
  assert.deepEqual(chunkShelf(ids, 4), [['a', 'b', 'c', 'd'], ['e', 'f', 'g']]);
  assert.deepEqual(chunkShelf(['a', 'b'], 2), [['a', 'b']]);
  assert.deepEqual(chunkShelf([], 4), []);
});
