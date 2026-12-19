import { test } from 'node:test';
import assert from 'node:assert/strict';
import { VOICES_WAIT_TEXT, stillWaitingForVoices } from '../src/lib/listenStream.ts';

test('the wait note stays until the voice starts, ends, fails or the session is gone', () => {
  assert.equal(stillWaitingForVoices(true, 'starting'), true);
  assert.equal(stillWaitingForVoices(true, 'waiting'), true);
  for (const s of ['playing', 'done', 'error', 'gone'] as const) assert.equal(stillWaitingForVoices(true, s), false);
  assert.equal(stillWaitingForVoices(false, 'starting'), false);
});

test('the wait note says what is happening, in plain words', () => {
  assert.equal(VOICES_WAIT_TEXT, 'Getting the character voices ready…');
});
