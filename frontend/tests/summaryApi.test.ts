import { test } from 'node:test';
import assert from 'node:assert/strict';

const stub = (status: number, body: unknown) => {
  const calls: { url: string; init?: RequestInit }[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  }) as typeof fetch;
  return calls;
};

test('the saved summary is read without asking Claude; none yet gives null', async () => {
  const { getSavedSummary } = await import('../src/lib/api.ts');
  let calls = stub(404, { detail: 'No summary yet' });
  assert.equal(await getSavedSummary('bk', 'bk_ch_1'), null);
  assert.equal(calls[0].init?.method ?? 'GET', 'GET');
  assert.match(calls[0].url, /\/api\/books\/bk\/chapters\/bk_ch_1\/summary$/);
  calls = stub(200, { quick_summary: 'S.', key_takeaways: ['a'], discussion_question: 'Q?' });
  assert.equal((await getSavedSummary('bk', 'bk_ch_1'))?.quick_summary, 'S.');
  stub(500, { detail: 'boom' });
  await assert.rejects(getSavedSummary('bk', 'bk_ch_1'), /boom/);
});

test('the summary is read aloud with the chosen voice', async () => {
  const { synthesizeSummary } = await import('../src/lib/api.ts');
  const calls = stub(200, { audio_url: '/api/audio/x.mp3' });
  assert.equal((await synthesizeSummary('bk', 'bk_ch_1', 'en-GB-SoniaNeural')).audio_url, '/api/audio/x.mp3');
  assert.match(calls[0].url, /\/chapters\/bk_ch_1\/summary\/synthesize$/);
  assert.equal(calls[0].init?.method, 'POST');
  assert.deepEqual(JSON.parse(String(calls[0].init?.body)), { voice: 'en-GB-SoniaNeural' });
});
