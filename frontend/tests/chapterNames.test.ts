import test from 'node:test';
import assert from 'node:assert/strict';
import { isOnlyNumber, openingName } from '../src/lib/chapterHead.ts';

test('the name under "Chapter Three" is the title without its number', () => {
  assert.equal(openingName('CHAPTER I. Down the Rabbit-Hole', 1), 'Down the Rabbit-Hole');
  assert.equal(openingName('Chapter 3: Something', 3), 'Something');
  assert.equal(openingName('Chapter Three - Something', 3), 'Something');
  assert.equal(openingName('II: Tom’s Early Life', 2), 'Tom’s Early Life');
  assert.equal(openingName('The Pool', 2), 'The Pool');
  assert.equal(openingName('Chapter 4 The Pool', 4), 'The Pool');
  assert.equal(openingName('CHAPTER XXXVIII—CONCLUSION', 38), 'CONCLUSION');
});

test('a title that is only a number never leaves a lonely dot', () => {
  for (const title of ['CHAPTER III.', 'Chapter III', 'Chapter 3:', 'chapter three.']) assert.equal(openingName(title, 3), 'Chapter 3');
});

test('a title that only repeats the chapter number is found', () => {
  for (const title of ['CHAPTER III.', 'Chapter 3', 'III.', '3', 'Chapter Three']) assert.equal(isOnlyNumber(title, 3), true, title);
  for (const title of ['Letter 3', 'CHAPTER IV.', 'Three', 'Chapter 3: Something', '']) assert.equal(isOnlyNumber(title, 3), false, title);
});
