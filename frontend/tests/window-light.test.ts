import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';

// The shelf's background is window light through leaves: morning sun in Cream, golden afternoon in Sepia, moonlight in
// Night (user picked leaf shadows for the light themes and moonlight through leaves for Night, 2026-12-21).
const src = (p: string) => new URL(`../src/${p}`, import.meta.url);
const css = readFileSync(src('app/globals.css'), 'utf8');

test('every theme gives the window its own light and leaf shadow', () => {
  for (const theme of ['cream', 'sepia', 'dark']) {
    const rule = css.match(new RegExp(`:root\\[data-theme='${theme}'\\] \\{ --window-light[^}]*\\}`))?.[0] ?? '';
    for (const v of ['--window-light:', '--window-light-op:', '--leaf:', '--leaf-op:']) assert.ok(rule.includes(v), `${theme} ${v}`);
  }
});

test('the window light sits behind the shelf and is hidden from screen readers', () => {
  const code = readFileSync(src('components/WindowLight.tsx'), 'utf8');
  assert.match(code, /aria-hidden="true"/);
  assert.match(code, /pointer-events-none/);
  assert.match(code, /var\(--window-light\)/);
  assert.match(code, /var\(--leaf\)/);
  assert.match(readFileSync(src('components/EchoBookshelf.tsx'), 'utf8'), /<WindowLight \/>/);
});

test('the lamp scene and the doodles are gone', () => {
  assert.ok(!existsSync(src('components/ReadingCorner.tsx')));
  assert.ok(!/--corner-|doodle/i.test(css));
});
