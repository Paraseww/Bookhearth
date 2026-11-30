import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  COVER_PALETTE, COVER_GOLD, COVER_TEXT, chapterPosition, parseLastChapters, recordChapter,
  shelfNote, continueLabel, resumeChapterId, coverText, latestEntry, titleFontSize, estimateTitleLines,
  shelfStyles, coverTitleBox, titleFits, TITLE_LINE_HEIGHT, TITLE_MIN_PX, bookSize, booksPerLedge, ledgeCapacity, hoverShift, displayTitle, displayAuthor, authorPending, chunkShelf, showOrnament, rescueSteps, applyRescue,
} from '../src/lib/shelf.ts';
import { contrastRatio } from '../src/lib/theme.ts';

const chapters = [
  { id: 'f', kind: 'front' },
  { id: 'c1', kind: 'chapter' },
  { id: 'c2' },
  { id: 'b', kind: 'back' },
];

const DARK = [
  ['red wine', '#5B1A2A'], ['oxblood', '#6E1A24'], ['burgundy', '#4E1424'], ['garnet', '#721C30'],
  ['claret', '#641E3A'], ['plum', '#4E1F3D'], ['aubergine', '#3E2A4F'], ['deep violet', '#34224F'],
  ['midnight', '#1B2547'], ['navy', '#1E2E5A'], ['sapphire', '#1E3A6A'], ['petrol', '#1F3F52'],
  ['deep teal', '#17423F'], ['peacock', '#164A4E'], ['bottle green', '#1F3B2C'], ['forest', '#1E3A24'],
  ['pine', '#183A30'], ['dark olive', '#39401F'], ['moss', '#2F4426'], ['chocolate', '#4A2C1A'],
  ['walnut', '#5A3520'], ['rust', '#6A2C18'], ['charcoal', '#2B2B30'], ['slate', '#2C3A48'],
] as const;

test('the cover palette has the 24 dark colours, in order, all with gold lettering', () => {
  assert.deepEqual(COVER_PALETTE.map((c) => [c.name, c.bg]), DARK.map(([n, c]) => [n, c]));
  assert.ok(COVER_PALETTE.every((c) => c.text === COVER_TEXT));
  assert.equal(COVER_TEXT, '#EED08A');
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

test('the gold lettering is readable on every cover (4.5:1)', () => {
  for (const c of COVER_PALETTE) {
    const r = contrastRatio(c.text, c.bg);
    assert.ok(r >= 4.5, `${c.name} ${c.text} on ${c.bg} -> ${r.toFixed(2)}`);
  }
});

const SMALL = bookSize(375);

test('a 92-char title drops the fleurons and fits at the smallest book size, using the shared geometry', () => {
  const title = 'Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex';
  assert.equal(title.length, 92);
  assert.equal(showOrnament(title), false);
  const box = coverTitleBox(SMALL.w, SMALL.h, title);
  let size = titleFontSize(title);
  while (size >= 7.5 && estimateTitleLines(title, size, box.width) * TITLE_LINE_HEIGHT * size > box.height) size -= 0.5;
  assert.ok(size >= 7.5, String(size));
});

test('an 85-char title keeps both fleurons and still fits at 7px or more at 112x160', () => {
  const t85 = 'Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding Opposites';
  assert.ok(t85.length <= 85 && showOrnament(t85));
  assert.ok(titleFits(t85, SMALL.w, SMALL.h, TITLE_MIN_PX));
  // The fleurons take room: the same title gets a taller box once they are dropped.
  const long = `${t85} and more`;
  assert.ok(coverTitleBox(SMALL.w, SMALL.h, long).height > coverTitleBox(SMALL.w, SMALL.h, t85).height);
});

const TITLE_200 = ('Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex and Getting '
  + 'What You Want in Your Relationships, With Practical Advice for Every Couple Who Wants to Lasts!');

test('a 200-char title (the cap) fits at 7px or more at 112x160, and needs the shrink to do so', () => {
  assert.equal(TITLE_200.length, 200);
  assert.equal(showOrnament(TITLE_200), false);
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

/** Relative luminance of a hex colour (WCAG); every cover colour stays at or below DARK_MAX. */
function luminance(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
const DARK_MAX = 0.06;

test('every palette colour is dark', () => {
  for (const c of COVER_PALETTE) assert.ok(luminance(c.bg) <= DARK_MAX, `${c.name} ${c.bg}`);
});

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

test('shelfStyles: past the palette, extra colours are made; still unique, dark and readable', () => {
  const ids = randomIds(80, 3);
  const styles = shelfStyles(ids);
  assert.equal(new Set(styles.map((s) => s.bg.toLowerCase())).size, 80);
  for (const s of styles) {
    assert.match(s.bg, /^#[0-9A-Fa-f]{6}$/);
    assert.ok(luminance(s.bg) <= DARK_MAX, s.bg);
    assert.ok(contrastRatio(s.text, s.bg) >= 4.5, s.bg);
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

test('an all-caps 200-char title does not fit by the estimate at 7px, which is what the runtime fallback is for', () => {
  assert.ok(!titleFits(TITLE_200.toUpperCase(), SMALL.w, SMALL.h, TITLE_MIN_PX));
});

test('rescue steps: the fleurons go first (when shown), then the floor drops below 7px', () => {
  assert.deepEqual(rescueSteps('A short title'), ['ornament', 'tiny']);
  assert.deepEqual(rescueSteps('x '.repeat(60).trim()), ['tiny']);
});

test('applyRescue gives the fleurons and floor after n steps', () => {
  const short = 'A short title';
  assert.deepEqual(applyRescue(short, 0), { ornament: true, minPx: 7 });
  assert.deepEqual(applyRescue(short, 1), { ornament: false, minPx: 7 });
  assert.deepEqual(applyRescue(short, 2), { ornament: false, minPx: 5.5 });
  assert.deepEqual(applyRescue(short, 9), { ornament: false, minPx: 5.5 });
  assert.deepEqual(applyRescue('x '.repeat(60).trim(), 0), { ornament: false, minPx: 7 });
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
