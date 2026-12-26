import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { downloadLine, downloadOffer } from '../src/lib/ai.ts';

const read = (p: string) => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');
const state = (more: object) => ({ can_download: true, phase: 'downloading', done_bytes: 0, total_bytes: 209_374_184, disk_bytes: 600_000_000, seconds_left: null, message: '', ...more }) as never;

test('the size is said before anything is downloaded', () => {
  assert.equal(downloadOffer(state({ phase: 'idle' })), 'One-time download, about 210 MB. It takes about 600 MB on your computer.');
  assert.equal(downloadOffer(state({ phase: 'idle', total_bytes: 367_634_080, disk_bytes: 367_634_080 })), 'One-time download, about 370 MB.');
});

test('how far the download is, and how long it still takes', () => {
  assert.equal(downloadLine(state({ done_bytes: 1_000_000 })), '1 of 209 MB');
  assert.equal(downloadLine(state({ done_bytes: 104_000_000, seconds_left: 130 })), '104 of 209 MB, about 3 minutes left');
  assert.equal(downloadLine(state({ done_bytes: 190_000_000, seconds_left: 20 })), '190 of 209 MB, less than a minute left');
  assert.equal(downloadLine(state({ done_bytes: 150_000_000, seconds_left: 60 })), '150 of 209 MB, about 1 minute left');
  assert.equal(downloadLine(state({ phase: 'checking', done_bytes: 209_374_184 })), 'Checking the download…');
});

test('both screens offer the download for a missing program', () => {
  for (const p of ['components/ChooseAi.tsx', 'components/YourAi.tsx']) assert.match(read(p), /<GetProgram /);
  const get = read('components/GetProgram.tsx');
  assert.match(get, /role="progressbar"/);
  assert.match(get, />\s*Cancel\s*</);
});
