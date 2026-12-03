import { test } from 'node:test';
import assert from 'node:assert/strict';
import { leadingTitleBlocks } from '../src/lib/titleLines.ts';

const body = 'In the ancient city of London, on a certain autumn day, a boy was born.';

test('a title split over two blocks ("I" then its name) is counted', () => {
  const blocks = ['I', 'The Birth of the Prince and the Pauper', body];
  assert.equal(leadingTitleBlocks(blocks, 'I: The Birth of the Prince and the Pauper'), 2);
});

test('a title in one block, in any case or punctuation, is counted', () => {
  assert.equal(leadingTitleBlocks(['Chapter 3: The Storm', body], 'Chapter 3: The Storm'), 1);
  assert.equal(leadingTitleBlocks(['PREFACE', body], 'Preface'), 1);
});

test('a bare number title that Echo calls "Chapter XI" is counted', () => {
  assert.equal(leadingTitleBlocks(['XI', body], 'Chapter XI'), 1);
  assert.equal(leadingTitleBlocks(['Chapter XI', body], 'Chapter XI'), 1);
});

test('nothing is removed when the opening blocks only partly match the title', () => {
  assert.equal(leadingTitleBlocks(['I', body], 'I: The Birth of the Prince and the Pauper'), 0);
  assert.equal(leadingTitleBlocks(['The Birth', body], 'The Birth of the Prince'), 0);
});

test('body text that happens to start like the title is never removed', () => {
  assert.equal(leadingTitleBlocks([body], 'In the ancient city'), 0);
  assert.equal(leadingTitleBlocks([], 'Preface'), 0);
  assert.equal(leadingTitleBlocks(['Preface', body], ''), 0);
});

test('only the first few blocks are looked at', () => {
  assert.equal(leadingTitleBlocks(['A', 'B', 'C', 'D', 'E', body], 'A B C D E'), 0);
  assert.equal(leadingTitleBlocks(['A', 'B', 'C', body], 'A B C'), 3);
});

test('a chapter number printed before a title that does not carry it is counted too', () => {
  assert.equal(leadingTitleBlocks(['I', 'The Science of Psychology', body], 'The Science of Psychology'), 2);
  assert.equal(leadingTitleBlocks(['12', 'Descriptive Statistics', body], 'Descriptive Statistics'), 2);
  assert.equal(leadingTitleBlocks(['Chapter 3', 'The Storm', body], 'The Storm'), 2);
});

test('a lone number is never removed without the title after it', () => {
  assert.equal(leadingTitleBlocks(['I', body], 'The Science of Psychology'), 0);
  assert.equal(leadingTitleBlocks(['I', 'Puddleby'], 'The Science of Psychology'), 0);
});

test('"Contents" is the title of a part called "Table of Contents"', () => {
  assert.equal(leadingTitleBlocks(['Contents', 'Acknowledgements'], 'Table Of Contents'), 1);
});
