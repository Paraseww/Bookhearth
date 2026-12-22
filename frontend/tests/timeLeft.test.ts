import { test } from 'node:test';
import assert from 'node:assert/strict';
import { READING_WPM, formatChapterLeft, formatBookLeft, progressFooter } from '../src/lib/timeLeft.ts';

test('time left wording', () => {
  assert.equal(READING_WPM, 230);
  assert.equal(formatChapterLeft(0.5), 'Less than a minute left in chapter');
  assert.equal(formatChapterLeft(7.2), '8 min left in chapter');
  assert.equal(formatChapterLeft(59), '59 min left in chapter');
  assert.equal(formatChapterLeft(75), '1 h 15 min left in chapter');
  assert.equal(formatBookLeft(0.4), 'Less than a minute left in book');
  assert.equal(formatBookLeft(8.4), 'about 8 min left in book');
  assert.equal(formatBookLeft(60), 'about 1 h left in book');
  assert.equal(formatBookLeft(130), 'about 2 h 10 min left in book');
  assert.equal(formatBookLeft(180.2), 'about 3 h left in book');
});

// 230 words a minute: 2300 words = 10 min of reading; listening minutes given separately.
const book = [
  { id: 'f', kind: 'front', word_count: 500, estimated_listening_minutes: 3 },
  { id: 'c1', kind: 'chapter', word_count: 2300, estimated_listening_minutes: 15 },
  { id: 'c2', kind: 'chapter', word_count: 4600, estimated_listening_minutes: 30 },
  { id: 'c3', kind: 'chapter', word_count: 2300, estimated_listening_minutes: 15 },
  { id: 'b', kind: 'back', word_count: 1000, estimated_listening_minutes: 7 },
];

test('reading: the rest of this chapter plus the later chapters, front and back matter left out', () => {
  const f = progressFooter(book, 'c2', { fraction: 0.5 });
  assert.deepEqual(f, { left: '10 min left in chapter', right: '50% · about 20 min left in book', book: '20 min left in book', bookMin: 20, percent: 50 });
});

test('test_footer_from_fraction_while_listening', () => {
  // Listening at a quarter of c2: Echo's voice reads 175 words a minute (measured 2026-12-22), so c2's 4,600 words
  // are 26.3 min, three quarters of that is 20 min; then c3's 13.1 min (back matter left out).
  const f = progressFooter(book, 'c2', { fraction: 0.25, listening: true });
  assert.equal(f?.left, '20 min left in chapter');
  assert.equal(f?.right, '38% · about 33 min left in book');
  assert.equal(f?.percent, 38);
  const plain = [{ id: 'a', kind: 'chapter', word_count: 3000 }, { id: 'z', kind: 'chapter', word_count: 1500 }];
  const g = progressFooter(plain, 'a', { fraction: 0.5, listening: true });
  assert.equal(g?.left, '9 min left in chapter');
  assert.equal(g?.right, '33% · about 17 min left in book');
});

test('listening times follow the listening speed (user, 2026-12-22)', () => {
  const plain = [{ id: 'a', kind: 'chapter', word_count: 3000 }, { id: 'z', kind: 'chapter', word_count: 1500 }];
  // 1.5x: two thirds of 17 min.
  assert.equal(progressFooter(plain, 'a', { fraction: 0.5, listening: true, rate: 1.5 })?.book, '11 min left in book');
});

test('the end of the last chapter reads Finished', () => {
  assert.equal(progressFooter(book, 'c3', { fraction: 1 })?.right, 'Finished');
  assert.equal(progressFooter(book, 'c3', { fraction: 1 })?.left, 'End of the book');
  assert.equal(progressFooter(book, 'b', { fraction: 0.2 })?.right, 'Finished');
});

test('front matter: the whole book is still ahead', () => {
  const f = progressFooter(book, 'f', { fraction: 0.5 });
  assert.equal(f?.right, '0% · about 40 min left in book');
  assert.equal(f?.left, '2 min left in chapter');
});

test('timeLeft handles empty books', () => {
  assert.equal(progressFooter([{ id: 'c', kind: 'chapter', word_count: 0 }], 'c', { fraction: 0.5 }), null);
  assert.equal(progressFooter([], 'c', { fraction: 0.5 }), null);
  assert.equal(progressFooter(book, 'missing', { fraction: 0.5 }), null);
});

test('the listening bar shows only the time left in the book (user picked A, 2026-12-22)', () => {
  assert.equal(progressFooter(book, 'c2', { fraction: 0.5 })?.book, '20 min left in book');
  assert.equal(progressFooter(book, 'f', { fraction: 0.5 })?.book, '40 min left in book');
  assert.equal(progressFooter(book, 'c3', { fraction: 1 })?.book, 'Finished');
  const long = [{ id: 'a', kind: 'chapter', word_count: 230 * 194 }];
  assert.equal(progressFooter(long, 'a', { fraction: 0 })?.book, '3 h 14 min left in book');
});
