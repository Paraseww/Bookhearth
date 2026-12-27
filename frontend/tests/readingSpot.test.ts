import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ReadingSpotTracker, readTo, savesReadingSpot } from '../src/lib/readingSpot.ts';

const c = (para: number) => ({ para, snippet: `block ${para}`, fraction: para / 100 });
/** The saved spot without its time. */
const place = (x: { para: number; snippet: string; fraction: number } | null) => (x ? { para: x.para, snippet: x.snippet, fraction: x.fraction } : null);

test('opening a chapter saves nothing until the reader scrolls', () => {
  const t = new ReadingSpotTracker();
  t.bandTop(c(0));
  assert.equal(t.take(), null);
});

test('after the reader scrolls, the block in the top band is saved once', () => {
  const t = new ReadingSpotTracker();
  t.moved();
  t.bandTop(c(5));
  assert.deepEqual(place(t.take()), c(5));
  t.bandTop(c(6));
  assert.equal(t.take(), null);
});

test('a jump to a resume spot saves that spot, not the block above it', () => {
  const t = new ReadingSpotTracker();
  t.jumped(c(12));
  t.bandTop(c(10));
  assert.deepEqual(place(t.take()), c(12));
});

test('scrolling after a jump saves where the reader scrolled', () => {
  const t = new ReadingSpotTracker();
  t.jumped(c(12));
  t.moved();
  t.bandTop(c(15));
  assert.deepEqual(place(t.take()), c(15));
});

test('no reading spot while this chapter\'s audio plays (the page follows the voice)', () => {
  assert.equal(savesReadingSpot('c2', 'c2'), false);
  assert.equal(savesReadingSpot('c1', 'c2'), true);
  assert.equal(savesReadingSpot(null, 'c2'), true);
});

// ---- Order: Continue goes to the newest thing the reader did (user, 2026-12-05) ----

test('a scroll spot keeps the time of the scrolling, not the time it is saved', () => {
  const t = new ReadingSpotTracker();
  t.moved(100);
  t.scrolled(150); // the page still moving from that scroll
  t.bandTop(c(5));
  assert.equal(t.take(5000)?.at, 150);
});

test('a jump spot keeps the time of the jump', () => {
  const t = new ReadingSpotTracker();
  t.jumped(c(12), 200);
  assert.equal(t.take(9000)?.at, 200);
});

test('a click on the page (a tick, a word) is not reading movement', () => {
  const t = new ReadingSpotTracker();
  t.pressed();
  t.released();
  t.bandTop(c(3));
  assert.equal(t.take(), null);
});

test('a press that drags the scrollbar is reading movement', () => {
  const t = new ReadingSpotTracker();
  t.pressed();
  t.scrolled(300);
  t.released();
  t.bandTop(c(8));
  assert.equal(t.take()?.at, 300);
});

test('placing a mark drops a scroll or jump spot not saved yet (the mark is newer)', () => {
  const t = new ReadingSpotTracker();
  t.jumped(c(12), 100);
  t.marked();
  assert.equal(t.take(), null);
  t.moved(400);
  t.marked();
  t.bandTop(c(2));
  assert.equal(t.take(), null);
  t.moved(500);
  t.bandTop(c(4));
  assert.equal(t.take()?.para, 4);
});

test('a Continue jump saves no new spot (the spot it went to stays, with its word or mark); other jumps do', async () => {
  const { savesJump } = await import('../src/lib/readingSpot.ts');
  assert.equal(savesJump({ resume: true }), false);
  assert.equal(savesJump({}), true);
});

test('test_play_start_is_saved_block', async () => {
  const { playStart } = await import('../src/lib/readingSpot.ts');
  const sp = (chapter_id: string, para: number, at: number, extra = {}) => ({ chapter_id, para, snippet: `b${para}`, percent: 1, at, ...extra });
  // The block where listening stopped in that chapter (old saves with a second too); marks are not used.
  const audio = sp('c2', 20, 100, { audio_s: 315 });
  assert.deepEqual(playStart({ audio }, 'c2'), { para: 20, snippet: 'b20' });
  // The word where the voice stopped comes along, so Play resumes at its sentence.
  assert.deepEqual(playStart({ audio: sp('c2', 5, 100, { word: 3 }) }, 'c2'), { para: 5, snippet: 'b5', word: 3 });
  assert.deepEqual(playStart({ audio, marks: [sp('c2', 7, 200)] }, 'c2'), { para: 20, snippet: 'b20' });
  assert.equal(playStart({ marks: [sp('c2', 4, 10)] }, 'c2'), null);
  assert.equal(playStart({ audio }, 'c9'), null);
  assert.equal(playStart(undefined, 'c2'), null);
  // Listened to the end: Play starts the chapter again.
  assert.equal(playStart({ audio: sp('c2', 30, 100, { done: true }) }, 'c2'), null);
});

test('with the last line on the screen the chapter is read to its end, at the same place', () => {
  assert.deepEqual(readTo(c(97), 700, 800), { ...c(97), fraction: 1 });
  assert.deepEqual(readTo(c(97), 900, 800), c(97));
});
