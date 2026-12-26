import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { earnedLastChapter } from '../src/lib/bookEnd.ts';

// The last chapter's opening lights up once per book (user picked mockup A, 2026-12-26).
const book = [
  { id: 'f', kind: 'front' },
  { id: 'c1', kind: 'chapter' },
  { id: 'c2', kind: 'chapter' },
  { id: 'c3', kind: 'chapter' },
  { id: 'c4', kind: 'chapter' },
  { id: 'notes', kind: 'back' },
];
const source = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8');

test('a reader who read most of the book gets it on the last chapter only', () => {
  const read = { c1: 1, c2: 0.9, c3: 0.7, c4: 0 };
  assert.equal(earnedLastChapter(book, 'c4', read), true);
  assert.equal(earnedLastChapter(book, 'c3', read), false);
  assert.equal(earnedLastChapter(book, 'notes', read), false);
});

test('one skipped chapter is forgiven, jumping ahead is not', () => {
  assert.equal(earnedLastChapter(book, 'c4', { c1: 1, c2: 0, c3: 1 }), true);
  assert.equal(earnedLastChapter(book, 'c4', { c1: 1, c2: 0.1, c3: 0 }), false);
  assert.equal(earnedLastChapter(book, 'c4', {}), false);
});

test('not for someone already well into the last chapter, nor for a very short book', () => {
  assert.equal(earnedLastChapter(book, 'c4', { c1: 1, c2: 1, c3: 1, c4: 0.6 }), false);
  assert.equal(earnedLastChapter(book.slice(0, 3), 'c2', { c1: 1 }), false);
});

test('it waits for the chapter text and is remembered only once it really played', () => {
  const page = source('../src/app/page.tsx');
  assert.match(page, /endingInfo && bookId && !seenEnding\(lastChapterSeen, bookId\)/);
  assert.match(page, /onLastChapterPlayed=\{handleLastChapterPlayed\}/);
});

test('with reduced motion nothing moves: no sparks, no growing lines', () => {
  const css = source('../src/app/globals.css');
  const still = css.slice(css.indexOf('/* The last chapter'));
  assert.match(still, /prefers-reduced-motion: reduce\) \{\s*\.echo-last-spark \{ display: none; \}/);
});
