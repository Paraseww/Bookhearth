import { test } from 'node:test';
import assert from 'node:assert/strict';
import { showsPages, isBookFile, BOOK_ACCEPT } from '../src/lib/books.ts';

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
