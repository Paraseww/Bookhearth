import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { AVATARS, ListenClock, favouriteWords, finishedLabel, listenedLabel, listenedText, profileLabel, progressWords, withFavourite } from '../src/lib/profile.ts';

const read = (p: string) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');

test('time listened is said in minutes, then hours', () => {
  assert.equal(listenedText(0), '0 min');
  assert.equal(listenedText(59), '0 min');
  assert.equal(listenedText(12 * 60 + 40), '12 min');
  assert.equal(listenedText(3600), '1 h');
  assert.equal(listenedText(2 * 3600 + 15 * 60), '2 h 15 min');
  assert.equal(listenedText(42 * 3600 + 59 * 60), '42 h');
});

test('one book, several books', () => {
  assert.equal(finishedLabel(0), 'books finished');
  assert.equal(finishedLabel(1), 'book finished');
  assert.equal(finishedLabel(7), 'books finished');
});

test('only the time the voice plays is counted', () => {
  const c = new ListenClock();
  c.run(1000, true, 0);
  c.run(2000, true, 1);
  c.run(4500, false, 3.5); // paused
  c.run(60_000, true, 3.5); // a pause counts nothing
  c.run(61_000, true, 4.5);
  assert.equal(c.take(), 4.5);
  assert.equal(c.take(), 0);
});

test('a voice that is still loading is not heard yet', () => {
  const c = new ListenClock();
  c.run(0, true, 0);
  c.run(1000, true, 0);
  c.run(2000, true, 0.25);
  assert.equal(c.take(), 0.25);
});

test('jumping around in the chapter adds only the time that passed', () => {
  const c = new ListenClock();
  c.run(0, true, 10);
  c.run(1000, true, 600);
  c.run(2000, true, 5);
  assert.equal(c.take(), 2);
});

test('a computer that slept while listening adds no hours, and a clock set back takes nothing away', () => {
  const c = new ListenClock();
  c.run(0, true, 0);
  c.run(8 * 3600_000, true, 8 * 3600);
  assert.equal(c.take(), 0);
  c.run(1000, true, 8 * 3600 + 1);
  assert.equal(c.take(), 0);
});

test('time that could not be saved is sent again, never more than an hour at once', () => {
  const c = new ListenClock();
  c.giveBack(30);
  assert.equal(c.take(), 30);
  c.giveBack(5000);
  assert.equal(c.take(), 3600);
  assert.equal(c.take(), 1400);
});

test('the profile button shows the name, and says when the AI needs a look', () => {
  const config = (configured: boolean) => ({ configured }) as never;
  assert.equal(profileLabel(config(true), 'Para'), 'Para');
  assert.equal(profileLabel(config(true), ''), 'Your profile');
  assert.equal(profileLabel(null, ''), 'Your profile');
  assert.equal(profileLabel(config(false), 'Para'), 'Check your AI');
});

test('the same twelve animals are drawn, offered and accepted', () => {
  const backend = readFileSync(new URL('../../backend/app/accounts.py', import.meta.url), 'utf8');
  const ids = AVATARS.map((a) => a.id);
  assert.equal(ids.length, 12);
  assert.ok(backend.includes(`AVATARS = (${ids.map((i) => `"${i}"`).join(', ')})`));
  for (const id of ids) assert.match(read('components/Avatar.tsx'), new RegExp(`^  ${id}: \\(`, 'm'), id);
});

test('one place for the AI: the welcome and the profile window share it', () => {
  for (const screen of ['Welcome', 'ProfileWindow']) assert.match(read(`components/${screen}.tsx`), /<AiSetup/);
  for (const old of ['ChooseAi', 'YourAi', 'YourAiButton']) assert.ok(!existsSync(new URL(`../src/components/${old}.tsx`, import.meta.url)), old);
  assert.match(read('app/page.tsx'), /<Welcome/);
  assert.match(read('app/page.tsx'), /<ProfileWindow/);
});

test('waiting for the voice is not listening', () => {
  assert.match(read('app/page.tsx'), /useListenedTime\(\(isPlaying && !streamWaiting && !voicesWait\) \|\| summaryListen === 'playing'/);
});

test('a new favourite goes first, adding it again changes nothing, and it can be taken out', () => {
  assert.deepEqual(withFavourite(['a'], 'b', true), ['b', 'a']);
  assert.deepEqual(withFavourite(['b', 'a'], 'a', true), ['b', 'a']);
  assert.deepEqual(withFavourite(['b', 'a'], 'b', false), ['a']);
  assert.deepEqual(withFavourite([], 'b', false), []);
});

test('a favourite says how far the reader is, in plain words', () => {
  assert.deepEqual([null, undefined, 0, 42, 'done' as const].map(progressWords), ['Not started', 'Not started', '0%', '42%', 'Finished']);
  assert.equal(favouriteWords(false), 'Add to favourites');
  assert.equal(favouriteWords(true), 'Take out of favourites');
});

test('the daily average stands beside the time listened, from the first seconds', () => {
  assert.equal(listenedLabel(0), 'listened');
  assert.equal(listenedLabel(39), 'listened · less than 1 min a day');
  assert.equal(listenedLabel(60), 'listened · about 1 min a day');
  assert.equal(listenedLabel(25 * 60 + 40), 'listened · about 25 min a day');
  assert.equal(listenedLabel(80 * 60), 'listened · about 1 h 20 min a day');
});
