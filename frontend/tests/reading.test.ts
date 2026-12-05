import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  SPOTS_KEY,
  audioPara,
  bookPercent,
  addMark,
  bumpBest,
  newestMark,
  removeMark,
  setListenSpot,
  findPara,
  latestSpot,
  paraFraction,
  parseSpots,
  progressNote,
  resumeSpot,
  showsRibbon,
  snippetOf,
  type Spot,
} from '../src/lib/reading.ts';

const spot = (over: Partial<Spot> = {}): Spot => ({
  chapter_id: 'c2',
  para: 3,
  snippet: 'It was a dark',
  percent: 40,
  at: 100,
  ...over,
});

const CHAPTERS = [
  { id: 'f', kind: 'front', word_count: 500 },
  { id: 'c1', kind: 'chapter', word_count: 1000 },
  { id: 'c2', kind: 'chapter', word_count: 1000 },
  { id: 'b', kind: 'back', word_count: 300 },
];

test('key', () => {
  assert.equal(SPOTS_KEY, 'echo_reading_spot_v1');
});

test('garbage storage gives no spots', () => {
  assert.deepEqual(parseSpots(null), {});
  assert.deepEqual(parseSpots('x'), {});
  assert.deepEqual(parseSpots('[1]'), {});
  assert.deepEqual(parseSpots('{"a":{"marks":[{"para":"x"}]}}'), { a: { best: 0 } });
});

test('spots round-trip through storage', () => {
  const all = setListenSpot(addMark({}, 'bk', spot()), 'bk', spot({ para: 7, audio_s: 12 }));
  assert.deepEqual(parseSpots(JSON.stringify(all)), all);
});

test('a spot raises best, never lowers it', () => {
  let all = setListenSpot({}, 'bk', spot({ percent: 60 }));
  all = addMark(all, 'bk', spot({ percent: 20, at: 200 }));
  assert.equal(all.bk.best, 60);
  assert.equal(bumpBest(all, 'bk', 10).bk.best, 60);
  assert.equal(bumpBest(all, 'bk', 70).bk.best, 70);
});

test('marks are all kept; removing one keeps the others and the listening spot', () => {
  let all = setListenSpot({}, 'bk', spot());
  all = addMark(all, 'bk', spot({ para: 1, at: 300 }));
  all = addMark(all, 'bk', spot({ para: 5, at: 400 }));
  assert.equal(all.bk.marks?.length, 2);
  assert.equal(newestMark(all.bk)?.para, 5);
  all = removeMark(all, 'bk', 'c2', 5);
  assert.deepEqual(all.bk.marks?.map((m) => m.para), [1]);
  assert.equal(newestMark(all.bk)?.para, 1);
  assert.ok(all.bk.audio);
  assert.equal(removeMark(all, 'bk', 'c2', 9), all);
});

test('marking the same block again makes it the newest, not a second mark', () => {
  let all = addMark({}, 'bk', spot({ para: 1, at: 100 }));
  all = addMark(all, 'bk', spot({ para: 2, at: 200 }));
  all = addMark(all, 'bk', spot({ para: 1, at: 300 }));
  assert.deepEqual(all.bk.marks?.map((m) => m.para), [2, 1]);
});

test('an old single tick in storage becomes a mark', () => {
  const raw = JSON.stringify({ bk: { tick: spot(), best: 10 } });
  assert.equal(parseSpots(raw).bk.marks?.length, 1);
});

test('newest of tick and listening wins', () => {
  const tick = spot({ at: 100 });
  const audio = spot({ at: 200, para: 9 });
  assert.deepEqual(latestSpot({ marks: [tick], audio, best: 0 }), { spot: audio, kind: 'audio' });
  assert.deepEqual(latestSpot({ marks: [{ ...tick, at: 300 }], audio, best: 0 })?.kind, 'tick');
  assert.equal(latestSpot(undefined), null);
});

test('resume goes to the spot in the last opened chapter, even if it was opened later', () => {
  const entry = { marks: [spot({ chapter_id: 'c2', at: 100 })], best: 0 };
  assert.equal(resumeSpot(entry, { chapter_id: 'c2', at: 500 })?.spot.chapter_id, 'c2');
});

