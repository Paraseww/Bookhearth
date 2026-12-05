import { test } from 'node:test';
import assert from 'node:assert/strict';
import { alignWords, fillForward, normWord, sentenceIds, tokenize, wordAt, type Word } from '../src/lib/readalong.ts';

test('words compare without case or punctuation', () => {
  assert.equal(normWord('“Hello,'), 'hello');
  assert.equal(normWord("don't"), 'dont');
  assert.equal(normWord('—'), '');
  assert.equal(normWord('1885.'), '1885');
});

test('tokens keep their place in the text', () => {
  assert.deepEqual(tokenize('  The sea, — calm.'), [
    { start: 2, end: 5, norm: 'the', raw: 'The' },
    { start: 6, end: 10, norm: 'sea', raw: 'sea,' },
    { start: 13, end: 18, norm: 'calm', raw: 'calm.' },
  ]);
});

test('identical words line up one to one', () => {
  assert.deepEqual(alignWords(['a', 'b', 'c'], ['a', 'b', 'c']), [0, 1, 2]);
});

test('page words the voice skips (a page number, a heading) are stepped over', () => {
  assert.deepEqual(alignWords(['the', 'sea', 'was', 'calm'], ['the', 'sea', '42', 'was', 'calm']), [0, 1, 3, 4]);
});

test('a spoken word not on the page maps to nothing, and the rest still lines up', () => {
  assert.deepEqual(alignWords(['chapter', 'one', 'the', 'sea'], ['the', 'sea']), [-1, -1, 0, 1]);
});

test('matches never cross: a word only matches after the previous match', () => {
  const page = ['x', 'y', 'z', 'w', 'v', 'the', 'end'];
  assert.deepEqual(alignWords(['the', 'end', 'x'], page), [5, 6, -1]);
  assert.deepEqual(alignWords(['the', 'end'], page), [5, 6]);
});

test('unmatched words take the last matched place', () => {
  assert.deepEqual(fillForward([-1, 0, -1, 2, -1]), [-1, 0, 0, 2, 2]);
});

test('the word at a moment', () => {
  const words: Word[] = [[100, 200, 'a'], [300, 400, 'b'], [500, 600, 'c']];
  assert.equal(wordAt(words, 0), -1);
  assert.equal(wordAt(words, 100), 0);
  assert.equal(wordAt(words, 250), 0);
  assert.equal(wordAt(words, 450), 1);
  assert.equal(wordAt(words, 9999), 2);
  assert.equal(wordAt([], 5), -1);
});

test('sentences end at . ! ? (also before a closing quote) and at a block end', () => {
  const raws = ['He', 'said', '"Go!"', 'Then', 'left.', 'New', 'block'];
  const blocks = [0, 0, 0, 0, 0, 1, 1];
  assert.deepEqual(sentenceIds(raws, blocks), [0, 0, 0, 1, 1, 2, 2]);
  assert.deepEqual(sentenceIds(['Mr.', 'Smith', 'came.'], [0, 0, 0]), [0, 0, 0]);
});

test('after a long stretch the voice skipped, the words are found again', () => {
  const page = ['start', ...Array.from({ length: 60 }, (_, i) => `t${i}`), 'the', 'sea', 'was', 'calm'];
  const spoken = ['start', ...Array.from({ length: 9 }, (_, i) => `x${i}`), 'the', 'sea', 'was', 'calm'];
  assert.deepEqual(alignWords(spoken, page).slice(-4), [61, 62, 63, 64]);
});

test('a dash between words splits them', () => {
  assert.deepEqual(tokenize('sea\u2014Youthful').map((t) => t.norm), ['sea', 'youthful']);
});

test('a spoken title that repeats words of the first sentence does not drag the rest ahead', () => {
  // The voice reads "Chapter 8 Discovering Our Different Emotional Needs"; the page has no title, and its first
  // sentence also says "different emotional needs".
  const spoken = 'chapter8 discovering our different emotional needs men and women generally are unaware that they have different emotional needs as a result they do not know how to support each other'.split(' ');
  const page = 'men and women generally are unaware that they have different emotional needs as a result they do not know how to support each other'.split(' ');
  const map = alignWords(spoken, page);
  assert.deepEqual(map.slice(0, 6), [-1, -1, -1, -1, -1, -1]);
  assert.deepEqual(map.slice(6), page.map((_, i) => i));
});

test('a long chapter with small differences lines up almost entirely, in order', () => {
  const base = Array.from({ length: 3000 }, (_, i) => ['the', 'sea', 'ship', 'wind', 'and', 'a', 'sail', 'of'][i % 8] + (i % 97 === 0 ? `x${i}` : ''));
  const page = base.filter((_, i) => i % 211 !== 5); // the page lacks a few words
  const spoken = base.flatMap((w, i) => (i % 307 === 9 ? [w, 'extra'] : [w])); // the voice adds a few
  const map = alignWords(spoken, page);
  const matched = map.filter((x) => x >= 0);
  assert.ok(matched.length > page.length * 0.97, `matched ${matched.length} of ${page.length}`);
  for (let i = 1; i < matched.length; i++) assert.ok(matched[i] > matched[i - 1]);
  map.forEach((j, i) => j >= 0 && assert.equal(page[j], spoken[i]));
});

test('the moment the voice starts a block: its first spoken word', async () => {
  const { blockStartMs } = await import('../src/lib/readalong.ts');
  const paras = ['Chapter One', 'It was a dark night.', 'Then the rain came down.'];
  const words: [number, number, string][] = [
    [0, 300, 'Chapter'], [300, 600, 'One'],
    [1000, 1200, 'It'], [1200, 1400, 'was'], [1400, 1500, 'a'], [1500, 1800, 'dark'], [1800, 2200, 'night'],
    [2600, 2900, 'Then'], [2900, 3000, 'the'], [3000, 3400, 'rain'], [3400, 3700, 'came'], [3700, 4000, 'down'],
  ];
  assert.equal(blockStartMs(words, paras, 1), 1000);
  assert.equal(blockStartMs(words, paras, 2), 2600);
  assert.equal(blockStartMs(words, paras, 0), 0);
  // A block the voice never reads (a table, a picture): the next block it reads.
  assert.equal(blockStartMs(words, ['Chapter One', '[figure]', 'It was a dark night.'], 1), 1000);
  assert.equal(blockStartMs(words, paras, 9), null);
  assert.equal(blockStartMs([], paras, 1), null);
});
