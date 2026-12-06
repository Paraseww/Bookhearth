import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ringProgress, hintWithProgress } from '../src/lib/reading.ts';
import { coverTitleBox, bookSize, estimateTitleLines, TITLE_LINE_HEIGHT, TITLE_RESCUE_MIN_PX, RING_SHARE } from '../src/lib/shelf.ts';

test('no ring for a book never opened; where the reader is now; done only at the real end', () => {
  const at = (percent: number) => ({ chapter_id: 'c1', para: 1, snippet: 's', percent, at: 10 });
  const opened = { chapter_id: 'c1', at: 5 };
  assert.equal(ringProgress(undefined), null);
  // Opened, nothing read or heard yet: 0%.
  assert.equal(ringProgress(undefined, opened), 0);
  assert.equal(ringProgress({}, opened), 0);
  assert.equal(ringProgress({ here: at(44.6) }, opened), 45);
  assert.equal(ringProgress({ here: at(99.2) }, opened), 99);
  assert.equal(ringProgress({ audio: at(99.6) }, opened), 'done');
  // A furthest point saved by an older Echo is ignored: it never finishes a book.
  assert.equal(ringProgress({} as never, opened), 0);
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
