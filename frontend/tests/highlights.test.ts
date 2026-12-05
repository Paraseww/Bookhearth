import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  HIGHLIGHT_COLORS,
  addHighlight,
  chapterHighlights,
  newHighlightId,
  parseHighlight,
  placeHighlight,
  removeHighlight,
  selectionAnchor,
  updateHighlight,
  type Highlight,
} from '../src/lib/highlights.ts';
import { parseSpots } from '../src/lib/reading.ts';

const blocks = ['Men are from Mars.', 'They think, feel and react differently.', 'Women are from Venus.'];
const hl = (extra: Partial<Highlight> = {}): Highlight => ({
  id: 'hl-00000001', chapter_id: 'c1', from: { para: 1, off: 0 }, to: { para: 1, off: 11 },
  text: 'They think,', color: 'yellow', at: 10, ...extra,
});

test('four colours', () => {
  assert.deepEqual([...HIGHLIGHT_COLORS], ['yellow', 'green', 'blue', 'pink']);
  assert.match(newHighlightId(), /^[a-z0-9-]{8,40}$/);
  assert.notEqual(newHighlightId(), newHighlightId());
});

test('selection across blocks', () => {
  const a = selectionAnchor(blocks, { para: 0, off: 8 }, { para: 1, off: 4 });
  assert.deepEqual(a, { from: { para: 0, off: 8 }, to: { para: 1, off: 4 }, text: 'from Mars.\nThey' });
});

test('selection backwards and outside is ordered and clamped', () => {
  const a = selectionAnchor(blocks, { para: 9, off: 99 }, { para: 2, off: 10 });
  assert.deepEqual(a, { from: { para: 2, off: 10 }, to: { para: 2, off: 21 }, text: 'from Venus.' });
  const b = selectionAnchor(blocks, { para: 1, off: 5 }, { para: -3, off: -1 });
  assert.equal(b?.from.para, 0);
  assert.equal(b?.from.off, 0);
});

test('empty selection gives nothing; spaces at the ends are left out', () => {
  assert.equal(selectionAnchor(blocks, { para: 1, off: 4 }, { para: 1, off: 4 }), null);
  assert.equal(selectionAnchor(['a   b'], { para: 0, off: 1 }, { para: 0, off: 4 }), null);
  assert.deepEqual(selectionAnchor(blocks, { para: 1, off: 4 }, { para: 1, off: 12 })?.text, 'think,');
});

test('a long quote is cut at 1,000 characters but the place keeps its full length', () => {
  const long = ['x'.repeat(1500)];
  const a = selectionAnchor(long, { para: 0, off: 0 }, { para: 0, off: 1500 });
  assert.equal(a?.text.length, 1000);
  assert.deepEqual(a?.to, { para: 0, off: 1500 });
  assert.deepEqual(placeHighlight(long, hl({ from: a!.from, to: a!.to, text: a!.text })), { from: a!.from, to: a!.to });
});

test('anchor falls back to the quote, then gives up', () => {
  assert.deepEqual(placeHighlight(blocks, hl()), { from: { para: 1, off: 0 }, to: { para: 1, off: 11 } });
  const fixed = ['A new first line.', ...blocks];
  assert.deepEqual(placeHighlight(fixed, hl()), { from: { para: 2, off: 0 }, to: { para: 2, off: 11 } });
  assert.equal(placeHighlight(['Nothing like it.'], hl()), null);
});

test('chapter highlights in reading order, unplaced last', () => {
  const all = [
    hl({ id: 'hl-late-0001', from: { para: 2, off: 0 }, to: { para: 2, off: 5 }, text: 'Women' }),
    hl({ id: 'hl-gone-0001', text: 'not in the text' , from: { para: 0, off: 0 }, to: { para: 0, off: 3 } }),
    hl({ id: 'hl-early-001', from: { para: 0, off: 0 }, to: { para: 0, off: 3 }, text: 'Men' }),
    hl({ id: 'hl-other-001', chapter_id: 'c2' }),
  ];
  const out = chapterHighlights(all, 'c1', blocks);
  assert.deepEqual(out.map((x) => x.h.id), ['hl-early-001', 'hl-late-0001', 'hl-gone-0001']);
  assert.equal(out[2].at, null);
});

