import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ListenStream, stateForError, type MediaLike, type PartInfo, type StreamState } from '../src/lib/listenStream.ts';

const part = (n: number, last = false): PartInfo => ({
  n,
  audio_url: `/a/${n}`,
  words: [[n * 1000, n * 1000 + 500, `w${n}`]],
  start_ms: n * 1000,
  duration_ms: 1000,
  last,
});

class FakeMedia implements MediaLike {
  appended: number[] = [];
  ended = 0;
  url() { return 'blob:ms'; }
  async open() {}
  async append(buf: ArrayBuffer) {
    const f = this.failAppends.shift();
    if (f) throw f;
    this.appended.push(new Uint8Array(buf)[0]);
  }
  end() { this.ended++; }
  ahead = 0;
  disposed = 0;
  failAppends: Error[] = [];
  aheadMs() { return this.ahead; }
  dispose() { this.disposed++; }
}

const audio = async (url: string) => new Uint8Array([Number(url.split('/').pop())]).buffer as ArrayBuffer;
const settle = () => new Promise((r) => setTimeout(r, 5));

function make(results: Array<PartInfo | null | Error>, media: MediaLike | null = new FakeMedia()) {
  const asked: number[] = [];
  let i = 0;
  const s = new ListenStream('sid', {
    getPart: async (n) => {
      asked.push(n);
      const r = results[i++];
      if (r === undefined) return new Promise<PartInfo | null>(() => {});
      if (r instanceof Error) throw r;
      return r;
    },
    fetchAudio: audio,
    heardMs: () => 0,
    media,
  });
  const states: StreamState[] = [];
  const words: number[] = [];
  s.onState((x) => states.push(x));
  s.onWords((w) => words.push(w.length));
  return { s, asked, states, words, media };
}

test('parts appended in order', async () => {
  const { media, asked } = make([part(0), part(1), part(2, true)]);
  await settle();
  assert.deepEqual((media as FakeMedia).appended, [0, 1, 2]);
  assert.deepEqual(asked, [0, 1, 2]);
});

test('first part asked is 0', async () => {
  const { asked } = make([part(0, true)]);
  await settle();
  assert.deepEqual(asked, [0]);
});

test('words grow per part', async () => {
  const { words, s } = make([part(0), part(1)]);
  await settle();
  assert.deepEqual(words, [1, 2]);
  assert.equal(s.madeUntilMs(), 2000);
});

test('waits for next part then plays', async () => {
  const { states, asked } = make([part(0), null, null, part(1)]);
  await settle();
  assert.deepEqual(states, ['playing', 'waiting', 'playing']);
  assert.deepEqual(asked.slice(0, 4), [0, 1, 1, 1]);
});

test('end of stream after last', async () => {
  const { media, states } = make([part(0), part(1, true)]);
  await settle();
  assert.equal((media as FakeMedia).ended, 1);
  assert.equal(states.at(-1), 'done');
});

test('cancel stops appending', async () => {
  let release: (p: PartInfo) => void = () => {};
  const media = new FakeMedia();
  const words: number[] = [];
  const s = new ListenStream('sid', {
    getPart: () => new Promise<PartInfo | null>((r) => { release = r; }),
    fetchAudio: audio,
    heardMs: () => 0,
    media,
  });
  s.onWords((w) => words.push(w.length));
  await settle();
  s.cancel();
  release(part(0));
  await settle();
  assert.deepEqual(media.appended, []);
  assert.deepEqual(words, []);
  assert.equal(media.ended, 0);
});

test('gone session reports gone', async () => {
  const e = Object.assign(new Error('gone'), { status: 404 });
  const { states } = make([e]);
  await settle();
  assert.equal(states.at(-1), 'gone');
});

test('other failure reports error', async () => {
  const { states } = make([new Error('boom')]);
  await settle();
  assert.equal(states.at(-1), 'error');
});

