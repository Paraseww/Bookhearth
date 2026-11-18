// Run with `npm test` (Node's built-in test runner; Node 22 strips the types).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { assignMarks, normalizeForMatch, splitByAnchors } from '../src/lib/issues.ts';

test('normalizeForMatch applies the reader clean-up to anchors', () => {
  assert.equal(normalizeForMatch('“Hello,” she’s  here now'), '"Hello," she\'s here now');
});

test('splitByAnchors marks one anchor', () => {
  assert.deepEqual(splitByAnchors('women are fromVenus today.', [{ key: 'a', anchor: 'fromVenus' }]), [
    'women are ',
    { key: 'a', text: 'fromVenus' },
    ' today.',
  ]);
});

test('splitByAnchors keeps reading order and skips overlaps', () => {
  const parts = splitByAnchors('The cafÃ© was here, together.Though late.', [
    { key: 'b', anchor: 'together.Though' },
    { key: 'a', anchor: 'cafÃ©' },
    { key: 'c', anchor: 'cafÃ© was' },
  ]);
  assert.deepEqual(parts, [
    'The ',
    { key: 'a', text: 'cafÃ©' },
    ' was here, ',
    { key: 'b', text: 'together.Though' },
    ' late.',
  ]);
});

test('splitByAnchors marks the same word twice', () => {
  const parts = splitByAnchors('cafÃ© and cafÃ©', [
    { key: 'a', anchor: 'cafÃ©' },
    { key: 'b', anchor: 'cafÃ©' },
  ]);
  assert.deepEqual(parts, [{ key: 'a', text: 'cafÃ©' }, ' and ', { key: 'b', text: 'cafÃ©' }]);
});

test('splitByAnchors matches anchors with curly quotes against cleaned text', () => {
  const parts = splitByAnchors('He said "fine,"and left.', [{ key: 'a', anchor: '“fine,”and' }]);
  assert.deepEqual(parts, ['He said ', { key: 'a', text: '"fine,"and' }, ' left.']);
});

test('splitByAnchors with no matches returns the text', () => {
  assert.deepEqual(splitByAnchors('plain text', [{ key: 'a', anchor: 'missing' }]), ['plain text']);
});

test('assignMarks gives each mark to the paragraph where it occurs, in order', () => {
  const paragraphs = ['Intro.', 'The cafÃ© opened.', 'Nothing here.', 'Another cafÃ© closed.'];
  const marks = [
    { key: 'a', anchor: 'cafÃ©' },
    { key: 'b', anchor: 'cafÃ©' },
    { key: 'c', anchor: 'not anywhere' },
  ];
  assert.deepEqual(assignMarks(paragraphs, marks), [[], [marks[0]], [], [marks[1]]]);
});

test('assignMarks falls back to earlier paragraphs', () => {
  const paragraphs = ['The cafÃ© opened.', 'women are fromVenus.'];
  const marks = [
    { key: 'a', anchor: 'fromVenus' },
    { key: 'b', anchor: 'cafÃ©' },
  ];
  assert.deepEqual(assignMarks(paragraphs, marks), [[marks[1]], [marks[0]]]);
});
