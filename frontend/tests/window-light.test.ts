import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_SETTINGS, parseSavedSettings } from '../src/lib/settings.ts';
import { PALETTES, contrastRatio, type ReaderTheme } from '../src/lib/theme.ts';
import { branch, palm, timeOf, wallpapersFor } from '../src/lib/wallpapers.ts';
import { existsSync, readFileSync } from 'node:fs';

// The shelf's background is light on a wall, and the reader chooses which (user, 2026-12-27).
const src = (p: string) => new URL(`../src/${p}`, import.meta.url);
const css = readFileSync(src('app/globals.css'), 'utf8');
const NAMES = ['--sun-near', '--sun-far', '--sun-op', '--wall-dim', '--wall-dim-op', '--lamp-near', '--lamp-far'];
const lightOf = (theme: string) => {
  const rule = css.match(new RegExp(`:root\\[data-theme='${theme}'\\] \\{ --sun-near[^}]*\\}`))?.[0] ?? '';
  return NAMES.map((n) => rule.match(new RegExp(`${n}: ([^;]+);`))?.[1] ?? '');
};
const mix = (under: string, over: string, share: number) =>
  '#' + [1, 3, 5].map((i) => Math.round(parseInt(under.slice(i, i + 2), 16) * (1 - share) + parseInt(over.slice(i, i + 2), 16) * share).toString(16).padStart(2, '0')).join('');

test('the shelf stays readable on the wall and in the light, in every colour', () => {
  for (const theme of ['cream', 'sepia', 'dark'] as ReaderTheme[]) {
    const [near, far, sun, dim, dimOp, lampNear, lampFar] = lightOf(theme);
    const { page, ink, muted } = PALETTES[theme];
    const wall = mix(page, dim, Number(dimOp));
    for (const behind of [wall, mix(wall, near, Number(sun)), mix(wall, far, Number(sun)), ...(theme === 'dark' ? [mix(wall, lampNear, Number(sun)), mix(wall, lampFar, Number(sun))] : [])]) {
      assert.ok(contrastRatio(ink, behind) >= 7, `${theme} ink on ${behind}`);
      assert.ok(contrastRatio(muted, behind) >= 4.5, `${theme} muted on ${behind}: ${contrastRatio(muted, behind)}`);
    }
  }
});

test('words stay readable on the evening sun, which fades into the page', () => {
  for (const theme of ['cream', 'sepia'] as const) {
    const colours = css.match(new RegExp(`:root\\[data-theme='${theme}'\\] \\{ --evening: ([^;]+);`))?.[1].match(/#[0-9A-F]{6}/g) ?? [];
    assert.equal(colours.length, 5);
    assert.equal(colours[4], PALETTES[theme].page);
    for (const c of colours) assert.ok(contrastRatio(PALETTES[theme].muted, c) >= 4.5, `${theme} muted on ${c}`);
  }
});

test('Night starts with the reading lamp, the light colours with the evening sun', () => {
  assert.deepEqual(DEFAULT_SETTINGS.wallpapers, { day: 'evening', night: 'lamp' });
  assert.deepEqual(parseSavedSettings('{"theme":"sepia"}').wallpapers, { day: 'evening', night: 'lamp' });
  assert.deepEqual([timeOf('cream'), timeOf('sepia'), timeOf('dark')], ['day', 'day', 'night']);
});

test('the lamp is offered only in Night, the evening sun only by day', () => {
  assert.deepEqual(wallpapersFor('night').map((w) => w.name), ['Reading lamp', 'Leaves', 'Window sill', 'Palm', 'Blinds', 'Plain']);
  assert.deepEqual(wallpapersFor('day').map((w) => w.name), ['Evening sun', 'Leaves', 'Window sill', 'Palm', 'Blinds', 'Plain']);
});

test('day and night keep their own choice, and a broken one gives the first', () => {
  assert.deepEqual(parseSavedSettings('{"wallpapers":{"day":"palm","night":"plain"}}').wallpapers, { day: 'palm', night: 'plain' });
  assert.deepEqual(parseSavedSettings('{"wallpapers":{"day":"lamp","night":"rain"}}').wallpapers, { day: 'evening', night: 'lamp' });
  assert.deepEqual(parseSavedSettings('{"wallpapers":null}').wallpapers, { day: 'evening', night: 'lamp' });
});

test('the plants are drawn the same way every time', () => {
  const one = branch([0, 0, 50, 10, 100, 80], 7, 1, 3);
  assert.deepEqual(one, branch([0, 0, 50, 10, 100, 80], 7, 1, 3));
  assert.equal(one.leaves.length, 7);
  assert.equal(new Set(one.leaves.map((l) => l.at)).size, 7);
  assert.equal(new Set(palm(700, 1).leaves.map((l) => l.at)).size, 52);
});

test('the light sits behind the shelf and is hidden from screen readers', () => {
  const code = readFileSync(src('components/WindowLight.tsx'), 'utf8');
  assert.match(code, /<div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0/);
  assert.match(readFileSync(src('components/EchoBookshelf.tsx'), 'utf8'), /<WindowLight wallpaper=\{wallpaper\} \/>/);
});

test('the lamp scene and the doodles are gone', () => {
  assert.ok(!existsSync(src('components/ReadingCorner.tsx')));
  assert.ok(!/--corner-|doodle/i.test(css));
});
