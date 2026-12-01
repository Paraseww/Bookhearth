import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const TONES = { cream: '#E4D8BF', sepia: '#DCCCAA', dark: '#1E2024' } as const;
const css = readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8');

for (const [theme, tone] of Object.entries(TONES)) {
  test(`the ${theme} doodle tile is a 420px SVG drawn only in its page tone`, () => {
    const svg = readFileSync(new URL(`../public/doodles-${theme}.svg`, import.meta.url), 'utf8');
    assert.match(svg, /^<svg [^>]*width="420" height="420"/);
    const colours = new Set(Array.from(svg.matchAll(/#[0-9A-Fa-f]{6}\b/g), (m) => m[0].toUpperCase()));
    assert.deepEqual([...colours], [tone]);
    // Big, soft doodles: about 16 per tile.
    const doodles = (svg.match(/<g /g) ?? []).length;
    assert.ok(doodles >= 12 && doodles <= 20, String(doodles));
  });

  test(`globals.css puts the ${theme} tile on the page background`, () => {
    assert.ok(css.includes(`:root[data-theme='${theme}'] body`) && css.includes(`url('/doodles-${theme}.svg')`), theme);
  });
}
