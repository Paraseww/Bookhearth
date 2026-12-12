import { test } from 'node:test';
import assert from 'node:assert/strict';
import { listenFromDecision, type Word } from '../src/lib/readalong.ts';

// The session started at block 2; its words are on the session timeline (0 = block 2's first word).
const paras = ['Chapter One', 'It was a dark night.', 'Then the rain came down.', 'It fell all night long.', 'Morning came.'];
const words: Word[] = [
  [0, 300, 'Then'], [300, 500, 'the'], [500, 900, 'rain'], [900, 1200, 'came'], [1200, 1600, 'down'],
  [2000, 2200, 'It'], [2200, 2500, 'fell'], [2500, 2700, 'all'], [2700, 3000, 'night'], [3000, 3400, 'long'],
];
const session = { startBlock: 2, madeUntilMs: 3600 };

test('test_listen_from_inside_made_audio_seeks', () => {
  assert.deepEqual(listenFromDecision(words, paras, 3, session), { seekMs: 1850 });
  // The start block itself: a breath before its first word, never below 0.
  assert.deepEqual(listenFromDecision(words, paras, 2, session), { seekMs: 0 });
});

test('test_listen_from_outside_made_audio_starts_session', () => {
  // Before the session's start block.
  assert.deepEqual(listenFromDecision(words, paras, 1, session), { newSession: true });
  assert.deepEqual(listenFromDecision(words, paras, 0, session), { newSession: true });
  // After what is made (block 4's words have not arrived).
  assert.deepEqual(listenFromDecision(words, paras, 4, session), { newSession: true });
  // Nothing made yet.
  assert.deepEqual(listenFromDecision([], paras, 3, session), { newSession: true });
});
