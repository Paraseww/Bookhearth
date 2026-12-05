import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ReadingSpotTracker, savesReadingSpot, resumeAudioAt } from '../src/lib/readingSpot.ts';

const c = (para: number) => ({ para, snippet: `block ${para}`, fraction: para / 100 });

test('opening a chapter saves nothing until the reader scrolls', () => {
  const t = new ReadingSpotTracker();
  t.bandTop(c(0));
  assert.equal(t.take(), null);
});

test('after the reader scrolls, the block in the top band is saved once', () => {
  const t = new ReadingSpotTracker();
  t.moved();
  t.bandTop(c(5));
  assert.deepEqual(t.take(), c(5));
  t.bandTop(c(6));
  assert.equal(t.take(), null);
});

test('a jump to a resume spot saves that spot, not the block above it', () => {
  const t = new ReadingSpotTracker();
  t.jumped(c(12));
  t.bandTop(c(10));
  assert.deepEqual(t.take(), c(12));
});

test('scrolling after a jump saves where the reader scrolled', () => {
  const t = new ReadingSpotTracker();
  t.jumped(c(12));
  t.moved();
  t.bandTop(c(15));
  assert.deepEqual(t.take(), c(15));
});

test('no reading spot while this chapter\'s audio plays (the page follows the voice)', () => {
  assert.equal(savesReadingSpot('c2', 'c2'), false);
  assert.equal(savesReadingSpot('c1', 'c2'), true);
  assert.equal(savesReadingSpot(null, 'c2'), true);
});

test('Continue resumes the audio where listening stopped in that chapter, whatever spot is newest', () => {
  const audio = { chapter_id: 'c2', para: 20, snippet: '', percent: 40, at: 1, audio_s: 315 };
  assert.equal(resumeAudioAt({ best: 40, audio }, 'c2'), 315);
  assert.equal(resumeAudioAt({ best: 40, audio }, 'c3'), null);
  assert.equal(resumeAudioAt({ best: 40, audio: { ...audio, audio_s: undefined } }, 'c2'), null);
  assert.equal(resumeAudioAt(undefined, 'c2'), null);
});
