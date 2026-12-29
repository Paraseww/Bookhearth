import { test } from 'node:test';
import assert from 'node:assert/strict';
import { stillWaitingForVoices, voicesWait } from '../src/lib/listenStream.ts';

test('the wait note stays until the voice starts, ends, fails or the session is gone', () => {
  assert.equal(stillWaitingForVoices(true, 'starting'), true);
  assert.equal(stillWaitingForVoices(true, 'waiting'), true);
  for (const s of ['playing', 'done', 'error', 'gone'] as const) assert.equal(stillWaitingForVoices(true, s), false);
  assert.equal(stillWaitingForVoices(false, 'starting'), false);
});

// One short text and the bar's own line filling (user picked "one gold line", 2026-12-29).
test('the wait note says how long, in plain words', () => {
  const when = (left: number) => voicesWait(left, 180).when;
  assert.equal(when(150), 'ready in about 3 minutes');
  assert.equal(when(95), 'ready in about 2 minutes');
  assert.equal(when(70), 'ready in about a minute');
  assert.equal(when(59), 'ready in about 50 seconds');
  assert.equal(when(21), 'ready in about 20 seconds');
  assert.equal(when(12), 'almost ready');
  assert.equal(when(-5), 'almost ready');
});

test('the line fills with the time, but only the voice itself ends it', () => {
  assert.equal(voicesWait(180, 180).share, 0);
  assert.equal(voicesWait(90, 180).share, 0.5);
  assert.equal(voicesWait(0, 180).share, 0.95);
  assert.equal(voicesWait(-60, 180).share, 0.95);
  assert.equal(voicesWait(200, 180).share, 0);
});

test('without an estimate it promises no time and the line only moves', () => {
  assert.deepEqual(voicesWait(null, null), { when: 'getting ready', share: null });
  assert.equal(voicesWait(0, 0).share, null);
});
