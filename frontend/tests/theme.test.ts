import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PALETTES, THEME_LABELS, contrastRatio, type ReaderTheme } from '../src/lib/theme.ts';

const themes = Object.keys(PALETTES) as ReaderTheme[];

test('contrast of black on white is about 21', () => {
  assert.ok(Math.abs(contrastRatio('#000000', '#FFFFFF') - 21) < 0.01);
});

test('Night is the label of the dark theme', () => {
  assert.equal(THEME_LABELS.dark, 'Night');
  assert.equal(THEME_LABELS.cream, 'Cream');
  assert.equal(THEME_LABELS.sepia, 'Sepia');
});

for (const t of themes) {
  test(`${t} palette is readable`, () => {
    const p = PALETTES[t];
    assert.ok(contrastRatio(p.ink, p.page) >= 4.5, 'ink/page');
    assert.ok(contrastRatio(p.muted, p.page) >= 4.5, 'muted/page');
    assert.ok(contrastRatio(p.ink, p.paper) >= 4.5, 'ink/paper');
    assert.ok(contrastRatio(p.line, p.page) >= 3, 'line/page');
    assert.ok(contrastRatio(p.fixed, p.paper) >= 3, 'fixed/paper');
  });
}
