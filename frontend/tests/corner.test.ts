import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';

// The shelf's background is one quiet scene, a reading corner: a floor lamp leaning over the shelf with its light, and
// a plant (user picked C, 2026-12-21; replaces the doodles).
const src = (p: string) => new URL(`../src/${p}`, import.meta.url);
const css = readFileSync(src('app/globals.css'), 'utf8');

test('every theme gives the corner a line tone and a light', () => {
  for (const theme of ['cream', 'sepia', 'dark']) {
    const rule = css.match(new RegExp(`:root\\[data-theme='${theme}'\\] \\{ --corner-line[^}]*\\}`))?.[0] ?? '';
    for (const v of ['--corner-line:', '--corner-light:', '--corner-light-op:']) assert.ok(rule.includes(v), `${theme} ${v}`);
  }
});

test('the reading corner sits behind the shelf, is hidden from screen readers and on phones', () => {
  const code = readFileSync(src('components/ReadingCorner.tsx'), 'utf8');
  assert.match(code, /aria-hidden="true"/);
  assert.match(code, /pointer-events-none/);
  assert.match(code, /hidden sm:block/);
  assert.match(code, /var\(--corner-light\)/);
  const shelf = readFileSync(src('components/EchoBookshelf.tsx'), 'utf8');
  assert.match(shelf, /<ReadingCorner \/>/);
});

test('the doodles are gone', () => {
  assert.ok(!/doodle/i.test(css));
  for (const t of ['cream', 'sepia', 'dark']) assert.ok(!existsSync(new URL(`../public/doodles-${t}.svg`, import.meta.url)), t);
});
