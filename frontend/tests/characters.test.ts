import { test } from 'node:test';
import assert from 'node:assert/strict';
import { charactersNote } from '../src/lib/characters.ts';

test('voices off: the narrator reads everything', () => {
  assert.equal(charactersNote(0, false, true), 'Character voices are off: the narrator reads everything.');
});

test('no characters yet: when they will come', () => {
  assert.equal(charactersNote(0, true, true), 'Echo finds who speaks once a chapter has been open 30 seconds.');
  assert.equal(charactersNote(0, true, false), 'Use “Prepare this chapter with Claude” to find who speaks.');
});

test('characters known: no note', () => {
  assert.equal(charactersNote(3, true, true), null);
});
