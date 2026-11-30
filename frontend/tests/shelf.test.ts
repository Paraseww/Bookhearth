import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  COVER_PALETTE, COVER_DESIGNS, LABEL_PAPER, LABEL_INK, HALF_LEATHER_MAX_TITLE, HALF_LEATHER_MAX_AUTHOR, authorFits, chapterPosition, parseLastChapters, recordChapter,
  shelfNote, resumeChapterId, coverText, latestEntry, coverOrnament, titleFontSize, estimateTitleLines,
  shelfStyles, coverTitleBox, titleFits, TITLE_LINE_HEIGHT, TITLE_MIN_PX, bookSize, booksPerLedge, ledgeCapacity, hoverShift, displayTitle, displayAuthor, authorPending, chunkShelf, showOrnament, rescueSteps, applyRescue,
} from '../src/lib/shelf.ts';
import type { CoverDesign } from '../src/lib/shelf.ts';
import { contrastRatio } from '../src/lib/theme.ts';

const chapters = [
  { id: 'f', kind: 'front' },
  { id: 'c1', kind: 'chapter' },
  { id: 'c2' },
  { id: 'b', kind: 'back' },
];

test('the cover palette has the 12 chosen colours, in order', () => {
  assert.deepEqual(COVER_PALETTE.map((c) => c.bg), [
    '#7A2634', '#2C6464', '#D8C49A', '#C08A22', '#2F4A6A', '#557043',
    '#965441', '#6A5280', '#C98B8F', '#865D22', '#4F5B66', '#2F4A3C',
  ]);
  assert.deepEqual(COVER_PALETTE.map((c) => c.name), [
    'oxblood', 'teal', 'sand', 'mustard', 'navy', 'sage', 'terracotta', 'violet', 'rose', 'ochre', 'slate', 'forest',
  ]);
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

test('every cover text colour is readable on its cover (4.5:1), and the label too', () => {
  for (const c of COVER_PALETTE) {
    const r = contrastRatio(c.text, c.bg);
    assert.ok(r >= 4.5, `${c.name} ${c.text} on ${c.bg} -> ${r.toFixed(2)}`);
  }
  assert.ok(contrastRatio(LABEL_INK, LABEL_PAPER) >= 4.5);
  assert.equal(LABEL_PAPER, '#F3E6C8');
  assert.equal(LABEL_INK, '#3A2E24');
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
  const box = coverTitleBox(SMALL.w, SMALL.h, title, 'frame');
  let size = titleFontSize(title);
  while (size >= 7.5 && estimateTitleLines(title, size, box.width) * TITLE_LINE_HEIGHT * size > box.height) size -= 0.5;
  assert.ok(size >= 7.5, String(size));
});

test('an 85-char title keeps its ornament and still fits at 7px or more at 112x160', () => {
  const t85 = 'Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding Opposites';
  assert.ok(t85.length <= 85 && showOrnament(t85));
  for (const d of ['frame', 'corners'] as const) assert.ok(titleFits(t85, SMALL.w, SMALL.h, d, TITLE_MIN_PX), d);
});

const TITLE_200 = ('Men Are from Mars, Women Are from Venus: The Classic Guide to Understanding the Opposite Sex and Getting '
  + 'What You Want in Your Relationships, With Practical Advice for Every Couple Who Wants to Lasts!');

test('a 200-char title (the cap) fits at 7px or more at 112x160 in every design but half-leather', () => {
  assert.equal(TITLE_200.length, 200);
  assert.equal(showOrnament(TITLE_200), false);
  for (const d of COVER_DESIGNS) {
    if (d === 'halfLeather') continue;
    assert.ok(titleFits(TITLE_200, SMALL.w, SMALL.h, d, TITLE_MIN_PX), d);
  }
  assert.equal(COVER_DESIGNS.length, 5);
});

/** The longest prefix of TITLE_200, cut at a word end, that is at most n chars. */
function prefix(n: number): string {
  const cut = TITLE_200.slice(0, n + 1);
  return cut.length <= n ? cut : cut.slice(0, cut.lastIndexOf(' ')).trimEnd();
}

test('half-leather: titles up to HALF_LEATHER_MAX_TITLE (100) fit at 7px at 112x160, with room to spare', () => {
  assert.equal(HALF_LEATHER_MAX_TITLE, 100);
  const ok = prefix(HALF_LEATHER_MAX_TITLE);
  assert.ok(ok.length > 90 && ok.length <= HALF_LEATHER_MAX_TITLE);
  assert.ok(titleFits(ok, SMALL.w, SMALL.h, 'halfLeather', TITLE_MIN_PX), `${ok.length}`);
  assert.ok(titleFits('x'.repeat(HALF_LEATHER_MAX_TITLE), SMALL.w, SMALL.h, 'halfLeather', TITLE_MIN_PX));
  // Headroom: the limit is well under what the estimate allows, and the full 200-char title does not fit.
  assert.ok(titleFits(prefix(HALF_LEATHER_MAX_TITLE + 15), SMALL.w, SMALL.h, 'halfLeather', TITLE_MIN_PX));
  assert.ok(!titleFits(TITLE_200, SMALL.w, SMALL.h, 'halfLeather', TITLE_MIN_PX));
});

test('a 200-char title fits the label at 7px or more at 112x160', () => {
  assert.ok(titleFits(TITLE_200, SMALL.w, SMALL.h, 'label', TITLE_MIN_PX));
  // At 9px it would need more room than the label area has, so the measure-and-shrink really is what makes it fit.
  assert.ok(!titleFits(TITLE_200, SMALL.w, SMALL.h, 'label', 9));
});

test('half-leather authors: up to 20 chars on at most 2 lines; longer ones rule half-leather out', () => {
  assert.equal(HALF_LEATHER_MAX_AUTHOR, 20);
  assert.ok(authorFits('Robert Greene', SMALL.w, SMALL.h, 'halfLeather'));
  assert.ok(authorFits('Yuval Noah Harari', SMALL.w, SMALL.h, 'halfLeather'));
  assert.ok(!authorFits('Dr. John Gray and Barbara Gray', SMALL.w, SMALL.h, 'halfLeather'));
  assert.ok(authorFits('Dr. John Gray and Barbara Gray', SMALL.w, SMALL.h, 'frame'));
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

const titlesFor = (ids: string[]) => ids.map((_, i) => `Book ${i}`);

test('shelfStyles gives the two colliding books different colours and different designs', () => {
  const ids = ['7319b8d884ed8aec', '5add68d1d96b9819'];
  const [a, b] = shelfStyles(ids, ['The 48 Laws of Power', 'Men Are from Mars, Women Are from Venus']);
  assert.notEqual(a.bg, b.bg);
  assert.notEqual(a.design, b.design);
  for (const s of [a, b]) {
    const entry = COVER_PALETTE.find((c) => c.bg === s.bg);
    assert.ok(entry && entry.text === s.text);
  }
});

test('shelfStyles: neighbours never share a colour or a design; deterministic; all designs and many colours appear', () => {
  const ids = randomIds(60, 7);
  const titles = titlesFor(ids);
  const styles = shelfStyles(ids, titles);
  assert.equal(styles.length, 60);
  for (let i = 1; i < styles.length; i++) {
    assert.notEqual(styles[i].bg, styles[i - 1].bg, `colour at ${i}`);
    assert.notEqual(styles[i].design, styles[i - 1].design, `design at ${i}`);
  }
  assert.deepEqual(shelfStyles(ids, titles), styles);
  assert.deepEqual(new Set(styles.map((s) => s.design)), new Set<CoverDesign>(COVER_DESIGNS));
  assert.ok(new Set(styles.map((s) => s.bg)).size >= 10);
  assert.deepEqual(shelfStyles([], []), []);
});

test('half-leather is never chosen for a title over HALF_LEATHER_MAX_TITLE', () => {
  const ids = randomIds(200, 3);
  const long = 'x '.repeat(HALF_LEATHER_MAX_TITLE).slice(0, HALF_LEATHER_MAX_TITLE + 1);
  assert.equal(long.length, HALF_LEATHER_MAX_TITLE + 1);
  const styles = shelfStyles(ids, ids.map(() => long));
  assert.ok(styles.every((s) => s.design !== 'halfLeather'));
  for (let i = 1; i < styles.length; i++) assert.notEqual(styles[i].design, styles[i - 1].design, `design at ${i}`);
  // A long author rules it out too.
  const longAuthor = shelfStyles(ids, titlesFor(ids), ids.map(() => 'Dr. John Gray and Barbara Gray'));
  assert.ok(longAuthor.every((s) => s.design !== 'halfLeather'));
  // With short titles it does appear.
  assert.ok(shelfStyles(ids, titlesFor(ids)).some((s) => s.design === 'halfLeather'));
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

test('an all-caps title never gets half-leather unless it really fits there', () => {
  const ids = randomIds(300, 11);
  const caps = 'THE QUICK BROWN FOX JUMPS OVER THE LAZY DOG AND THEN KEEPS RUNNING THROUGH THE FIELD UNTIL NIGHT FALLS ON IT'.slice(0, 100);
  assert.equal(caps.length, 100);
  assert.ok(!titleFits(caps, SMALL.w, SMALL.h, 'halfLeather', TITLE_MIN_PX));
  assert.ok(shelfStyles(ids, ids.map(() => caps)).every((s) => s.design !== 'halfLeather'));
});

test('an all-caps 200-char title does not fit by the estimate at 7px, which is what the runtime fallback is for', () => {
  const caps = TITLE_200.toUpperCase();
  assert.ok(!titleFits(caps, SMALL.w, SMALL.h, 'frame', TITLE_MIN_PX));
});

test('rescue steps: ornament first, then the frame box for halfLeather/label/band, then below-the-floor', () => {
  const short = 'A short title';
  const long = 'x '.repeat(60).trim();
  assert.deepEqual(rescueSteps('frame', short), ['ornament', 'tiny']);
  assert.deepEqual(rescueSteps('corners', long), ['tiny']);
  assert.deepEqual(rescueSteps('label', short), ['frame', 'ornament', 'tiny']);
  assert.deepEqual(rescueSteps('band', long), ['frame', 'tiny']);
  assert.deepEqual(rescueSteps('halfLeather', long), ['frame', 'tiny']);
});

test('applyRescue gives the design, ornament and floor after n steps', () => {
  const short = 'A short title';
  assert.deepEqual(applyRescue('frame', short, 0), { design: 'frame', ornament: true, minPx: 7 });
  assert.deepEqual(applyRescue('frame', short, 1), { design: 'frame', ornament: false, minPx: 7 });
  assert.deepEqual(applyRescue('frame', short, 2), { design: 'frame', ornament: false, minPx: 5.5 });
  assert.deepEqual(applyRescue('label', short, 0), { design: 'label', ornament: false, minPx: 7 });
  assert.deepEqual(applyRescue('label', short, 1), { design: 'frame', ornament: true, minPx: 7 });
  assert.deepEqual(applyRescue('label', short, 2), { design: 'frame', ornament: false, minPx: 7 });
  assert.deepEqual(applyRescue('band', short, 3), { design: 'frame', ornament: false, minPx: 5.5 });
  // Past the last step nothing changes further.
  assert.deepEqual(applyRescue('band', short, 9), { design: 'frame', ornament: false, minPx: 5.5 });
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
