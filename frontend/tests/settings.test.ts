import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_SETTINGS, SETTINGS_KEY, parseSavedSettings } from '../src/lib/settings.ts';

test('settings key is the v2 key', () => {
  assert.equal(SETTINGS_KEY, 'echo_reader_settings_v2');
});

test('missing or broken saved settings give the defaults', () => {
  assert.deepEqual(parseSavedSettings(null), DEFAULT_SETTINGS);
  assert.deepEqual(parseSavedSettings('not json'), DEFAULT_SETTINGS);
  assert.deepEqual(parseSavedSettings('[1,2]'), DEFAULT_SETTINGS);
  assert.equal(DEFAULT_SETTINGS.theme, 'cream');
});

test('old light theme becomes cream', () => {
  assert.equal(parseSavedSettings('{"theme":"light"}').theme, 'cream');
});

test('valid theme kept, out-of-range number replaced', () => {
  const s = parseSavedSettings('{"theme":"dark","fontSize":99}');
  assert.equal(s.theme, 'dark');
  assert.equal(s.fontSize, 18);
});

test('unknown theme falls back to cream', () => {
  assert.equal(parseSavedSettings('{"theme":"neon"}').theme, 'cream');
});
