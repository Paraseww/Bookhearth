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

// While waiting, the note takes turns between what is happening and roughly how long is left (user, 2026-12-21).
import { voicesWaitLines, timeToGo } from '../src/lib/listenStream.ts';

test('time to go in plain words', () => {
  assert.equal(timeToGo(150), 'About 3 more minutes. Thanks for being patient.');
  assert.equal(timeToGo(95), 'About 2 more minutes. Thanks for being patient.');
  assert.equal(timeToGo(70), 'About a minute to go. Thanks for being patient.');
  assert.equal(timeToGo(44), 'About 40 more seconds…');
  assert.equal(timeToGo(21), 'About 20 more seconds…');
  assert.equal(timeToGo(12), 'Almost ready…');
  assert.equal(timeToGo(-5), 'Almost ready…');
});

test('the lines the note takes turns with', () => {
  assert.deepEqual(voicesWaitLines(70), [VOICES_WAIT_TEXT, 'About a minute to go. Thanks for being patient.']);
  assert.deepEqual(voicesWaitLines(null), [VOICES_WAIT_TEXT]);
});
