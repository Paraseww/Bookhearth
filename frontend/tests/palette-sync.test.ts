import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { PALETTES, TOUR_PAGES } from '../src/lib/theme.ts';
import { SETTINGS_KEY } from '../src/lib/settings.ts';

const css = readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8');
const layout = readFileSync(new URL('../src/app/layout.tsx', import.meta.url), 'utf8');
const KEYS = ['page', 'paper', 'ink', 'muted', 'line', 'hairline', 'accent', 'fixed'] as const;

for (const theme of ['cream', 'sepia', 'dark'] as const) {
  test(`globals.css ${theme} block matches PALETTES`, () => {
    const m = css.match(new RegExp(`\\[data-theme=['"]${theme}['"]\\]\\s*\\{([^}]*)\\}`));
    assert.ok(m, `no ${theme} block`);
    for (const k of KEYS) {
      const v = m[1].match(new RegExp(`--${k}:\\s*(#[0-9a-fA-F]{6})`));
      assert.ok(v, `--${k} missing in ${theme}`);
      assert.equal(v[1].toLowerCase(), PALETTES[theme][k].toLowerCase(), `${theme} --${k}`);
    }
  });
}

test('tour.css pages match TOUR_PAGES', () => {
  const tour = readFileSync(new URL('../src/app/tour.css', import.meta.url), 'utf8');
  const pages = [...tour.matchAll(/--page: (#[0-9A-F]{6})/g)].map((m) => m[1]);
  assert.deepEqual(pages, [TOUR_PAGES.cream, TOUR_PAGES.sepia, TOUR_PAGES.dark]);
});

test('layout pre-paint script knows the key and themes', () => {
  assert.ok(layout.includes(SETTINGS_KEY));
  for (const t of ['cream', 'sepia', 'dark']) assert.ok(layout.includes(`'${t}'`), t);
});