test('add, recolour, note, remove', () => {
  let s = addHighlight({}, 'b', hl());
  assert.equal(s.b.highlights?.length, 1);
  s = updateHighlight(s, 'b', 'hl-00000001', { color: 'blue', note: 'key idea' }, 50);
  assert.deepEqual([s.b.highlights![0].color, s.b.highlights![0].note, s.b.highlights![0].at], ['blue', 'key idea', 50]);
  s = updateHighlight(s, 'b', 'hl-00000001', { note: 'n'.repeat(5001) }, 60);
  assert.equal(s.b.highlights![0].note!.length, 5000);
  s = updateHighlight(s, 'b', 'hl-00000001', { note: '' }, 70);
  assert.equal(s.b.highlights![0].note, undefined);
  s = removeHighlight(s, 'b', 'hl-00000001', 80);
  assert.deepEqual(s.b.highlights, []);
  assert.deepEqual(s.b.hl_removed, [{ id: 'hl-00000001', at: 80 }]);
  assert.deepEqual(parseSpots(JSON.stringify(s)).b.hl_removed, [{ id: 'hl-00000001', at: 80 }]);
});

test('saved highlights and notes come back; bad ones are dropped; old data is unchanged', () => {
  const s = addHighlight({}, 'b', hl());
  const back = parseSpots(JSON.stringify({ b: { ...s.b, highlights: [...s.b.highlights!, { id: 'x', color: 'red' }] } }));
  assert.deepEqual(back.b.highlights, [hl()]);
  const old = parseSpots(JSON.stringify({ b: { best: 12 } }));
  assert.deepEqual(old, { b: { best: 12 } });
  assert.equal(parseHighlight({ ...hl(), color: 'purple' }), undefined);
});

test('highlight colours keep the page text readable in every theme, and the stylesheet uses them', async () => {
  const { HIGHLIGHT_FILLS } = await import('../src/lib/highlights.ts');
  const { PALETTES, contrastRatio } = await import('../src/lib/theme.ts');
  const fs = await import('node:fs');
  const css = fs.readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8');
  assert.deepEqual(HIGHLIGHT_FILLS.light, { yellow: '#F7E3A5', green: '#CFE3C2', blue: '#C9DDF2', pink: '#F2CFD8' });
  for (const theme of ['cream', 'sepia', 'dark'] as const) {
    const fills = theme === 'dark' ? HIGHLIGHT_FILLS.dark : HIGHLIGHT_FILLS.light;
    for (const c of HIGHLIGHT_COLORS) {
      assert.ok(contrastRatio(PALETTES[theme].ink, fills[c]) >= 4.5, `${theme} ${c}`);
      assert.ok(css.includes(`--hl-${c}: ${fills[c]}`), `css ${theme} ${c}`);
    }
  }
});

test('after a text fix a short quote is found again at its own place, not the first match', () => {
  // The third "However" was highlighted; a fix then added words before it in its own block.
  const h = hl({ from: { para: 2, off: 2 }, to: { para: 2, off: 9 }, text: 'However' });
  const fixed = ['x However.', 'y However.', 'A z However.'];
  assert.deepEqual(placeHighlight(fixed, h), { from: { para: 2, off: 4 }, to: { para: 2, off: 11 } });
});

test('a tap counts only inside the highlighted words', async () => {
  const { pointInRects } = await import('../src/lib/highlights.ts');
  const rects = [{ left: 10, right: 100, top: 20, bottom: 40 }, { left: 0, right: 50, top: 40, bottom: 60 }];
  assert.equal(pointInRects(rects, 50, 30), true);
  assert.equal(pointInRects(rects, 20, 55), true);
  assert.equal(pointInRects(rects, 120, 30), false);
  assert.equal(pointInRects(rects, 70, 55), false);
  assert.equal(pointInRects([], 1, 1), false);
});

test('the selection bar is only replaced when the selection really changed', async () => {
  const { sameSelectionBar } = await import('../src/lib/highlights.ts');
  const a = { from: { para: 1, off: 2 }, to: { para: 1, off: 9 }, text: 'abc', x: 100.2, y: 50.4 };
  assert.equal(sameSelectionBar(a, { ...a, x: 100.4, y: 50.1 }), true);
  assert.equal(sameSelectionBar(a, { ...a, to: { para: 1, off: 10 } }), false);
  assert.equal(sameSelectionBar(a, { ...a, y: 80 }), false);
  assert.equal(sameSelectionBar(null, a), false);
});

