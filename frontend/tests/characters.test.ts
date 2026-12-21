import { test } from 'node:test';
import assert from 'node:assert/strict';
import { charactersNote } from '../src/lib/characters.ts';

test('voices off: the narrator reads everything', () => {
  assert.equal(charactersNote(0, false, true), 'One voice reads the whole story.');
});

test('no characters yet: when they will come', () => {
  assert.equal(charactersNote(0, true, true), 'The characters’ voices will be ready soon. Just keep reading.');
  assert.equal(charactersNote(0, true, false), 'Press “Prepare this chapter with Claude” below to give the characters their own voices.');
});

test('characters known: no note', () => {
  assert.equal(charactersNote(3, true, true), null);
});
