import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SleepTimer, parseSleep, sleepLabel } from '../src/lib/sleepTimer.ts';
import { sizeText } from '../src/lib/storageText.ts';

const MIN = 60_000;
/** Plays for `minutes`, looked at every second; the time it was told to stop, or null. */
function play(t: SleepTimer, from: number, minutes: number): number | null {
  for (let now = from; now <= from + minutes * MIN; now += 1000) if (t.run(now, true)) return now;
  t.run(from + minutes * MIN, false);
  return null;
}

test('off never stops the voice', () => {
  const t = new SleepTimer(0);
  assert.equal(play(t, 0, 300), null);
  assert.equal(t.minutesLeft(), null);
});

test('stops the voice after the chosen time', () => {
  assert.equal(play(new SleepTimer(15), 0, 60), 15 * MIN);
});

test('a short pause holds the time, a long one starts it again', () => {
  const t = new SleepTimer(30);
  assert.equal(play(t, 0, 20), null);
  assert.equal(t.minutesLeft(), 10);
  assert.equal(play(t, 25 * MIN, 30), 35 * MIN);
  const later = new SleepTimer(30);
  play(later, 0, 20);
  assert.equal(play(later, 600 * MIN, 60), 630 * MIN);
});

test('a choice for tonight does not change the usual one', () => {
  const t = new SleepTimer(0);
  t.choose(15);
  assert.equal(play(t, 0, 60), 15 * MIN);
  assert.equal(t.minutes, 0);
  const u = new SleepTimer(30);
  u.choose(0);
  assert.equal(play(u, 0, 120), null);
});

test('pressing play after it stopped gives the full time again', () => {
  const t = new SleepTimer(15);
  play(t, 0, 60);
  assert.equal(play(t, 16 * MIN, 60), 31 * MIN);
});

test('choosing while the voice plays counts from now', () => {
  const t = new SleepTimer(0);
  t.run(0, true);
  for (let now = 0; now < 40 * MIN; now += 1000) t.run(now, true);
  t.choose(15);
  assert.equal(play(t, 40 * MIN, 60), 55 * MIN - 1000);
});

test('a computer that slept does not use up the time', () => {
  const t = new SleepTimer(15);
  t.run(0, true);
  assert.equal(t.run(480 * MIN, true), false);
  assert.equal(t.minutesLeft(), 15);
});

test('saved choices: only the ones on screen', () => {
  assert.equal(parseSleep('30'), 30);
  for (const bad of [null, '', '7', 'x', '-15']) assert.equal(parseSleep(bad), 0);
  assert.deepEqual([0, 15].map(sleepLabel), ['Off', '15 min']);
});

test('space in words', () => {
  assert.equal(sizeText(0), 'less than 1 MB');
  assert.equal(sizeText(970 * 1024 ** 2), '970 MB');
  assert.equal(sizeText(1.25 * 1024 ** 3), '1.3 GB');
});
