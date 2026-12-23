import { test } from 'node:test';
import assert from 'node:assert/strict';
import { charactersNote } from '../src/lib/characters.ts';

test('voices off: the narrator reads everything', () => {
  assert.equal(charactersNote(0, false, true, 'Claude'), 'One voice reads the whole story.');
});

test('no characters yet: when they will come', () => {
  assert.equal(charactersNote(0, true, true, 'Claude'), 'The characters’ voices will be ready soon. Just keep reading.');
  assert.equal(charactersNote(0, true, false, 'ChatGPT'), 'Press “Prepare this chapter with ChatGPT” below to give the characters their own voices.');
});

test('characters known: no note', () => {
  assert.equal(charactersNote(3, true, true, 'Claude'), null);
});