test('resume ignores an old spot when a newer chapter was opened since', () => {
  const entry = { marks: [spot({ chapter_id: 'c2', at: 100 })], best: 0 };
  assert.equal(resumeSpot(entry, { chapter_id: 'c5', at: 500 }), null);
  assert.equal(resumeSpot(entry, { chapter_id: 'c5', at: 50 })?.spot.chapter_id, 'c2');
  assert.equal(resumeSpot(entry, undefined)?.spot.chapter_id, 'c2');
});

test('snippet is the first 40 characters, spaces collapsed', () => {
  assert.equal(snippetOf('  Hello   world  '), 'Hello world');
  assert.equal(snippetOf('x'.repeat(80)).length, 40);
});

test('paragraph found by its words when the text moved', () => {
  const paras = ['Intro', 'It was a dark and stormy night', 'More'];
  assert.equal(findPara(paras, { para: 1, snippet: 'It was a dark and stormy night' }), 1);
  assert.equal(findPara(['New first', ...paras], { para: 1, snippet: 'It was a dark and stormy night' }), 2);
  assert.equal(findPara(paras, { para: 7, snippet: 'gone' }), 2);
  assert.equal(findPara([], { para: 0, snippet: '' }), null);
});

test('share of the chapter counts up to and including the paragraph', () => {
  const paras = ['aaaa', 'bbbb', 'cccc', 'dddd'];
  assert.equal(paraFraction(paras, 0), 0.25);
  assert.equal(paraFraction(paras, 3), 1);
  assert.equal(paraFraction([], 0), 0);
});

test('book percent weighs chapters by words and skips front and back matter', () => {
  assert.equal(bookPercent(CHAPTERS, 'c1', 0), 0);
  assert.equal(bookPercent(CHAPTERS, 'c1', 0.5), 25);
  assert.equal(bookPercent(CHAPTERS, 'c2', 1), 100);
  assert.equal(bookPercent(CHAPTERS, 'b', 0.5), 100);
  assert.equal(bookPercent(CHAPTERS, 'f', 1), 0);
  assert.equal(bookPercent([], 'x', 1), 0);
});

test('audio time maps to the paragraph by text share', () => {
  const paras = ['aaaa', 'bbbb', 'cccc', 'dddd'];
  assert.equal(audioPara(paras, 0, 100), 0);
  assert.equal(audioPara(paras, 30, 100), 1);
  assert.equal(audioPara(paras, 99, 100), 3);
  assert.equal(audioPara(paras, 100, 100), 3);
  assert.equal(audioPara(paras, 5, 0), 0);
});

test('shelf note: New, percent read, finished', () => {
  assert.equal(progressNote(undefined, false), 'New');
  assert.equal(progressNote(undefined, true), '0% read');
  assert.equal(progressNote({ best: 44.6 }, true), '45% read');
  assert.equal(progressNote({ best: 99.6 }, true), '✓ Finished');
});

test('ribbon only for started, unfinished books', () => {
  assert.equal(showsRibbon(undefined), false);
  assert.equal(showsRibbon({ best: 0 }), true);
  assert.equal(showsRibbon({ best: 50 }), true);
  assert.equal(showsRibbon({ best: 99.6 }), false);
});

test('a reading spot is saved, read back and raises the furthest share', async () => {
  const { setHereSpot, parseSpots } = await import('../src/lib/reading.ts');
  const s = setHereSpot({}, 'b', { chapter_id: 'c2', para: 4, snippet: 'x', percent: 33, at: 10 });
  assert.equal(s.b.best, 33);
  assert.deepEqual(parseSpots(JSON.stringify(s)).b.here, s.b.here);
});

