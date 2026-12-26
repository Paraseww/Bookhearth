import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DEFAULT_PACE, learnPace, parsePace, spokenWords, voiceSeconds, voiceWait } from '../src/lib/summaryVoice.ts';

const read = (p: string) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');
const summary = { quick_summary: 'one two three four', key_takeaways: ['five six', 'seven'] };

test('what the narrator says: the summary, "Key points", each point', () => {
  assert.equal(spokenWords(summary), 9);
  assert.equal(spokenWords({ quick_summary: 'one two', key_takeaways: [] }), 2);
});

test('the time to prepare the voice follows the words and this computer', () => {
  assert.equal(voiceSeconds(250, DEFAULT_PACE, false), 60); // measured: 60 s for 252 words
  assert.equal(voiceSeconds(250, DEFAULT_PACE, true), 70); // the voice itself starts first (measured: 8 s)
  assert.equal(voiceSeconds(250, DEFAULT_PACE / 3, false), 20);
  assert.equal(voiceSeconds(5, DEFAULT_PACE, false), 5);
});

test('it learns from a real wait, and not from a saved voice that comes at once', () => {
  assert.equal(learnPace(0.1, 250, 50, false).toFixed(3), '0.150'); // half way: one slow moment does not decide
  assert.equal(learnPace(0.1, 250, 58, true).toFixed(3), '0.150'); // starting the voice is not its pace
  assert.equal(learnPace(0.1, 250, 0.4, false), 0.1);
  assert.equal(learnPace(0.1, 20, 30, false), 0.1); // too short to tell
  assert.equal(learnPace(0.1, 250, 9999, false), 0.1); // the computer slept: not believed
});

test('a saved pace that makes no sense is not used', () => {
  assert.equal(parsePace('0.2'), 0.2);
  for (const bad of [null, '', 'x', '-1', '0', '50']) assert.equal(parsePace(bad), DEFAULT_PACE);
});

test('the words while it is prepared', () => {
  assert.equal(voiceWait(0, 70).text, 'The voice will be ready in about a minute');
  assert.equal(voiceWait(0, 25).text, 'The voice will be ready in about 25 seconds');
  assert.equal(voiceWait(22, 25).text, 'Almost ready…');
  assert.equal(voiceWait(60, 25).text, 'Taking a little longer than usual…');
});

test('the summary has its own highlight, drawn as the chapter is', () => {
  const css = read('app/globals.css');
  assert.match(css, /::highlight\(echo-summary-sentence\)/);
  assert.match(css, /::highlight\(echo-summary-word\)/);
  assert.match(read('components/ReaderCanvas.tsx'), /buildReadAlong\(/);
  assert.match(read('components/ReaderNotesDrawer.tsx'), /useSummaryReadAlong\(/);
});
