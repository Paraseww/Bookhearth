import { test } from 'node:test';
import assert from 'node:assert/strict';
import { addMark, parseSpots, removeMark, type Spot, type Spots } from '../src/lib/reading.ts';
import { fromServer, SyncQueue, toServer, type BookReading } from '../src/lib/readingSync.ts';
import type { LastChapters } from '../src/lib/shelf.ts';

const spot = (para: number, at: number, extra: Partial<Spot> = {}): Spot => ({
  chapter_id: 'c1', para, snippet: 'Once upon a time', percent: 10, at, ...extra,
});

test('removeMark writes a tombstone with the time; parseSpots keeps it', () => {
  let s: Spots = addMark({}, 'b', spot(3, 100));
  s = removeMark(s, 'b', 'c1', 3, 200);
  assert.deepEqual(s.b.marks, []);
  assert.deepEqual(s.b.removed, [{ chapter_id: 'c1', para: 3, at: 200 }]);
  assert.deepEqual(parseSpots(JSON.stringify(s)).b.removed, [{ chapter_id: 'c1', para: 3, at: 200 }]);
});

test('placing a mark again clears its tombstone', () => {
  let s: Spots = removeMark(addMark({}, 'b', spot(3, 100)), 'b', 'c1', 3, 200);
  s = addMark(s, 'b', spot(3, 300));
  assert.ok(!s.b.removed?.length);
  assert.equal(s.b.marks?.length, 1);
});

test('toServer joins a book\'s spots and last chapter', () => {
  const spots: Spots = { b: { marks: [spot(1, 10)], audio: spot(5, 20, { audio_s: 42 }), best: 30 } };
  const last: LastChapters = { b: { chapter_id: 'c1', n: 1, m: 9, title: null, at: 15 } };
  assert.deepEqual(toServer(spots, last, 'b'), {
    marks: [spot(1, 10)], audio: spot(5, 20, { audio_s: 42 }), best: 30, removed: [],
    last_chapter: { chapter_id: 'c1', n: 1, m: 9, title: null, at: 15 },
  });
  assert.deepEqual(toServer({}, {}, 'none'), { marks: [], best: 0, removed: [] });
});

test('fromServer replaces the books the account knows and keeps the others', () => {
  const spots: Spots = { a: { best: 5 }, b: { best: 1 } };
  const last: LastChapters = { a: { chapter_id: 'x', n: 1, m: 2, title: null, at: 1 } };
  const books: Record<string, BookReading> = {
    b: { marks: [spot(2, 50)], best: 40, removed: [], last_chapter: { chapter_id: 'c1', n: 3, m: 9, title: null, at: 60 } },
  };
  const out = fromServer(books, spots, last);
  assert.equal(out.spots.a.best, 5);
  assert.equal(out.spots.b.best, 40);
  assert.equal(out.spots.b.marks?.[0].para, 2);
  assert.equal(out.lastChapters.a.chapter_id, 'x');
  assert.equal(out.lastChapters.b.n, 3);
});

test('queue: one request per book at a time, the latest change wins', async () => {
  const sent: number[] = [];
  let release: () => void = () => {};
  const send = (_id: string, data: BookReading) => {
    sent.push(data.best);
    return new Promise<BookReading>((resolve) => {
      release = () => resolve(data);
    });
  };
  const merged: number[] = [];
  const q = new SyncQueue(send, (_id, data) => merged.push(data.best));
  q.push('b', { marks: [], best: 1, removed: [] });
  q.push('b', { marks: [], best: 2, removed: [] });
  q.push('b', { marks: [], best: 3, removed: [] });
  assert.deepEqual(sent, [1]);
  release();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent, [1, 3]);
  release();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(merged, [1, 3]);
});

test('queue keeps a failed change and sends it on the next flush; it never throws', async () => {
  let fail = true;
  const sent: number[] = [];
  const q = new SyncQueue(
    async (_id, data) => {
      sent.push(data.best);
      if (fail) throw new Error('offline');
      return data;
    },
    () => {},
  );
  q.push('b', { marks: [], best: 7, removed: [] });
  await new Promise((r) => setTimeout(r, 0));
  fail = false;
  q.flush();
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent, [7, 7]);
});

