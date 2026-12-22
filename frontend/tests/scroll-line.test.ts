import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { scrollShare } from '../src/lib/scrollLine.ts';

test('the line follows how far down the chapter the reader is', () => {
  assert.equal(scrollShare(0, 3000, 1000), 0);
  assert.equal(scrollShare(1000, 3000, 1000), 0.5);
  assert.equal(scrollShare(2000, 3000, 1000), 1);
  assert.equal(scrollShare(2600, 3000, 1000), 1); // overscroll
  assert.equal(scrollShare(-40, 3000, 1000), 0);
  assert.equal(scrollShare(0, 800, 1000), 0); // a short page never scrolls
});

test('the top bar draws the gold scroll line', () => {
  const code = readFileSync(new URL('../src/components/ReaderNavbar.tsx', import.meta.url), 'utf8');
  assert.match(code, /<ScrollLine \/>/);
});
