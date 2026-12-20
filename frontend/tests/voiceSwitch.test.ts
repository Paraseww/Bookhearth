import { test } from 'node:test';
import assert from 'node:assert/strict';
import { voiceCarriesOn } from '../src/lib/listenStream.ts';

const ch = 'b_ch_21';

test('a playing voice carries on after a voice change', () => {
  assert.equal(voiceCarriesOn({ chapterId: ch, playing: true, hasAudio: true, session: { chapterId: ch }, starting: null }), true);
});

test('a voice still starting (another change just restarted it) carries on too', () => {
  // The narrator voice was changed: its new session is being made, nothing plays yet. Character voices switched at
  // that moment must not stop it for good (user, 2026-12-20: "Echo crashes when both are done at the same time").
  assert.equal(voiceCarriesOn({ chapterId: ch, playing: false, hasAudio: false, session: null, starting: { chapterId: ch } }), true);
});

test('a paused or stopped voice stays stopped', () => {
  assert.equal(voiceCarriesOn({ chapterId: ch, playing: false, hasAudio: true, session: { chapterId: ch }, starting: null }), false);
  assert.equal(voiceCarriesOn({ chapterId: ch, playing: false, hasAudio: false, session: null, starting: null }), false);
});

test('a voice of another chapter never carries on here', () => {
  assert.equal(voiceCarriesOn({ chapterId: ch, playing: true, hasAudio: true, session: { chapterId: 'b_ch_3' }, starting: null }), false);
  assert.equal(voiceCarriesOn({ chapterId: ch, playing: false, hasAudio: false, session: null, starting: { chapterId: 'b_ch_3' } }), false);
  assert.equal(voiceCarriesOn({ chapterId: null, playing: true, hasAudio: true, session: { chapterId: ch }, starting: null }), false);
});
