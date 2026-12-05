import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ReadingSpotTracker, savesReadingSpot, resumeAudioAt } from '../src/lib/readingSpot.ts';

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

test('Continue resumes the audio where listening stopped in that chapter, whatever spot is newest', () => {
  const audio = { chapter_id: 'c2', para: 20, snippet: '', percent: 40, at: 1, audio_s: 315 };
  assert.equal(resumeAudioAt({ best: 40, audio }, 'c2'), 315);
  assert.equal(resumeAudioAt({ best: 40, audio }, 'c3'), null);
  assert.equal(resumeAudioAt({ best: 40, audio: { ...audio, audio_s: undefined } }, 'c2'), null);
  assert.equal(resumeAudioAt(undefined, 'c2'), null);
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

test('play starts from the newer of the chapter\'s newest mark and where listening stopped there', async () => {
  const { playStart } = await import('../src/lib/readingSpot.ts');
  const sp = (chapter_id: string, para: number, at: number, extra = {}) => ({ chapter_id, para, snippet: `b${para}`, percent: 1, at, ...extra });
  const audio = sp('c2', 20, 100, { audio_s: 315 });
  assert.deepEqual(playStart({ best: 1, audio }, 'c2'), { seconds: 315 });
  assert.deepEqual(playStart({ best: 1, audio, marks: [sp('c2', 7, 200)] }, 'c2'), { mark: sp('c2', 7, 200) });
  assert.deepEqual(playStart({ best: 1, audio: { ...audio, at: 300 }, marks: [sp('c2', 7, 200)] }, 'c2'), { seconds: 315 });
  // Only this chapter counts: a mark elsewhere, or listening elsewhere, does not.
  assert.deepEqual(playStart({ best: 1, audio, marks: [sp('c3', 7, 200)] }, 'c2'), { seconds: 315 });
  assert.deepEqual(playStart({ best: 1, marks: [sp('c3', 2, 50), sp('c2', 4, 10)] }, 'c2'), { mark: sp('c2', 4, 10) });
  assert.equal(playStart({ best: 1, audio }, 'c9'), null);
  assert.equal(playStart(undefined, 'c2'), null);
});
