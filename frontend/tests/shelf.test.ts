import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  turnInset,
  COVER_PALETTE, COVER_GOLD, COVER_TEXT, chapterPosition, parseLastChapters, recordChapter,
  shelfNote, continueLabel, resumeChapterId, coverText, latestEntry, titleFontSize, estimateTitleLines,
  shelfStyles, coverTitleBox, titleFits, TITLE_LINE_HEIGHT, TITLE_MIN_PX, bookSize, ledgeRow, rowLength, turnReach, hoverShift, displayTitle, displayAuthor, authorPending, chunkShelf, rescueSteps, applyRescue,
  TITLE_RESCUE_MIN_PX, COVER_TITLE_BOX, ringBox, AUTHOR_PX, bookStep,
} from '../src/lib/shelf.ts';
import { contrastRatio } from '../src/lib/theme.ts';

const chapters = [
  { id: 'f', kind: 'front' },
  { id: 'c1', kind: 'chapter' },
  { id: 'c2' },
  { id: 'b', kind: 'back' },
];

const SOFT = [
  ['coral', '#CC7D78'], ['salmon', '#C7816B'], ['apricot', '#C1855C'], ['peach', '#BC884D'], ['honey', '#B28D43'], ['mustard', '#A79140'], ['olive', '#949739'], ['pistachio', '#7D9D3C'], ['leaf', '#58A43E'], ['mint', '#3FA658'], ['jade', '#3EA479'], ['sea green', '#3EA389'], ['teal', '#3DA197'], ['lagoon', '#409FAA'], ['sky', '#549BBE'], ['cornflower', '#6B96C7'], ['periwinkle', '#7C91CD'], ['iris', '#8C8CD3'], ['lavender', '#9D86D1'], ['orchid', '#B37ECE'], ['mauve', '#CA72CA'], ['pink', '#CB77AC'], ['rose', '#CC7A95'], ['raspberry', '#CD7B86'],
] as const;

test('the cover palette has the 24 soft colours, in order, all with white lettering', () => {
  assert.deepEqual(COVER_PALETTE.map((c) => [c.name, c.bg]), SOFT.map(([n, c]) => [n, c]));
  assert.ok(COVER_PALETTE.every((c) => c.text === COVER_TEXT));
  assert.equal(COVER_TEXT, '#FFFFFF');
  assert.equal(COVER_GOLD, '#D9B45E');
});

// A book with a Preface and an Introduction before Chapter 1 (like the user's quantum computing book).
const numbered = [
  { id: 'fm', kind: 'front', title: 'Front Matter' },
  { id: 'pre', kind: 'chapter', title: 'Preface' },
  { id: 'intro', kind: 'chapter', title: 'Introduction' },
  ...Array.from({ length: 14 }, (_, i) => ({ id: `c${i + 1}`, kind: 'chapter', chapter_number: i + 1, title: `Chapter ${i + 1}` })),
  { id: 'refs', kind: 'back', title: 'References' },
];

test('chapterPosition uses the book\'s own chapter numbers when it has them', () => {
  assert.deepEqual(chapterPosition(numbered, 'c11'), { n: 11, m: 14 });
  assert.equal(chapterPosition(numbered, 'pre'), null);
  assert.equal(chapterPosition(numbered, 'fm'), null);
});

test('opening Chapter 11 after a Preface and Introduction reads "Chapter 11 of 14"', () => {
  const all = recordChapter({}, 'b', numbered, 'c11', 5);
  assert.equal(shelfNote(all.b), 'Chapter 11 of 14');
  assert.equal(continueLabel(all.b), 'Chapter 11');
});

test('an unnumbered section (Preface) shows its own name; front and back matter keep the last chapter', () => {
  let all = recordChapter({}, 'b', numbered, 'pre', 1);
  assert.equal(shelfNote(all.b), 'Preface');
  assert.equal(continueLabel(all.b), 'Preface');
  all = recordChapter(all, 'b', numbered, 'c3', 2);
  all = recordChapter(all, 'b', numbered, 'refs', 3);
  assert.equal(shelfNote(all.b), 'Chapter 3 of 14');
  assert.equal(all.b.chapter_id, 'refs');
});

