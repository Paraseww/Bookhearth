import { test } from 'node:test';
import assert from 'node:assert/strict';
import { marbling, marbleTones, marbleFlow, MARBLE_VIEW } from '../src/lib/marbling.ts';
import { COVER_PALETTE, shelfStyles } from '../src/lib/shelf.ts';
import { contrastRatio } from '../src/lib/theme.ts';

const BG = '#6E2A2A';
const ids = (n: number) => Array.from({ length: n }, (_, i) => `book${i * 7919 + 13}`);

test('marbling is deterministic per book', () => {
  assert.deepEqual(marbling('7319b8d884ed8aec', BG), marbling('7319b8d884ed8aec', BG));
});

test('books get different marbling', () => {
  const all = ids(20).map((id) => marbling(id, BG).map((l) => l.d).join('|'));
  assert.equal(new Set(all).size, 20);
});

test('six to eight lines, three tones, set opacities', () => {
  for (const id of ids(30)) {
    const lines = marbling(id, BG);
    const tones = marbleTones(BG);
    assert.ok(lines.length >= 6 && lines.length <= 8, `${id}: ${lines.length}`);
    for (const l of lines) {
      assert.ok(tones.includes(l.color), l.color);
      assert.ok([0.5, 0.35, 0.3].includes(l.opacity), String(l.opacity));
    }
  }
});

test('all three flows appear', () => {
  assert.equal(new Set(ids(30).map(marbleFlow)).size, 3);
});

test('paths are finite and near the cover', () => {
  assert.deepEqual(MARBLE_VIEW, { w: 100, h: 140 });
  for (const id of ids(30)) {
    for (const l of marbling(id, BG)) {
      assert.match(l.d, /^M/);
      const nums = (l.d.match(/-?\d+(\.\d+)?/g) ?? []).map(Number);
      assert.ok(nums.length >= 6);
      nums.forEach((v, i) => {
        assert.ok(Number.isFinite(v));
        // Numbers come in x, y pairs.
        if (i % 2 === 0) assert.ok(v >= -20 && v <= 120, `x ${v}`);
        else assert.ok(v >= -20 && v <= 160, `y ${v}`);
      });
    }
  }
});

const lum = (c: string) => contrastRatio(c, '#000000');

test('tones: tint lighter, shade darker than the cover', () => {
  for (const { bg } of COVER_PALETTE) {
    const [tint, cream, shade] = marbleTones(bg);
    assert.match(tint, /^#[0-9A-F]{6}$/i);
    assert.match(shade, /^#[0-9A-F]{6}$/i);
    assert.equal(cream, '#F3E9D2');
    assert.ok(lum(tint) > lum(bg) && lum(bg) > lum(shade), bg);
  }
});

test('tones stay distinct on extra colours', () => {
  for (const { bg } of shelfStyles(ids(60))) {
    const [tint, , shade] = marbleTones(bg);
    assert.ok(tint.toLowerCase() !== bg.toLowerCase() && shade.toLowerCase() !== bg.toLowerCase(), bg);
  }
});

test('marbling is valid for odd ids and differs between near-identical ids', () => {
  for (const id of ['', 'a', 'ab12', 'ab13']) {
    const lines = marbling(id, BG);
    assert.ok(lines.length >= 6);
    assert.ok(lines.every((l) => !l.d.includes('NaN')));
  }
  assert.notEqual(marbling('ab12', BG).map((l) => l.d).join(), marbling('ab13', BG).map((l) => l.d).join());
});
