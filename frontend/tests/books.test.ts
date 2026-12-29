import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fusesPageBreaks, showsPages, isBookFile, BOOK_ACCEPT, addSpotWords, bookFiles, dropMessage, hasDraggedFiles } from '../src/lib/books.ts';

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

test('bookFiles keeps PDF and EPUB files in order and counts the rest', () => {
  const files = [{ name: 'a.pdf' }, { name: 'notes.docx' }, { name: 'B.EPUB' }, { name: 'cover.png' }];
  const { books, rejected } = bookFiles(files);
  assert.deepEqual(books.map((f) => f.name), ['a.pdf', 'B.EPUB']);
  assert.equal(rejected, 2);
});

test('bookFiles of nothing is nothing', () => {
  assert.deepEqual(bookFiles([]), { books: [], rejected: 0 });
});

test('hasDraggedFiles only for a drag that carries files', () => {
  assert.equal(hasDraggedFiles(['Files']), true);
  assert.equal(hasDraggedFiles(['text/plain', 'Files']), true);
  assert.equal(hasDraggedFiles(['text/plain']), false);
  assert.equal(hasDraggedFiles(null), false);
  assert.equal(hasDraggedFiles(undefined), false);
});

test('dropMessage: nothing to say when every dropped book was added', () => {
  assert.equal(dropMessage({ added: 3, failures: [], rejected: 0 }), null);
});

test('dropMessage names every failure and keeps the count', () => {
  assert.equal(
    dropMessage({ added: 1, failures: ['A.pdf: This file is not a readable PDF.', 'C.epub: Too big.'], rejected: 0 }),
    '1 of 3 books added. A.pdf: This file is not a readable PDF. C.epub: Too big.',
  );
});

test('dropMessage adds the files Bookhearth could not read', () => {
  assert.equal(dropMessage({ added: 2, failures: [], rejected: 1 }), 'Bookhearth reads PDF and EPUB files, so 1 file was left out.');
  assert.equal(
    dropMessage({ added: 0, failures: ['A.pdf: Not a PDF.'], rejected: 2 }),
    '0 of 1 books added. A.pdf: Not a PDF. Bookhearth reads PDF and EPUB files, so 2 files were left out.',
  );
});

test('dropMessage ends each reason with a full stop', () => {
  assert.equal(
    dropMessage({ added: 1, failures: ['broken.pdf: File is not a PDF'], rejected: 1 }),
    '1 of 2 books added. broken.pdf: File is not a PDF. Bookhearth reads PDF and EPUB files, so 1 file was left out.',
  );
});

test('the add spot is laid out like a cover: a title, a tip where the author goes, and a spoken label', () => {
  assert.deepEqual(addSpotWords(9), {
    title: 'Your next book',
    tip: ['Click to add', 'or drop a PDF / EPUB'],
    label: 'Add a book, or drop a PDF or EPUB here',
  });
  assert.equal(addSpotWords(0).title, 'Your first book');
  assert.equal(addSpotWords(0).label, 'Add your first book, or drop a PDF or EPUB here');
});
