import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { REWARDS, STAMPS, comesFromABook, dayText, nextUp, progressText, stampById, toGoText } from '../src/lib/achievements.ts';

const read = (file: string) => readFileSync(new URL(`../src/${file}`, import.meta.url), 'utf8');
const p = (id: string, now: number, goal: number, at: number | null = null) => ({ id, now, goal, at });

test('the same achievements and rewards as the backend', () => {
  const backend = readFileSync(new URL('../../backend/app/services/achievements.py', import.meta.url), 'utf8');
  const listed = backend.slice(backend.indexOf('ACHIEVEMENTS = {'), backend.indexOf('REWARDS'));
  assert.deepEqual([...listed.matchAll(/"(\w+)": \(/g)].map((m) => m[1]), STAMPS.map((s) => s.id));
  assert.ok(backend.includes(`REWARDS = {${REWARDS.map((r) => `"${r.id}": "${r.stamp}"`).join(', ')}}`));
  for (const r of REWARDS) assert.match(read('components/Avatar.tsx'), new RegExp(`^  ${r.id}: \\(`, 'm'));
});

test('what is still to do, in plain words', () => {
  assert.equal(progressText(stampById('hour_10')!, p('hour_10', 7.9, 10)), '7 of 10');
  assert.equal(progressText(stampById('explorer')!, p('explorer', 3, 5)), '3 of 5 authors');
  assert.equal(progressText(stampById('night_owl')!, p('night_owl', 0, 1)), 'Listen after midnight');
  assert.equal(toGoText(stampById('hour_10')!, p('hour_10', 6.2, 10)), '4 hours to go');
  assert.equal(toGoText(stampById('hour_1')!, p('hour_1', 0.6, 1)), '24 min to go');
  assert.equal(toGoText(stampById('hour_1')!, p('hour_1', 0.9999, 1)), '1 min to go');
  assert.equal(toGoText(stampById('book_5')!, p('book_5', 4, 5)), '1 book to go');
  assert.equal(toGoText(stampById('note_taker')!, p('note_taker', 8, 10)), '2 notes to go');
});

test('the nearest one comes next; a new reader starts with the first book', () => {
  const fresh = [p('book_1', 0, 1), p('hour_1', 0, 1), p('night_owl', 0, 1)];
  assert.equal(nextUp(fresh)?.stamp.id, 'book_1');
  assert.equal(nextUp([p('book_1', 1, 1, 5), p('book_5', 1, 5), p('hour_10', 7, 10)])?.stamp.id, 'hour_10');
  assert.equal(nextUp([p('book_1', 1, 1, 5), p('night_owl', 0, 1)]), null);
});

test('the day has its year only when it was another year', () => {
  const at = new Date(2026, 11, 19, 12).getTime() / 1000;
  assert.equal(dayText(at, new Date(2026, 11, 27)), '19 December');
  assert.equal(dayText(at, new Date(2027, 0, 2)), '19 December 2026');
});

test('"The End" shows only what a finished book brought', () => {
  assert.deepEqual(STAMPS.filter((s) => comesFromABook(s.id)).map((s) => s.id), ['book_1', 'book_5', 'book_10', 'book_25', 'long_journey', 'explorer']);
});
