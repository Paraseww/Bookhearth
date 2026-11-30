import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_SETTINGS, SETTINGS_KEY, parseSavedSettings, toggleNight, withTheme } from '../src/lib/settings.ts';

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

test('night switch goes to Night and back to the light look it came from', () => {
  const sepia = withTheme(DEFAULT_SETTINGS, 'sepia');
  const night = toggleNight(sepia);
  assert.equal(night.theme, 'dark');
  assert.equal(toggleNight(night).theme, 'sepia');
  assert.equal(toggleNight(DEFAULT_SETTINGS).theme, 'dark');
  assert.equal(toggleNight(toggleNight(DEFAULT_SETTINGS)).theme, 'cream');
});

test('the light look is saved and read back', () => {
  const night = toggleNight(withTheme(DEFAULT_SETTINGS, 'sepia'));
  const back = parseSavedSettings(JSON.stringify(night));
  assert.equal(back.lightTheme, 'sepia');
  assert.equal(parseSavedSettings('{"lightTheme":"dark"}').lightTheme, 'cream');
});
