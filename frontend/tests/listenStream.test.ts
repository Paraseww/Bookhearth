import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ListenStream, type MediaLike, type PartInfo, type StreamState } from '../src/lib/listenStream.ts';

const part = (n: number, last = false): PartInfo => ({
  n,
  audio_url: `/a/${n}`,
  words: [[n * 1000, n * 1000 + 500, `w${n}`]],
  start_ms: (n - 1) * 1000,
  duration_ms: 1000,
  last,
});

class FakeMedia implements MediaLike {
  appended: number[] = [];
  ended = 0;
  url() { return 'blob:ms'; }
  async open() {}
  async append(buf: ArrayBuffer) { this.appended.push(new Uint8Array(buf)[0]); }
  end() { this.ended++; }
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
  const { media, asked } = make([part(1), part(2), part(3, true)]);
  await settle();
  assert.deepEqual((media as FakeMedia).appended, [1, 2, 3]);
  assert.deepEqual(asked, [1, 2, 3]);
});

test('words grow per part', async () => {
  const { words, s } = make([part(1), part(2)]);
  await settle();
  assert.deepEqual(words, [1, 2]);
  assert.equal(s.madeUntilMs(), 2000);
});

test('waits for next part then plays', async () => {
  const { states, asked } = make([part(1), null, null, part(2)]);
  await settle();
  assert.deepEqual(states, ['playing', 'waiting', 'playing']);
  assert.deepEqual(asked.slice(0, 4), [1, 2, 2, 2]);
});

test('end of stream after last', async () => {
  const { media, states } = make([part(1), part(2, true)]);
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
  release(part(1));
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
  const { s, states, words } = make([part(1), part(2, true)], null);
  assert.equal(s.url(), '');
  await settle();
  assert.deepEqual(words, [1, 2]);
  assert.equal(states.at(-1), 'done');
  assert.ok(s.url().startsWith('blob:'));
});