test('mergeReading: a tick placed while the save was on its way survives the older answer', async () => {
  const { mergeReading } = await import('../src/lib/readingSync.ts');
  const server: BookReading = { marks: [spot(1, 10)], best: 10, removed: [], audio: spot(5, 50, { audio_s: 9 }) };
  const local: BookReading = { marks: [spot(1, 10), spot(7, 60)], best: 12, removed: [], audio: spot(5, 40, { audio_s: 4 }) };
  const m = mergeReading(server, local);
  assert.deepEqual(m.marks.map((s) => s.para), [1, 7]);
  assert.equal(m.best, 12);
  assert.equal(m.audio?.audio_s, 9); // the newer listening spot
});

test('mergeReading: a newer removal beats a mark, a newer mark beats a removal', async () => {
  const { mergeReading } = await import('../src/lib/readingSync.ts');
  const withMark: BookReading = { marks: [spot(3, 100)], best: 0, removed: [] };
  const removedLater: BookReading = { marks: [], best: 0, removed: [{ chapter_id: 'c1', para: 3, at: 200 }] };
  assert.deepEqual(mergeReading(withMark, removedLater).marks, []);
  const placedAgain: BookReading = { marks: [spot(3, 300)], best: 0, removed: [] };
  assert.equal(mergeReading(removedLater, placedAgain).marks.length, 1);
});

test('mergeReading: the newer last chapter wins', async () => {
  const { mergeReading } = await import('../src/lib/readingSync.ts');
  const a: BookReading = { marks: [], best: 0, removed: [], last_chapter: { chapter_id: 'c1', n: 1, m: 9, title: null, at: 10 } };
  const b: BookReading = { marks: [], best: 0, removed: [], last_chapter: { chapter_id: 'c4', n: 4, m: 9, title: null, at: 20 } };
  assert.equal(mergeReading(a, b).last_chapter?.chapter_id, 'c4');
  assert.equal(mergeReading(b, a).last_chapter?.chapter_id, 'c4');
});

test('the reading spot (here) goes to the account and comes back; the newer copy wins', async () => {
  const { setHereSpot } = await import('../src/lib/reading.ts');
  const { mergeReading } = await import('../src/lib/readingSync.ts');
  const s = setHereSpot({}, 'b', spot(7, 300, { percent: 40 }));
  const sent = toServer(s, {} as LastChapters, 'b');
  assert.equal(sent.here?.para, 7);
  const back = fromServer({ b: sent }, {}, {} as LastChapters);
  assert.equal(back.spots.b.here?.para, 7);
  const older: BookReading = { marks: [], best: 0, removed: [], here: spot(2, 100) };
  assert.equal(mergeReading(older, sent).here?.para, 7);
  assert.equal(mergeReading(sent, older).here?.para, 7);
});

