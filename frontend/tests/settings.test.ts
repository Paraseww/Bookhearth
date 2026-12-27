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

test('first visit follows the device: dark device starts in Night', () => {
  assert.equal(parseSavedSettings(null, true).theme, 'dark');
  assert.equal(parseSavedSettings(null, false).theme, 'cream');
  assert.equal(parseSavedSettings('{"fontSize":20}', true).theme, 'dark');
});

test('a theme the reader picked wins over the device', () => {
  assert.equal(parseSavedSettings('{"theme":"sepia"}', true).theme, 'sepia');
  assert.equal(parseSavedSettings('{"theme":"cream"}', true).theme, 'cream');
});

test('same as Windows follows the computer, not the last colours', () => {
  const raw = '{"theme":"sepia","sameAsWindows":true}';
  assert.equal(parseSavedSettings(raw, true).theme, 'dark');
  assert.equal(parseSavedSettings(raw, false).theme, 'cream');
  assert.equal(parseSavedSettings(raw).sameAsWindows, true);
  assert.equal(parseSavedSettings('{"theme":"sepia","sameAsWindows":"yes"}', true).theme, 'sepia');
});
