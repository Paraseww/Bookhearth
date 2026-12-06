import { test } from 'node:test';
import assert from 'node:assert/strict';

const spot = (chapter_id: string, at: number) => ({ chapter_id, para: 1, snippet: 's', percent: 1, at });
const last = (chapter_id: string, at: number) => ({ chapter_id, n: 1, m: 5, at });

test('the shelf shows books being read first (latest opened first), then new books, then finished ones', async () => {
  const { shelfOrder } = await import('../src/lib/reading.ts');
  const ids = ['new1', 'done1', 'readA', 'new2', 'readB', 'done2'];
  const spots = {
    done1: { best: 100 },
    done2: { best: 99.6 },
    readA: { best: 30 },
    readB: { best: 5 },
  };
  const lastChapters = { done1: last('x', 900), done2: last('x', 100), readA: last('x', 200), readB: last('x', 500) };
  assert.deepEqual(shelfOrder(ids, spots, lastChapters), ['readB', 'readA', 'new1', 'new2', 'done1', 'done2']);
  // Nothing opened yet: the library's own order.
  assert.deepEqual(shelfOrder(['a', 'b'], {}, {}), ['a', 'b']);
});

test('read again: the place and progress are cleared, notes and highlights stay', async () => {
  const { readAgain } = await import('../src/lib/reading.ts');
  const spots = {
    bk: {
      best: 100, audio: spot('c9', 50), here: spot('c9', 60), marks: [spot('c2', 10)],
      highlights: [{ id: 'h1' }], chapter_notes: [{ id: 'n1' }],
    },
    other: { best: 40 },
  } as never;
  const lastChapters = { bk: last('c9', 70), other: last('c1', 10) };
  const out = readAgain(spots, lastChapters, 'bk', 1000);
  assert.deepEqual(out.spots.bk, { best: 0, restart: 1000, marks: [spot('c2', 10)], highlights: [{ id: 'h1' }], chapter_notes: [{ id: 'n1' }] });
  assert.equal(out.lastChapters.bk, undefined);
  assert.equal(out.spots.other, (spots as Record<string, unknown>).other);
  assert.deepEqual(out.lastChapters.other, lastChapters.other);
});

test('after read again, progress saved before it (on any device) never comes back', async () => {
  const { mergeReading } = await import('../src/lib/readingSync.ts');
  const before = { marks: [], removed: [], best: 100, audio: spot('c9', 50), here: spot('c9', 60), last_chapter: last('c9', 70) };
  const restarted = { marks: [], removed: [], best: 3, restart: 1000, here: spot('c1', 1100) };
  for (const out of [mergeReading(before, restarted), mergeReading(restarted, before)]) {
    assert.equal(out.best, 3);
    assert.equal(out.restart, 1000);
    assert.equal(out.audio, undefined);
    assert.deepEqual(out.here, spot('c1', 1100));
    assert.equal(out.last_chapter, undefined);
  }
  // Progress made after the restart counts as usual (the furthest wins).
  const later = mergeReading({ ...restarted, best: 40 }, { ...restarted, best: 12, audio: spot('c3', 1200) });
  assert.equal(later.best, 40);
  assert.deepEqual(later.audio, spot('c3', 1200));
  // Books never restarted are merged as before, with no restart field.
  assert.equal('restart' in mergeReading(before, { ...before, best: 20 }), false);
});

test('the restart time travels to and from the account', async () => {
  const { toServer, fromServer } = await import('../src/lib/readingSync.ts');
  const sent = toServer({ bk: { best: 0, restart: 1000 } }, {}, 'bk');
  assert.equal(sent.restart, 1000);
  const back = fromServer({ bk: { marks: [], removed: [], best: 0, restart: 1000 } }, {}, {});
  assert.equal(back.spots.bk.restart, 1000);
});

test('a book once opened at its end but read now at 8% is not finished: the order follows the ring', async () => {
  const { shelfOrder, ringProgress } = await import('../src/lib/reading.ts');
  const spots = {
    pride: { best: 99.7, here: { ...spot('c3', 50), percent: 8 } },
    mars: { best: 72, here: { ...spot('c3', 900), percent: 11 } },
    done: { best: 100, audio: { ...spot('c61', 800), percent: 100 } },
  };
  const lastChapters = { pride: last('c3', 60), mars: last('c3', 950), done: last('c61', 990) };
  assert.equal(ringProgress(spots.pride, lastChapters.pride), 8);
  assert.deepEqual(shelfOrder(['done', 'pride', 'mars'], spots, lastChapters), ['mars', 'pride', 'done']);
});
