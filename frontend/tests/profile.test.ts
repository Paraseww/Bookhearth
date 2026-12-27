import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { AVATARS, ListenClock, finishedLabel, listenedText, profileLabel } from '../src/lib/profile.ts';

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
  c.run(1000, true);
  c.run(2000, true);
  c.run(4500, false); // paused
  c.run(60_000, true); // a pause counts nothing
  c.run(61_000, true);
  assert.equal(c.take(), 4.5);
  assert.equal(c.take(), 0);
});

test('a computer that slept while listening adds no hours, and a clock set back takes nothing away', () => {
  const c = new ListenClock();
  c.run(0, true);
  c.run(8 * 3600_000, true);
  assert.ok(c.take() <= 90);
  c.run(1000, true);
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
