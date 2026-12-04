import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isMainPart, splitParts, othersLine, startsOpen } from '../src/lib/parts.ts';

const book = [
  { id: 'tp', kind: 'front', title: 'Title page' },
  { id: 'toc', kind: 'front', title: 'Contents' },
  { id: 'ack', kind: 'front', title: 'Acknowledgments' },
  { id: 'intro', kind: 'chapter', title: 'Introduction' },
  { id: 'c1', kind: 'chapter', title: 'Chapter 1: Men Are from Mars' },
  { id: 'c2', title: 'Chapter 2: Mr. Fix-It' },
  { id: 'epi', kind: 'chapter', title: 'Epilogue' },
  { id: 'notes', kind: 'back', title: 'Notes' },
  { id: 'index', kind: 'back', title: 'Index' },
];

test('contents and chapters are main parts; other front and back parts are not', () => {
  assert.equal(isMainPart({ kind: 'chapter', title: 'Prologue' }), true);
  assert.equal(isMainPart({ title: 'Chapter 2' }), true);
  assert.equal(isMainPart({ kind: 'front', title: 'Contents' }), true);
  assert.equal(isMainPart({ kind: 'front', title: 'Table of Contents' }), true);
  assert.equal(isMainPart({ kind: 'front', title: 'CONTENTS' }), true);
  assert.equal(isMainPart({ kind: 'front', title: 'Copyright' }), false);
  assert.equal(isMainPart({ kind: 'back', title: 'Contents of the appendix' }), false);
  assert.equal(isMainPart({ kind: 'back', title: 'Index' }), false);
});

test('splitParts keeps book order in both lists', () => {
  const { main, others } = splitParts(book);
  assert.deepEqual(main.map((c) => c.id), ['toc', 'intro', 'c1', 'c2', 'epi']);
  assert.deepEqual(others.map((c) => c.id), ['tp', 'ack', 'notes', 'index']);
});

test('othersLine names every other part, or is empty when there are none', () => {
  assert.equal(othersLine(splitParts(book).others), 'Also in this book: Title page · Acknowledgments · Notes · Index');
  assert.equal(othersLine([]), '');
});

test('the quiet line starts open when the open part is one of the others', () => {
  const { others } = splitParts(book);
  assert.equal(startsOpen(others, 'notes', ''), true);
  assert.equal(startsOpen(others, 'c1', ''), false);
  assert.equal(startsOpen(others, null, ''), false);
});

test('the quiet line opens when a search matches one of the others', () => {
  const { others } = splitParts(book);
  assert.equal(startsOpen(others, 'c1', 'ind'), true);
  assert.equal(startsOpen(others, 'c1', 'mars'), false);
  assert.equal(startsOpen(others, 'c1', '   '), false);
});

test('the contents comes first in the list, wherever the book prints it', () => {
  const late = [
    { id: 'pre', kind: 'chapter', title: 'Preface' },
    { id: 'tp', kind: 'front', title: 'Title page' },
    { id: 'toc', kind: 'front', title: 'Table of Contents' },
    { id: 'c1', kind: 'chapter', title: 'Chapter 1' },
  ];
  assert.deepEqual(splitParts(late).main.map((c) => c.id), ['toc', 'pre', 'c1']);
});
