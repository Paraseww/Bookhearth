import { test } from 'node:test';
import assert from 'node:assert/strict';

const spot = (chapter_id: string, at: number) => ({ chapter_id, para: 1, snippet: 's', percent: 1, at });
const last = (chapter_id: string, at: number) => ({ chapter_id, n: 1, m: 5, at });

test('the shelf shows books being read first (latest opened first), then new books, then finished ones', async () => {
  const { shelfOrder } = await import('../src/lib/reading.ts');
  const ids = ['new1', 'done1', 'readA', 'new2', 'readB', 'done2'];
  const end = (ch: string, at: number) => ({ ...spot(ch, at), percent: 100 });
  const spots = {
    done1: { audio: end('x', 900) },
    done2: { here: end('x', 100) },
    readA: { here: { ...spot('x', 200), percent: 30 } },
    readB: { here: { ...spot('x', 500), percent: 5 } },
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
      audio: spot('c9', 50), here: spot('c9', 60), marks: [spot('c2', 10)],
      highlights: [{ id: 'h1' }], chapter_notes: [{ id: 'n1' }],
    },
    other: {},
  } as never;
  const lastChapters = { bk: last('c9', 70), other: last('c1', 10) };
  const out = readAgain(spots, lastChapters, 'bk', 1000);
  assert.deepEqual(out.spots.bk, { restart: 1000, marks: [spot('c2', 10)], highlights: [{ id: 'h1' }], chapter_notes: [{ id: 'n1' }] });
  assert.equal(out.lastChapters.bk, undefined);
  assert.equal(out.spots.other, (spots as Record<string, unknown>).other);
  assert.deepEqual(out.lastChapters.other, lastChapters.other);
});

test('after read again, progress saved before it (on any device) never comes back', async () => {
  const { mergeReading } = await import('../src/lib/readingSync.ts');
  const before = { marks: [], removed: [], audio: spot('c9', 50), here: spot('c9', 60), last_chapter: last('c9', 70) };
  const restarted = { marks: [], removed: [], restart: 1000, here: spot('c1', 1100) };
  for (const out of [mergeReading(before, restarted), mergeReading(restarted, before)]) {
    assert.equal(out.restart, 1000);
    assert.equal(out.audio, undefined);
    assert.deepEqual(out.here, spot('c1', 1100));
    assert.equal(out.last_chapter, undefined);
  }
  // Places saved after the restart count as usual.
  const later = mergeReading({ ...restarted }, { ...restarted, audio: spot('c3', 1200) });
  assert.deepEqual(later.audio, spot('c3', 1200));
  // Books never restarted are merged as before, with no restart field.
  assert.equal('restart' in mergeReading(before, { ...before }), false);
});

test('the restart time travels to and from the account', async () => {
  const { toServer, fromServer } = await import('../src/lib/readingSync.ts');
  const sent = toServer({ bk: { restart: 1000 } }, {}, 'bk');
  assert.equal(sent.restart, 1000);
  const back = fromServer({ bk: { marks: [], removed: [], restart: 1000 } }, {}, {});
  assert.equal(back.spots.bk.restart, 1000);
});

test('a book once opened at its end but read now at 8% is not finished: the order follows the ring', async () => {
  const { shelfOrder, ringProgress } = await import('../src/lib/reading.ts');
  const spots = {
    pride: { here: { ...spot('c3', 50), percent: 8 } },
    mars: { here: { ...spot('c3', 900), percent: 11 } },
    done: { audio: { ...spot('c61', 800), percent: 100 } },
  };
  const lastChapters = { pride: last('c3', 60), mars: last('c3', 950), done: last('c61', 990) };
  assert.equal(ringProgress(spots.pride, lastChapters.pride), 8);
  assert.deepEqual(shelfOrder(['done', 'pride', 'mars'], spots, lastChapters), ['mars', 'pride', 'done']);
});

test('the furthest point is gone: not saved, not sent, ignored when an older copy has it', async () => {
  const { parseSpots, readAgain } = await import('../src/lib/reading.ts');
  const { toServer, fromServer, mergeReading } = await import('../src/lib/readingSync.ts');
  const loaded = parseSpots(JSON.stringify({ bk: { here: spot('c1', 5) } }));
  assert.equal('best' in loaded.bk, false);
  assert.equal('best' in toServer({ bk: { here: spot('c1', 5) } }, {}, 'bk'), false);
  assert.equal('best' in fromServer({ bk: { marks: [], removed: [], best: 50 } as never }, {}, {}).spots.bk, false);
  assert.equal('best' in mergeReading({ marks: [], removed: [], best: 9 } as never, { marks: [], removed: [] }), false);
  assert.equal('best' in readAgain({ bk: { here: spot('c1', 5) } }, {}, 'bk', 50).spots.bk, false);
});