test('highlights and chapter notes go to the account, come back and merge like the account does', async () => {
  const { addHighlight, removeHighlight, addChapterNote, updateChapterNote, updateHighlight } = await import('../src/lib/highlights.ts');
  const { mergeReading } = await import('../src/lib/readingSync.ts');
  const h = { id: 'hl-00000001', chapter_id: 'c1', from: { para: 1, off: 0 }, to: { para: 1, off: 3 }, text: 'abc', color: 'green' as const, at: 10 };
  const s = addChapterNote(addHighlight({}, 'b', h), 'b', 'c1', 'note', 20, 'cn-note0001');
  const sent = toServer(s, {} as LastChapters, 'b');
  assert.deepEqual(sent.highlights, [h]);
  assert.deepEqual(sent.chapter_notes, [{ id: 'cn-note0001', chapter_id: 'c1', text: 'note', made: 20, at: 20 }]);
  const back = fromServer({ b: sent }, {}, {} as LastChapters);
  assert.deepEqual(back.spots.b.highlights, [h]);
  assert.deepEqual(back.spots.b.chapter_notes, sent.chapter_notes);
  const edited = toServer(updateHighlight(s, 'b', h.id, { note: 'later' }, 300), {} as LastChapters, 'b');
  const removed = toServer(removeHighlight(s, 'b', h.id, 200), {} as LastChapters, 'b');
  assert.equal(mergeReading(edited, removed).highlights?.[0]?.note, 'later');
  assert.equal(mergeReading(removed, edited).highlights?.[0]?.note, 'later');
  const removedLater = toServer(removeHighlight(s, 'b', h.id, 400), {} as LastChapters, 'b');
  assert.deepEqual(mergeReading(edited, removedLater).highlights ?? [], []);
  const newerNote = toServer(updateChapterNote(s, 'b', 'cn-note0001', 'newer', 30), {} as LastChapters, 'b');
  assert.equal(mergeReading(newerNote, sent).chapter_notes?.[0].text, 'newer');
  assert.equal(mergeReading(sent, newerNote).chapter_notes?.[0].text, 'newer');
});

test('old data without highlights or notes syncs unchanged', () => {
  const sent = toServer({ b: { best: 5 } }, {} as LastChapters, 'b');
  assert.deepEqual(sent, { marks: [], best: 5, removed: [] });
});

test('a book over the account size cap is trimmed before sending, in the account order, so syncing settles', async () => {
  const { fitReading, readingSizeEstimate, MAX_READING_BYTES } = await import('../src/lib/readingSync.ts');
  const hlOf = (i: number) => ({
    id: `hl-${String(i).padStart(8, '0')}`, chapter_id: 'c1', from: { para: i, off: 0 }, to: { para: i, off: 5 },
    text: 'é'.repeat(200), color: 'yellow' as const, note: 'n'.repeat(5000), at: 1000 + i,
  });
  const big: BookReading = {
    marks: Array.from({ length: 300 }, (_, i) => spot(i, i)), best: 50,
    removed: [{ chapter_id: 'c1', para: 1, at: 1 }],
    highlights: Array.from({ length: 250 }, (_, i) => hlOf(i)),
  };
  const fit = fitReading(big);
  assert.ok(readingSizeEstimate(fit) <= MAX_READING_BYTES);
  assert.deepEqual(fit.removed, []);
  assert.deepEqual(fit.marks, []);
  assert.ok((fit.highlights?.length ?? 0) > 100);
  assert.equal(fit.highlights?.[fit.highlights.length - 1].id, 'hl-00000249');
  const small: BookReading = { marks: [spot(1, 1)], best: 1, removed: [] };
  assert.deepEqual(fitReading(small), small);
  // The estimate never undercounts the account's own measure (Python json.dumps: ", " and ": ", \u escapes, 10.0).
  assert.ok(readingSizeEstimate({ marks: [], best: 10, removed: [] }) >= '{"marks": [], "best": 10.0, "removed": []}'.length);
  // json.dumps of this copy is 127 characters long (measured with Python).
  assert.ok(readingSizeEstimate({ marks: [spot(1, 1, { snippet: 'éé' })], best: 0, removed: [] }) >= 127);
});


test('note bubbles are trimmed after highlights when a book is over the size cap', async () => {
  const { fitReading } = await import('../src/lib/readingSync.ts');
  const note = (i: number) => ({ id: `cn-${String(i).padStart(8, '0')}`, chapter_id: 'c1', text: 'n'.repeat(5000), made: i, at: i });
  const fit = fitReading({ marks: [], best: 0, removed: [], cn_removed: [{ id: 'cn-gone0001', at: 1 }], chapter_notes: Array.from({ length: 260 }, (_, i) => note(i)) });
  assert.deepEqual(fit.cn_removed ?? [], []);
  assert.ok((fit.chapter_notes?.length ?? 0) < 260 && (fit.chapter_notes?.length ?? 0) > 150);
  assert.equal(fit.chapter_notes?.[fit.chapter_notes.length - 1].id, 'cn-00000259');
});