test('where you are now: the newest of tick and listening; scrolling only when the chapter has neither', async () => {
  const { latestSpot } = await import('../src/lib/reading.ts');
  const sp = (at: number, percent: number, para = 0) => ({ chapter_id: 'c', para, snippet: '', percent, at });
  const entry = { best: 80, marks: [sp(1, 10)], audio: sp(2, 20), here: sp(3, 25, 4) };
  assert.equal(latestSpot(entry)?.kind, 'audio');
  assert.deepEqual(latestSpot({ best: 25, here: entry.here }), { spot: entry.here, kind: 'here' });
  assert.equal(latestSpot({ ...entry, audio: sp(4, 20) })?.kind, 'audio');
  assert.equal(latestSpot({ ...entry, marks: [sp(5, 10)] })?.kind, 'tick');
});

test('ring follows the current spot: it drops when rereading by scrolling alone, not after listening; done at the end', async () => {
  const { ringProgress } = await import('../src/lib/reading.ts');
  const sp = (at: number, percent: number) => ({ chapter_id: 'c', para: 0, snippet: '', percent, at });
  assert.equal(ringProgress({ best: 80, audio: sp(1, 60), here: sp(3, 20) }), 60);
  assert.equal(ringProgress({ best: 80, here: sp(3, 20) }), 20);
  assert.equal(ringProgress({ best: 80, here: sp(3, 99.6) }), 'done');
  assert.equal(ringProgress({ best: 99.8, here: sp(3, 10) }), 10);
  assert.equal(ringProgress({ best: 44.6 }), 45);
  assert.equal(ringProgress(undefined), null);
});

test('a listening spot keeps where the spoken word sits in its block', async () => {
  const { parseSpots } = await import('../src/lib/reading.ts');
  const spot = { chapter_id: 'c', para: 3, snippet: '', percent: 1, at: 1, audio_s: 9 };
  assert.equal(parseSpots(JSON.stringify({ b: { best: 0, audio: { ...spot, word: 37 } } })).b.audio?.word, 37);
  assert.equal(parseSpots(JSON.stringify({ b: { best: 0, audio: { ...spot, word: -2 } } })).b.audio?.word, undefined);
});

test('the word at a place in a block: whole word, nothing on a space or past the end', async () => {
  const { wordAround } = await import('../src/lib/reading.ts');
  const text = 'Men and women, not only…';
  assert.deepEqual(wordAround(text, 8), { start: 8, end: 13 });
  assert.deepEqual(wordAround(text, 10), { start: 8, end: 13 });
  assert.deepEqual(wordAround(text, 0), { start: 0, end: 3 });
  assert.equal(wordAround(text, 3), null);
  assert.equal(wordAround(text, 99), null);
  assert.deepEqual(wordAround("don't stop", 0), { start: 0, end: 5 });
});

test('a word saved at its opening quote mark still finds the word', async () => {
  const { wordAround } = await import('../src/lib/reading.ts');
  assert.deepEqual(wordAround('He said “Men are', 8), { start: 9, end: 12 });
  assert.deepEqual(wordAround('(Darcy)', 0), { start: 1, end: 6 });
});

test('an older reading spot never replaces a newer one', async () => {
  const { setHereSpot } = await import('../src/lib/reading.ts');
  const spot = (para: number, at: number) => ({ chapter_id: 'c', para, snippet: '', percent: 1, at });
  const s = setHereSpot({}, 'b', spot(5, 200));
  assert.equal(setHereSpot(s, 'b', spot(2, 100)).b.here?.para, 5);
  assert.equal(setHereSpot(s, 'b', spot(9, 300)).b.here?.para, 9);
});

// ---- Which spot Continue opens (user, 2026-12-06): marks and listening by newest; scrolling only when ahead ----

const at = (chapter_id: string, para: number, percent: number, t: number) => ({ chapter_id, para, snippet: '', percent, at: t });



