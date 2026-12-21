import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { clock, timeLeft, voiceChip } from '../src/lib/audioBar.ts';

// The listening bar as a centred player (user picked mockup A, 2026-12-21).
test('clock shows m:ss, and a dash before the audio is known', () => {
  assert.equal(clock(0), '0:00');
  assert.equal(clock(252.7), '4:12');
  assert.equal(clock(3725), '62:05');
  assert.equal(clock(NaN), '–:––');
  assert.equal(clock(Infinity), '–:––');
});

test('time left counts down from the end, a dash while the length is unknown', () => {
  assert.equal(timeLeft(252, 652), '−6:40');
  assert.equal(timeLeft(700, 652), '−0:00');
  assert.equal(timeLeft(0, 0), '–:––');
  assert.equal(timeLeft(10, NaN), '–:––');
});

test('the voice chip names the voice in one word', () => {
  assert.equal(voiceChip('cinematic'), 'Characters');
  assert.equal(voiceChip('narrator'), 'Narrator');
});

test('the bar has 15-second skips, one seek line and no second progress line', () => {
  const code = readFileSync(new URL('../src/components/ReaderAudioRibbon.tsx', import.meta.url), 'utf8');
  assert.match(code, /aria-label="Back 15 seconds"/);
  assert.match(code, /aria-label="Forward 15 seconds"/);
  assert.ok(!code.includes('ReaderProgressFooter'), 'the old progress line is gone');
  assert.ok(!code.includes('· </span>'), 'no "Character voices · Voice" label');
});
