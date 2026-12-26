import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { summarySeconds, summaryWait, takesAbout } from '../src/lib/summaryWait.ts';
import { SPEEDS, nextSpeed } from '../src/lib/speeds.ts';

const read = (p: string) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');

test('one answer for nearly every chapter; only a huge one takes longer', () => {
  assert.equal(summarySeconds(1500), 20);
  assert.equal(summarySeconds(18000), 20); // still one answer (measured: 11 to 22 s)
  assert.equal(summarySeconds(26562), 20); // the longest real chapter (measured: 10 s Claude, 12 s ChatGPT)
  assert.equal(summarySeconds(36000), 45); // read in 3 parts at once, then summed up
  assert.ok(summarySeconds(60000) > summarySeconds(36000));
  assert.equal(summarySeconds(undefined), 20);
});

test('told in plain words, before it starts', () => {
  assert.equal(takesAbout(15), 'Takes about 15 seconds');
  assert.equal(takesAbout(60), 'Takes about a minute');
  assert.equal(takesAbout(110), 'Takes about 2 minutes');
});

test('while it is made: the time left goes down, and never reaches a false zero', () => {
  assert.deepEqual(summaryWait(0, 40), { text: 'About 40 seconds left', share: 0 });
  assert.equal(summaryWait(12, 40).text, 'About 30 seconds left');
  assert.equal(summaryWait(33, 40).text, 'About 10 seconds left');
  assert.equal(summaryWait(38, 40).text, 'Almost ready…');
  assert.equal(summaryWait(59, 40).text, 'Almost ready…');
  assert.equal(summaryWait(61, 40).text, 'Taking a little longer than usual…');
  assert.ok(summaryWait(500, 40).share < 1);
  assert.equal(summaryWait(5, 100).text, 'About 2 minutes left');
});

test('the speed button goes round, also from a speed it does not know', () => {
  assert.equal(nextSpeed(1), 1.25);
  assert.equal(nextSpeed(SPEEDS[SPEEDS.length - 1]), SPEEDS[0]);
  assert.equal(nextSpeed(3), SPEEDS[0]);
});

test('both players use the same speeds, and the summary has its own button', () => {
  assert.match(read('components/ReaderAudioRibbon.tsx'), /nextSpeed\(playbackRate\)/);
  assert.match(read('components/ReaderNotesDrawer.tsx'), /Summary speed/);
  assert.match(read('app/page.tsx'), /summaryRate \?\? listenRate/);
});