test('marks and listening: the newest wins; scrolling alone: where it stopped', async () => {
  const { latestSpot } = await import('../src/lib/reading.ts');
  assert.equal(latestSpot({ best: 40, marks: [at('c4', 8, 40, 300)], audio: at('c3', 10, 30, 100) })?.kind, 'tick');
  assert.equal(latestSpot({ best: 40, marks: [at('c4', 8, 40, 100)], audio: at('c3', 10, 30, 300) })?.kind, 'audio');
  assert.equal(latestSpot({ best: 20, here: at('c2', 4, 20, 200) })?.kind, 'here');
  // A scroll older than the listening spot never wins, even if it lies ahead.
  assert.equal(latestSpot({ best: 50, audio: at('c3', 10, 30, 300), here: at('c5', 2, 50, 200) })?.kind, 'audio');
});


// ---- Per chapter (user, 2026-12-06): in the chapter Continue opens, marks and listening decide; scrolling only
// when that chapter has neither. A chapter listened to the end leads to the next one. ----

const sp2 = (chapter_id: string, para: number, at: number, extra = {}) => ({ chapter_id, para, snippet: '', percent: 1, at, ...extra });

test('in a chapter with a mark or a listening spot, scrolling does not count', async () => {
  const { resumeSpot } = await import('../src/lib/reading.ts');
  const entry = { best: 1, audio: sp2('c3', 10, 100), here: sp2('c3', 40, 200) };
  assert.equal(resumeSpot(entry, { chapter_id: 'c3', at: 50 })?.kind, 'audio');
  const marked = { best: 1, marks: [sp2('c8', 3, 100)], here: sp2('c8', 40, 200) };
  assert.equal(resumeSpot(marked, { chapter_id: 'c8', at: 50 })?.kind, 'tick');
});

test('silent reading in a new chapter is remembered, whatever was done in other chapters', async () => {
  const { resumeSpot, latestSpot } = await import('../src/lib/reading.ts');
  const entry = { best: 1, audio: sp2('c2', 10, 100), marks: [sp2('c1', 4, 90)], here: sp2('c8', 22, 300) };
  assert.deepEqual(resumeSpot(entry, { chapter_id: 'c8', at: 250 }), { spot: entry.here, kind: 'here' });
  assert.equal(latestSpot(entry, { chapter_id: 'c8', at: 250 })?.spot.para, 22);
  // Opened chapter 8 but did not scroll there yet: its top.
  assert.equal(resumeSpot({ ...entry, here: undefined }, { chapter_id: 'c8', at: 250 }), null);
});

test('a spot made after the last opening (another device) points at its own chapter', async () => {
  const { resumeSpot } = await import('../src/lib/reading.ts');
  const entry = { best: 1, audio: sp2('c9', 5, 600), here: sp2('c4', 2, 300) };
  assert.equal(resumeSpot(entry, { chapter_id: 'c4', at: 250 })?.spot.chapter_id, 'c9');
  assert.equal(resumeSpot(entry, undefined)?.spot.chapter_id, 'c9');
});

test('the newest of mark and listening in that chapter wins', async () => {
  const { resumeSpot } = await import('../src/lib/reading.ts');
  // Chapter 2 was marked earlier; chapter 3 was opened after that and marked and listened to.
  const entry = { best: 1, audio: sp2('c3', 10, 100), marks: [sp2('c3', 6, 200), sp2('c2', 1, 40)] };
  assert.deepEqual(resumeSpot(entry, { chapter_id: 'c3', at: 50 })?.spot, sp2('c3', 6, 200));
  assert.equal(resumeSpot({ ...entry, audio: sp2('c3', 10, 300) }, { chapter_id: 'c3', at: 50 })?.kind, 'audio');
});

test('a listening spot at the end of its chapter says to go on to the next chapter', async () => {
  const { parseSpots, nextChapterAfter } = await import('../src/lib/reading.ts');
  const done = parseSpots(JSON.stringify({ b: { best: 1, audio: { ...sp2('c3', 30, 100), done: true } } })).b.audio;
  assert.equal(done?.done, true);
  const chapters = [{ id: 'c1' }, { id: 'c2' }, { id: 'c3' }, { id: 'c4' }];
  assert.equal(nextChapterAfter(chapters, 'c3'), 'c4');
  assert.equal(nextChapterAfter(chapters, 'c4'), null);
  assert.equal(nextChapterAfter(chapters, 'gone'), null);
});
