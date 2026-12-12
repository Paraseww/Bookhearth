import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fusesPageBreaks, showsPages, isBookFile, BOOK_ACCEPT } from '../src/lib/books.ts';

test('showsPages is false only for epub', () => {
  assert.equal(showsPages({ format: 'epub' }), false);
  assert.equal(showsPages({ format: 'pdf' }), true);
  assert.equal(showsPages({}), true);
  assert.equal(showsPages(null), true);
  assert.equal(showsPages(undefined), true);
});

test('isBookFile accepts .pdf and .epub case-insensitively', () => {
  assert.equal(isBookFile('a.EPUB'), true);
  assert.equal(isBookFile('b.pdf'), true);
  assert.equal(isBookFile('c.mobi'), false);
  assert.equal(isBookFile('pdf'), false);
});

test('BOOK_ACCEPT lists both formats', () => {
  assert.equal(BOOK_ACCEPT, '.pdf,.epub,application/pdf,application/epub+zip');
});

test('fusesPageBreaks is false only for epub', () => {
  assert.equal(fusesPageBreaks({ format: 'epub' }), false);
  assert.equal(fusesPageBreaks({ format: 'pdf' }), true);
  assert.equal(fusesPageBreaks({}), true);
  assert.equal(fusesPageBreaks(null), true);
});

test('test_next_narrated_chapter_skips_front_matter', async () => {
  const { nextNarratedChapterId } = await import('../src/lib/books.ts');
  const chapters = [
    { id: 'f1', kind: 'front' }, { id: 'c1', kind: 'chapter' }, { id: 'f2', kind: 'front' },
    { id: 'c2', kind: null }, { id: 'b1', kind: 'back' },
  ];
  assert.equal(nextNarratedChapterId(chapters, 'f1'), 'c1');
  assert.equal(nextNarratedChapterId(chapters, 'c1'), 'c2');
  assert.equal(nextNarratedChapterId(chapters, 'c2'), null);
  assert.equal(nextNarratedChapterId(chapters, 'missing'), null);
});
