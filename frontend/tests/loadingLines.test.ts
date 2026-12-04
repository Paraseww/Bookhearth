import { test } from 'node:test';
import assert from 'node:assert/strict';
import { LOADING_LINES, SCANNED_LINE, loadingLine } from '../src/lib/loadingLines.ts';

test('there are eight lines and every one is short', () => {
  assert.equal(LOADING_LINES.length, 8);
  for (const line of LOADING_LINES) assert.ok(line.length <= 48, line);
});

test('page numbers come from the chapter and walk through its pages', () => {
  const first = loadingLine(0, [24, 30], false);
  assert.equal(first, 'Reading page 24, line by line…');
  const pages = new Set<string>();
  for (let i = 0; i < 64; i++) {
    const m = loadingLine(i, [24, 30], false).match(/page (\d+)/);
    if (m) pages.add(m[1]);
  }
  for (const p of pages) assert.ok(Number(p) >= 24 && Number(p) <= 30);
  assert.ok(pages.size > 1);
});

test('lines rotate in order and wrap around', () => {
  assert.equal(loadingLine(1, [1, 1], false), LOADING_LINES[1]);
  assert.equal(loadingLine(8, [1, 1], false), loadingLine(0, [1, 1], false));
});

test('scanned chapters say so every third line', () => {
  assert.equal(loadingLine(2, [5, 9], true), SCANNED_LINE);
  assert.notEqual(loadingLine(1, [5, 9], true), SCANNED_LINE);
});

test('no pages known (an EPUB section) never shows a page number', () => {
  for (let i = 0; i < 8; i++) assert.ok(!/\{p\}|page \d|NaN|undefined/.test(loadingLine(i, null, false)));
});