test('fallback joins parts', async () => {
  const { s, states, words } = make([part(0), part(1, true)], null);
  assert.equal(s.url(), '');
  await settle();
  assert.deepEqual(words, [1, 2]);
  assert.equal(states.at(-1), 'done');
  assert.ok(s.url().startsWith('blob:'));
});

test('cancel disposes the media once', async () => {
  const { s, media } = make([part(0)]);
  await settle();
  s.cancel();
  s.cancel();
  assert.equal((media as FakeMedia).disposed, 1);
});

test('holds next part while far ahead', async () => {
  const media = new FakeMedia();
  media.ahead = 700000;
  let slept = 0;
  const asked: number[] = [];
  new ListenStream('sid', {
    getPart: async (n) => { asked.push(n); return part(n, true); },
    fetchAudio: audio,
    heardMs: () => 0,
    media,
    sleep: async () => { slept++; if (slept === 3) media.ahead = 1000; },
  });
  await settle();
  assert.equal(slept, 3);
  assert.deepEqual(asked, [0]);
});

test('quota error retries same part', async () => {
  const media = new FakeMedia();
  media.failAppends = [Object.assign(new Error('q'), { name: 'QuotaExceededError' })];
  let slept = 0;
  const s = new ListenStream('sid', {
    getPart: async (n) => part(n, true),
    fetchAudio: audio,
    heardMs: () => 0,
    media,
    sleep: async () => { slept++; },
  });
  const states: StreamState[] = [];
  s.onState((x) => states.push(x));
  await settle();
  assert.equal(slept, 1);
  assert.deepEqual(media.appended, [0]);
  assert.equal(states.at(-1), 'done');
});

test('keeps the session alive while holding', async () => {
  const media = new FakeMedia();
  const asked: number[] = [];
  let slept = 0;
  const words: number[] = [];
  const s = new ListenStream('sid', {
    getPart: async (n) => {
      asked.push(n);
      if (n === 0) media.ahead = 700000; // far ahead once part 1 is in
      return part(n, n === 1);
    },
    fetchAudio: audio,
    heardMs: () => 0,
    media,
    // 14 holds of 5 s = 70 fake seconds
    sleep: async () => { if (++slept === 14) media.ahead = 1000; },
  });
  s.onWords((w) => words.push(w.length));
  await settle();
  assert.deepEqual(asked, [0, 0, 0, 1]); // keep-alive asks at 30 s and 60 s for the part already received
  assert.deepEqual(media.appended, [0, 1]);
  assert.deepEqual(words, [1, 2]);
});

test('a 404 on the keep-alive ask reports gone', async () => {
  const media = new FakeMedia();
  const e = Object.assign(new Error('gone'), { status: 404 });
  let calls = 0;
  let slept = 0;
  const s = new ListenStream('sid', {
    getPart: async (n) => { if (++calls > 1) throw e; media.ahead = 700000; return part(n); },
    fetchAudio: audio,
    heardMs: () => 0,
    media,
    sleep: async () => { slept++; },
  });
  const states: StreamState[] = [];
  s.onState((x) => states.push(x));
  await settle();
  assert.equal(states.at(-1), 'gone');
  assert.ok(slept >= 6);
});

test('fallback asks carry the made-until time as heard', async () => {
  const heard: number[] = [];
  const s = new ListenStream('sid', {
    getPart: async (n, h) => { heard.push(h); return part(n, n === 2); },
    fetchAudio: audio,
    heardMs: () => 0,
    media: null,
  });
  await settle();
  assert.deepEqual(heard, [0, 1000, 2000]);
  assert.equal(s.madeUntilMs(), 3000);
});

test('a signed-out failure stops quietly, like a gone session', () => {
  assert.equal(stateForError(401), 'gone');
  assert.equal(stateForError(404), 'gone');
  assert.equal(stateForError(500), 'error');
  assert.equal(stateForError(undefined), 'error');
});

test('a signed-out poll ends the stream as gone', async () => {
  const { states } = make([Object.assign(new Error('x'), { status: 401 })]);
  await settle();
  assert.equal(states.at(-1), 'gone');
});
