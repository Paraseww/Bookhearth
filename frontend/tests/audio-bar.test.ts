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

// Long titles slide to show their end on hover, instead of "…" (user, 2026-12-22).
import { slideMs } from '../src/lib/audioBar.ts';

test('a long title slides at a calm, steady speed', () => {
  assert.equal(slideMs(0), 0);
  assert.equal(slideMs(40), 1600);   // short distances still take a moment
  assert.equal(slideMs(200), 5000);  // 40 px a second
  assert.equal(slideMs(2000), 12000); // never longer than 12 s
});

test('the bar titles slide instead of ending in "…"', () => {
  const code = readFileSync(new URL('../src/components/ReaderAudioRibbon.tsx', import.meta.url), 'utf8');
  const nowPlaying = code.slice(code.indexOf('const NowPlaying'), code.indexOf('const SkipIcon'));
  assert.ok(!nowPlaying.includes('truncate'), 'no "…" on the titles');
  assert.match(nowPlaying, /SlideText/);
  const css = readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /@keyframes echo-slide/);
});

test('the voices button shows only its word, no dropdown arrow (user, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/ReaderAudioRibbon.tsx', import.meta.url), 'utf8');
  assert.ok(!code.includes('▾'));
});

test('the listening bar has a next-chapter button after the skip buttons (user picked D, 2026-12-22)', () => {
  const code = readFileSync(new URL('../src/components/ReaderAudioRibbon.tsx', import.meta.url), 'utf8');
  assert.match(code, /aria-label=\{`Next chapter: \$\{nextChapter\.title\}`\}/);
  assert.ok(code.indexOf('Next chapter:') > code.indexOf('Forward 15 seconds'), 'after the forward button');
  const page = readFileSync(new URL('../src/app/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /onNextChapter=\{handleNextChapter\}/);
});