test('Enter saves a highlight note; Shift+Enter (or typing with an input method) does not', async () => {
  const { savesNote } = await import('../src/lib/highlights.ts');
  assert.equal(savesNote({ key: 'Enter', shiftKey: false, isComposing: false }), true);
  assert.equal(savesNote({ key: 'Enter', shiftKey: true, isComposing: false }), false);
  assert.equal(savesNote({ key: 'Enter', shiftKey: false, isComposing: true }), false);
  assert.equal(savesNote({ key: 'a', shiftKey: false, isComposing: false }), false);
});


// ---- Chapter notes as bubbles ----

test('notes on a chapter: added as bubbles in the order written, edited, removed', async () => {
  const { addChapterNote, updateChapterNote, removeChapterNote, chapterBubbles } = await import('../src/lib/highlights.ts');
  let s = addChapterNote({}, 'b', 'c1', 'first', 10, 'cn-aaaaaaaa');
  s = addChapterNote(s, 'b', 'c1', 'second', 20, 'cn-bbbbbbbb');
  s = addChapterNote(s, 'b', 'c2', 'other chapter', 30, 'cn-cccccccc');
  assert.equal(addChapterNote(s, 'b', 'c1', '   ', 40), s);
  s = updateChapterNote(s, 'b', 'cn-aaaaaaaa', 'first, edited', 50);
  assert.deepEqual(chapterBubbles(s.b.chapter_notes, 'c1').map((n) => [n.text, n.made, n.at]), [
    ['first, edited', 10, 50],
    ['second', 20, 20],
  ]);
  s = updateChapterNote(s, 'b', 'cn-bbbbbbbb', '  ', 60);
  s = removeChapterNote(s, 'b', 'cn-cccccccc', 70);
  assert.deepEqual(s.b.chapter_notes?.map((n) => n.id), ['cn-aaaaaaaa']);
  assert.deepEqual(s.b.cn_removed, [{ id: 'cn-bbbbbbbb', at: 60 }, { id: 'cn-cccccccc', at: 70 }]);
  assert.equal(addChapterNote({}, 'b', 'c1', 'x'.repeat(5001), 1).b.chapter_notes![0].text.length, 5000);
});

test('a chapter holds at most 200 notes', async () => {
  const { addChapterNote, MAX_CHAPTER_NOTES } = await import('../src/lib/highlights.ts');
  assert.equal(MAX_CHAPTER_NOTES, 200);
  let s = {};
  for (let i = 0; i < 200; i++) s = addChapterNote(s, 'b', 'c1', `n${i}`, i);
  assert.equal(addChapterNote(s, 'b', 'c1', 'one more', 999), s);
});

test('an old single chapter note becomes the first bubble, the same on every device', () => {
  const one = parseSpots(JSON.stringify({ b: { best: 0, notes: { c1: { text: 'quite good', at: 5 } } } }));
  const two = parseSpots(JSON.stringify({ b: { best: 0, notes: { c1: { text: 'quite good', at: 5 } } } }));
  assert.equal(one.b.chapter_notes?.length, 1);
  assert.deepEqual(one.b.chapter_notes, two.b.chapter_notes);
  const n = one.b.chapter_notes![0];
  assert.match(n.id, /^cn-[0-9a-f]{16}$/);
  assert.deepEqual([n.chapter_id, n.text, n.made, n.at], ['c1', 'quite good', 5, 5]);
  // The old note is retired (an empty, newer copy), so it never comes back after the bubble is removed.
  assert.deepEqual(one.b.notes, { c1: { text: '', at: 6 } });
  const removed = parseSpots(JSON.stringify({ b: { best: 0, notes: { c1: { text: 'quite good', at: 5 } }, cn_removed: [{ id: n.id, at: 9 }] } }));
  assert.equal(removed.b.chapter_notes, undefined);
  assert.equal(parseSpots(JSON.stringify({ b: { best: 0, notes: { c1: { text: '', at: 5 } } } })).b.chapter_notes, undefined);
});

test('a note shows when it was written', async () => {
  const { formatNoteTime } = await import('../src/lib/highlights.ts');
  assert.equal(formatNoteTime(new Date(2026, 11, 5, 23, 40).getTime()), '5 Dec, 11:40 pm');
  assert.equal(formatNoteTime(new Date(2026, 0, 12, 9, 5).getTime()), '12 Jan, 9:05 am');
  assert.equal(formatNoteTime(new Date(2026, 0, 12, 0, 0).getTime()), '12 Jan, 12:00 am');
});