test('saved titles survive a reload; garbage titles are dropped', () => {
  const all = recordChapter({}, 'b', numbered, 'intro', 1);
  const back = parseLastChapters(JSON.stringify(all));
  assert.equal(shelfNote(back.b), 'Introduction');
  assert.equal(parseLastChapters(JSON.stringify({ b: { chapter_id: 'x', n: null, m: null, at: 1, title: 7 } })).b.title, null);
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
  assert.equal(titleFontSize('x'.repeat(15)), 17);
  assert.equal(titleFontSize('x'.repeat(35)), 14);
  assert.equal(titleFontSize('x'.repeat(55)), 12);
  assert.equal(titleFontSize('x'.repeat(80)), 10.5);
  assert.equal(titleFontSize('x'.repeat(120)), 9);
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

test('turnReach: a turned book shows its page edges at 0.958 of its width (measured)', () => {
  assert.equal(turnReach(148), 142);
  assert.equal(turnReach(132), 126);
  assert.equal(turnReach(112), 107);
});

test("ledgeRow: a full row ends with the last book's page edges at the ledge's right end", () => {
  // 944 + 11 - 142 = 813 of room for steps -> floor(813/92)+1 = 9 books, spread 813/8 apart
  assert.deepEqual(ledgeRow(944, 148), { perLedge: 9, fullStep: 813 / 8 });
  assert.equal(hoverShift(148), 44);
  for (const ledge of [300, 455, 640, 720, 912, 944, 1200]) {
    for (const w of [112, 132, 148]) {
      const { perLedge: n, fullStep } = ledgeRow(ledge, w);
      if (n < 2) continue;
      // The first book is pulled left by turnInset; the last one's edge lands on the ledge's end.
      const lastEdge = -turnInset(w) + (n - 1) * fullStep + turnReach(w);
      assert.ok(Math.abs(lastEdge - ledge) < 1e-9, `${ledge}/${w}: ${lastEdge}`);
      // Spreading only ever opens the books up, and one more packed book would not have fitted.
      assert.ok(fullStep >= bookStep(w), `${ledge}/${w}`);
      assert.ok(-turnInset(w) + n * bookStep(w) + turnReach(w) > ledge, `${ledge}/${w}`);
    }
  }
});

test('ledgeRow: a ledge too narrow for two books holds one, at the packed step', () => {
  assert.deepEqual(ledgeRow(100, 148), { perLedge: 1, fullStep: bookStep(148) });
  assert.deepEqual(ledgeRow(0, 112), { perLedge: 1, fullStep: bookStep(112) });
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

test('the white lettering is readable on every cover (3:1, large bold text)', () => {
  for (const c of COVER_PALETTE) {
    const r = contrastRatio(c.text, c.bg);
    assert.ok(r >= 3, `${c.name} ${c.text} on ${c.bg} -> ${r.toFixed(2)}`);
  }
});

const SMALL = bookSize(375);

test('the ring sits at the bottom-left, in the part the next book never covers, between the title and the author', () => {
  for (const vw of [375, 800, 1280]) {
    const { w, h } = bookSize(vw);
    const ring = ringBox(w, h);
    const box = coverTitleBox(w, h, true);
    const authorTop = h * (1 - COVER_TITLE_BOX.bottom) - AUTHOR_PX * (w / SMALL.w);
    assert.ok(h * COVER_TITLE_BOX.top + box.height <= ring.top, `title over ring at ${w}`);
    assert.ok(ring.top + ring.size <= authorTop, `ring over author at ${w}`);
    assert.ok(ring.left + ring.size <= bookStep(w), `ring under the next book at ${w}`);
    assert.equal(ring.left, Math.round(w * COVER_TITLE_BOX.left));
  }
});

test('a 40-char title fits at its titleFontSize on 112x160', () => {
  const t40 = 'Men Are from Mars, Women Are from Venus!';
  assert.equal(t40.length, 40);
  assert.ok(titleFits(t40, SMALL.w, SMALL.h, titleFontSize(t40)));
});

const TITLE_200 = ('Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex and Getting '
  + 'What You Want in Your Relationships, With Practical Advice for Every Couple Who Wants to Lasts!');

test('a 200-char title (shown in capitals) fits at 7px or more at 112x160, and needs the shrink to do so', () => {
  assert.equal(TITLE_200.length, 200);
  assert.ok(titleFits(TITLE_200, SMALL.w, SMALL.h, TITLE_MIN_PX));
  assert.ok(!titleFits(TITLE_200, SMALL.w, SMALL.h, 9));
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

test('shelfStyles gives the two colliding books different colours from the palette', () => {
  const [a, b] = shelfStyles(['7319b8d884ed8aec', '5add68d1d96b9819']);
  assert.notEqual(a.bg, b.bg);
  for (const s of [a, b]) assert.ok(COVER_PALETTE.some((c) => c.bg === s.bg && c.text === s.text));
});

test('shelfStyles: every book on the shelf has its own colour; deterministic', () => {
  const ids = randomIds(24, 7);
  const styles = shelfStyles(ids);
  assert.equal(new Set(styles.map((s) => s.bg)).size, 24);
  // With exactly as many books as palette colours, every palette colour is used once.
  assert.deepEqual(new Set(styles.map((s) => s.bg)), new Set(COVER_PALETTE.map((c) => c.bg)));
  assert.deepEqual(shelfStyles(ids), styles);
  assert.deepEqual(shelfStyles([]), []);
});

test('shelfStyles: past the palette, extra colours are made; still unique, warm like the palette, and readable', () => {
  const ids = randomIds(80, 3);
  const styles = shelfStyles(ids);
  assert.equal(new Set(styles.map((s) => s.bg.toLowerCase())).size, 80);
  for (const s of styles) {
    assert.match(s.bg, /^#[0-9A-Fa-f]{6}$/);
    assert.ok(contrastRatio(s.text, s.bg) >= 3, s.bg);
  }
});

test('shelfStyles: a new book (shelf is newest first) never changes the colours of the books already there', () => {
  const ids = randomIds(30, 5);
  const before = shelfStyles(ids);
  const after = shelfStyles(['ffff0000aaaa5555', ...ids]);
  assert.deepEqual(after.slice(1), before);
  assert.ok(!before.some((s) => s.bg === after[0].bg));
});

test('chunkShelf fills ledges of `perLedge` books in order', () => {
  const ids = ['a', 'b', 'c', 'd', 'e', 'f', 'g'];
  assert.deepEqual(chunkShelf(ids, 3), [['a', 'b', 'c'], ['d', 'e', 'f'], ['g']]);
  assert.deepEqual(chunkShelf(ids, 4), [['a', 'b', 'c', 'd'], ['e', 'f', 'g']]);
  assert.deepEqual(chunkShelf(['a', 'b'], 2), [['a', 'b']]);
  assert.deepEqual(chunkShelf([], 4), []);
});

test('estimateTitleLines counts capitals wider than lowercase', () => {
  const lower = 'aaaaaaaaaa aaaaaaaaaa aaaaaaaaaa';
  const upper = lower.toUpperCase();
  // 100px at 7px is 14.3em: two 10-letter lowercase words (5.4em each) share a line, two capital words (7em each) do not.
  assert.equal(estimateTitleLines(lower, 7, 100), 2);
  assert.equal(estimateTitleLines(upper, 7, 100), 3);
});

test('rescue: smaller floors first, breaking words only last', () => {
  assert.deepEqual(rescueSteps(), ['tiny', 'tinier', 'break']);
  assert.deepEqual(applyRescue(0), { minPx: TITLE_MIN_PX, breakWords: false });
  assert.deepEqual(applyRescue(1), { minPx: TITLE_RESCUE_MIN_PX, breakWords: false });
  assert.deepEqual(applyRescue(2), { minPx: 4.5, breakWords: false });
  assert.deepEqual(applyRescue(3), { minPx: 4.5, breakWords: true });
});

test('an all-caps 200-char title fits on the smallest started book once rescued', () => {
  const box = coverTitleBox(SMALL.w, SMALL.h, true);
  const { minPx } = applyRescue(rescueSteps().length);
  const caps = TITLE_200.toUpperCase();
  assert.ok(estimateTitleLines(caps, minPx, box.width) * TITLE_LINE_HEIGHT * minPx <= box.height);
});

test('displayTitle keeps real names with dots and strips only site endings', () => {
  assert.equal(displayTitle('Learning (Node.js)'), 'Learning (Node.js)');
  assert.equal(displayTitle('Web (ASP.NET)'), 'Web (ASP.NET)');
  assert.equal(displayTitle('Web (Asp.Net)'), 'Web');
  assert.equal(displayTitle('Guide (St.Louis)'), 'Guide (St.Louis)');
  assert.equal(displayTitle('Book (www.anything.xyz)'), 'Book');
  assert.equal(displayTitle('Book (www.whatever)'), 'Book');
  assert.equal(displayTitle('Book [library.me]'), 'Book');
  assert.equal(displayTitle('Book (Pdfdrive.Com)'), 'Book');
});

test('displayAuthor: the backend placeholder reads as "Author unknown"', () => {
  assert.equal(displayAuthor('John Gray, Ph.D.'), 'John Gray, Ph.D.');
  assert.equal(displayAuthor('Unknown'), 'Author unknown');
  assert.equal(displayAuthor('  '), 'Author unknown');
  assert.equal(displayAuthor(null), 'Author unknown');
});

test('authorPending: only books whose cover has not been read yet', () => {
  assert.equal(authorPending([{ author: 'Unknown' }]), true);
  assert.equal(authorPending([{ author: 'Unknown', details_checked: true }]), false);
  assert.equal(authorPending([{ author: 'Jane' }, {}]), true);
  assert.equal(authorPending([{ author: 'Jane' }]), false);
  assert.equal(authorPending([]), false);
});

test('a turned book shows its spine about 11px inside its box at full size, less on smaller books', () => {
  // Measured in the desktop window (rotateY(-38deg) under perspective 900): spine at +11.2px (148), +9.9 (132), +8.1 (112).
  assert.equal(turnInset(148), 11);
  assert.equal(turnInset(132), 10);
  assert.equal(turnInset(112), 8);
});

test('titleFits measures the title as written, not in capitals', () => {
  const t = 'the quiet little book of small hours and long evenings';
  const box = coverTitleBox(SMALL.w, SMALL.h);
  let px = 20;
  while (px > TITLE_MIN_PX && !titleFits(t, SMALL.w, SMALL.h, px)) px -= 0.5;
  // At the largest size the written title fits, its capitals need more lines than the box holds.
  assert.ok(titleFits(t, SMALL.w, SMALL.h, px));
  assert.ok(estimateTitleLines(t.toUpperCase(), px, box.width) * TITLE_LINE_HEIGHT * px > box.height);
});

test('rowLength: a ledge that is not full ends where its last item ends', () => {
  // A last book (148) pulled left by its turn (11), then the "+" (148) after a 14px gap.
  assert.equal(rowLength([{ width: 148, book: true }, { width: 148, book: false }], 11, 14), 148 - 11 + 14 + 148);
  // The "+" alone on a new ledge: no pull, no gap.
  assert.equal(rowLength([{ width: 148, book: false }], 11, 14), 148);
  // Packed books only: each shows its slot, the last one all of it.
  assert.equal(rowLength([{ width: 92, book: true }, { width: 148, book: true }], 11, 14), 92 + 148 - 11);
  assert.equal(rowLength([], 11, 14), 0);
});
