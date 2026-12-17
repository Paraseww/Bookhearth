import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  SPOTS_KEY,
  audioPara,
  bookPercent,
  addMark,
  newestMark,
  removeMark,
  setListenSpot,
  findPara,
  latestSpot,
  paraFraction,
  parseSpots,
  resumeSpot,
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
  assert.deepEqual(parseSpots('{"a":{"marks":[{"para":"x"}]}}'), { a: {} });
});

test('spots round-trip through storage', () => {
  const all = setListenSpot(addMark({}, 'bk', spot()), 'bk', spot({ para: 7, audio_s: 12 }));
  assert.deepEqual(parseSpots(JSON.stringify(all)), all);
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
  const raw = JSON.stringify({ bk: { tick: spot() } });
  assert.equal(parseSpots(raw).bk.marks?.length, 1);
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



test('a reading spot is saved and read back', async () => {
  const { setHereSpot, parseSpots } = await import('../src/lib/reading.ts');
  const s = setHereSpot({}, 'b', { chapter_id: 'c2', para: 4, snippet: 'x', percent: 33, at: 10 });
  assert.deepEqual(parseSpots(JSON.stringify(s)).b.here, s.b.here);
});


test('ring follows the current spot: it drops when rereading by scrolling alone, not after listening; done at the end', async () => {
  const { ringProgress } = await import('../src/lib/reading.ts');
  const sp = (at: number, percent: number) => ({ chapter_id: 'c', para: 0, snippet: '', percent, at });
  assert.equal(ringProgress({ audio: sp(1, 60), here: sp(3, 20) }), 60);
  assert.equal(ringProgress({ here: sp(3, 20) }), 20);
  assert.equal(ringProgress({ here: sp(3, 99.6) }), 'done');
  assert.equal(ringProgress({ here: sp(3, 10) }), 10);
  assert.equal(ringProgress({}), 0); // opened, nothing read or heard yet
  assert.equal(ringProgress(undefined), null);
});

test('a listening spot keeps where the spoken word sits in its block', async () => {
  const { parseSpots } = await import('../src/lib/reading.ts');
  const spot = { chapter_id: 'c', para: 3, snippet: '', percent: 1, at: 1, audio_s: 9 };
  assert.equal(parseSpots(JSON.stringify({ b: { audio: { ...spot, word: 37 } } })).b.audio?.word, 37);
  assert.equal(parseSpots(JSON.stringify({ b: { audio: { ...spot, word: -2 } } })).b.audio?.word, undefined);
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





// ---- Per chapter (user, 2026-12-06): in the chapter Continue opens, marks and listening decide; scrolling only
// when that chapter has neither. A chapter listened to the end leads to the next one. ----

const sp2 = (chapter_id: string, para: number, at: number, extra = {}) => ({ chapter_id, para, snippet: '', percent: 1, at, ...extra });



test('a spot made after the last opening (another device) points at its own chapter', async () => {
  const { resumeSpot } = await import('../src/lib/reading.ts');
  const entry = { audio: sp2('c9', 5, 600), here: sp2('c4', 2, 300) };
  assert.equal(resumeSpot(entry, { chapter_id: 'c4', at: 250 })?.spot.chapter_id, 'c9');
  assert.equal(resumeSpot(entry, undefined)?.spot.chapter_id, 'c9');
});


test('a listening spot at the end of its chapter says to go on to the next chapter', async () => {
  const { parseSpots, nextChapterAfter } = await import('../src/lib/reading.ts');
  const done = parseSpots(JSON.stringify({ b: { audio: { ...sp2('c3', 30, 100), done: true } } })).b.audio;
  assert.equal(done?.done, true);
  const chapters = [{ id: 'c1' }, { id: 'c2' }, { id: 'c3' }, { id: 'c4' }];
  assert.equal(nextChapterAfter(chapters, 'c3'), 'c4');
  assert.equal(nextChapterAfter(chapters, 'c4'), null);
  assert.equal(nextChapterAfter(chapters, 'gone'), null);
});

// ---- No manual marks (user, 2026-12-06): per chapter, the listening spot, else where scrolling stopped ----

test('in a chapter that was listened to, the listening spot; scrolling there does not count', async () => {
  const { resumeSpot } = await import('../src/lib/reading.ts');
  const entry = { audio: sp2('c3', 10, 100), here: sp2('c3', 40, 200) };
  assert.equal(resumeSpot(entry, { chapter_id: 'c3', at: 50 })?.kind, 'audio');
});

test('a chapter only read: where the scrolling stopped; just opened: its top', async () => {
  const { resumeSpot, latestSpot } = await import('../src/lib/reading.ts');
  const entry = { audio: sp2('c2', 10, 100), here: sp2('c8', 22, 300) };
  assert.deepEqual(resumeSpot(entry, { chapter_id: 'c8', at: 250 }), { spot: entry.here, kind: 'here' });
  assert.equal(latestSpot(entry, { chapter_id: 'c8', at: 250 })?.spot.para, 22);
  assert.equal(resumeSpot({ ...entry, here: undefined }, { chapter_id: 'c8', at: 250 }), null);
});

test('marks saved before are ignored everywhere', async () => {
  const { resumeSpot, chapterSpot } = await import('../src/lib/reading.ts');
  const entry = { marks: [sp2('c3', 6, 900)], audio: sp2('c3', 10, 100), here: sp2('c5', 2, 50) };
  assert.equal(chapterSpot(entry, 'c3')?.kind, 'audio');
  assert.equal(resumeSpot(entry, { chapter_id: 'c3', at: 50 })?.spot.para, 10);
  // Only a mark in the chapter: it opens at its top.
  assert.equal(chapterSpot({ marks: [sp2('c4', 6, 900)] }, 'c4'), null);
  // A mark does not pick the chapter either.
  assert.equal(resumeSpot({ marks: [sp2('c9', 1, 900)], here: sp2('c5', 2, 50) }, undefined)?.spot.chapter_id, 'c5');
});

test('test_spot_saved_without_seconds', async () => {
  const { listeningSpot } = await import('../src/lib/reading.ts');
  const chapters = [{ id: 'c1', kind: 'chapter', word_count: 100 }, { id: 'c2', kind: 'chapter', word_count: 100 }];
  const paras = ['aaaa', 'bbbb', 'cccc', 'dddd'];
  const s = listeningSpot(chapters, 'c2', paras, 1, 4, false, 77);
  assert.deepEqual(s, { chapter_id: 'c2', para: 1, snippet: 'bbbb', percent: 75, at: 77, word: 4 });
  assert.equal('audio_s' in s, false);
  // The end of the chapter: done, at 100% of it, no word.
  assert.deepEqual(listeningSpot(chapters, 'c2', paras, 3, 2, true, 78), {
    chapter_id: 'c2', para: 3, snippet: 'dddd', percent: 100, at: 78, done: true,
  });
  // No spoken word known: block only.
  assert.equal('word' in listeningSpot(chapters, 'c1', paras, 0, undefined, false, 1), false);
});

test('a session starts at a block: its first words and the share of the chapter before it', async () => {
  const { listenStartAt } = await import('../src/lib/reading.ts');
  const paras = ['aaaa', 'bbbb  more', 'cccccc'];
  // Block 0 is the chapter's start: no snippet, so the voice begins with the title lines the reader hides (EPUB).
  assert.deepEqual(listenStartAt(paras, 0), { from_snippet: '', from_fraction: 0 });
  assert.deepEqual(listenStartAt(paras, 1), { from_snippet: 'bbbb more', from_fraction: 0.2 });
  assert.deepEqual(listenStartAt(paras, 2), { from_snippet: 'cccccc', from_fraction: 0.7 });
  assert.deepEqual(listenStartAt([], 0), { from_snippet: '', from_fraction: 0 });
});


test('a session resumes at the exact word where the voice stopped', async () => {
  const { listenStartAt } = await import('../src/lib/reading.ts');
  const paras = ['Tom got up hungry, and sauntered hungry away. He wandered here and there.', 'Next block.'];
  const at = paras[0].indexOf('sauntered');
  assert.deepEqual(listenStartAt(paras, 0, at), {
    from_snippet: 'Tom got up hungry, and sauntered hungry ', from_fraction: 0, from_sentence: 'sauntered hungry away. He wandered here ',
  });
  // An offset inside a word starts at that word; the block's first word is the block's start, as before.
  assert.equal(listenStartAt(paras, 0, at + 3).from_sentence, 'sauntered hungry away. He wandered here ');
  assert.deepEqual(listenStartAt(paras, 0, 0), { from_snippet: '', from_fraction: 0 });
  assert.deepEqual(listenStartAt(paras, 1, 0), listenStartAt(paras, 1));
});

test('a session that resumes inside a block sends that block and the sentence', async () => {
  const { listenStartAt } = await import('../src/lib/reading.ts');
  const paras = ['First block. Second sentence here.', 'Next block.'];
  assert.deepEqual(listenStartAt(paras, 0, paras[0].indexOf('Second')), {
    from_snippet: 'First block. Second sentence here.', from_fraction: 0, from_sentence: 'Second sentence here.',
  });
  // In the block's first sentence: the block's start, as before (block 0 = the chapter's very start).
  assert.deepEqual(listenStartAt(paras, 0, 3), { from_snippet: '', from_fraction: 0 });
  assert.deepEqual(listenStartAt(paras, 1, 2), listenStartAt(paras, 1));
});
