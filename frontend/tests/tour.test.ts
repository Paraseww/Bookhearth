import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { clock, footText, turnPages, wordAt } from '../src/lib/tour.ts';
import { LISTEN_WORDS, VOICES_WORDS } from '../src/lib/tourClips.ts';

const read = (p: string) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');

test('the word being said is found, also in the pause before it, and none after the end', () => {
  assert.equal(wordAt(LISTEN_WORDS, -1), -1);
  assert.equal(wordAt(LISTEN_WORDS, 0), 0);
  assert.equal(LISTEN_WORDS[wordAt(LISTEN_WORDS, 1000)].text, 'sweetest,');
  assert.equal(LISTEN_WORDS[wordAt(LISTEN_WORDS, 4700)].text, 'The');
  assert.equal(wordAt(LISTEN_WORDS, 99_000), -1);
});

test('the words of both voices follow each other, and each part has one speaker', () => {
  for (const words of [LISTEN_WORDS, VOICES_WORDS]) {
    words.forEach((w, i) => {
      assert.ok(w.to > w.from, w.text);
      if (i) assert.ok(w.from >= words[i - 1].to && [0, 1].includes(w.part - words[i - 1].part), w.text);
    });
  }
  const speakers = new Map<number, Set<unknown>>();
  for (const w of VOICES_WORDS) speakers.set(w.part, (speakers.get(w.part) ?? new Set()).add(w.who));
  for (const s of speakers.values()) assert.equal(s.size, 1);
  assert.deepEqual(new Set(VOICES_WORDS.map((w) => w.who)), new Set(['alice', 'narrator', 'cat']));
});

test('the voices ship with Echo', () => {
  for (const name of ['listen', 'voices']) {
    assert.ok(existsSync(new URL(`../public/tour/${name}.ogg`, import.meta.url)), name);
    assert.match(read('components/TourPages.tsx'), new RegExp(`/tour/${name}\\.ogg`));
  }
});

test('the time, the page number and the turning leaf', () => {
  assert.deepEqual([-5, 0, 7400, 61_000].map(clock), ['0:00', '0:00', '0:07', '1:01']);
  assert.deepEqual([footText(1, false), footText(7, false), footText(8, false), footText(6, true)], ['1 of 7', '7 of 7', 'Last step', '6 of 6']);
  assert.deepEqual(turnPages(2, 3), { left: 2, right: 3, back: false });
  assert.deepEqual(turnPages(7, 1), { left: 1, right: 7, back: true });
});

test('only a new reader gets the tour by itself; it can be seen again from the profile', () => {
  assert.match(read('components/Welcome.tsx'), /useState\(!profile\.saved\)/);
  assert.match(read('components/Welcome.tsx'), /useState\(isNew \? 1 : AI_PAGE\)/);
  assert.match(read('components/ProfileWindow.tsx'), /See the tour again/);
  assert.match(read('app/page.tsx'), /<TourAgain/);
});

test('the colours can be chosen on every window of the tour', () => {
  assert.match(read('components/Storybook.tsx'), /<TourColours/);
});

test('the characters in the tour are not avatars that readers choose', () => {
  assert.doesNotMatch(read('components/TourPortraits.tsx'), /<Avatar/);
});

test('the book fills the window, with no border around it (user picked A, 2026-12-27)', () => {
  const book = read('app/tour.css').match(/^\.tour-book \{[^}]*\}/m)?.[0] ?? '';
  assert.match(book, /inset: 0/);
  assert.doesNotMatch(book, /border|shadow/);
});

test('the first window shows the logo', () => {
  const pages = readFileSync(new URL('../src/components/TourPages.tsx', import.meta.url), 'utf8');
  assert.match(pages, /const HelloPicture[^;]*<EchoLogo className="tour-logo" \/>/);
});
