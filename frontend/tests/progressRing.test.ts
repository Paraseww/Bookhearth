import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ringProgress, hintWithProgress } from '../src/lib/reading.ts';
import { coverTitleBox, bookSize, estimateTitleLines, TITLE_LINE_HEIGHT, TITLE_RESCUE_MIN_PX, RING_SHARE } from '../src/lib/shelf.ts';

test('no ring for a book not started; the share read while reading; done at the end', () => {
  assert.equal(ringProgress(undefined), null);
  assert.equal(ringProgress({ best: 0 }), 0);
  assert.equal(ringProgress({ best: 44.6 }), 45);
  assert.equal(ringProgress({ best: 99.2 }), 99);
  assert.equal(ringProgress({ best: 99.6 }), 'done');
  assert.equal(ringProgress({ best: 100 }), 'done');
});

test('the hover text names the chapter and the share read', () => {
  assert.equal(hintWithProgress('Chapter 7 of 14', 45), 'Chapter 7 of 14 · 45% read');
  assert.equal(hintWithProgress(undefined, 45), '45% read');
  assert.equal(hintWithProgress('Chapter 14 of 14', 'done'), 'Chapter 14 of 14 · finished');
  assert.equal(hintWithProgress('Chapter 2 of 9', null), 'Chapter 2 of 9');
  assert.equal(hintWithProgress(undefined, null), undefined);
});

test('with a ring the title moves down by the ring, and a 200-character title still fits on the smallest book', () => {
  const { w, h } = bookSize(0);
  const plain = coverTitleBox(w, h);
  const ringed = coverTitleBox(w, h, true);
  assert.ok(ringed.height < plain.height && ringed.height >= plain.height - (RING_SHARE * w + 8));
  const title = 'A'.repeat(4) + ' ' + 'very long book title words '.repeat(7);
  const lines = estimateTitleLines(title.slice(0, 200), TITLE_RESCUE_MIN_PX, ringed.width);
  assert.ok(lines * TITLE_LINE_HEIGHT * TITLE_RESCUE_MIN_PX <= ringed.height);
});
