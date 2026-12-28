import { test } from 'node:test';
import assert from 'node:assert/strict';
import { blendsLikeText, extractFormulas, formulaTokenIndex, formulaAlt } from '../src/lib/formulas.ts';

const NAME = '0123456789abcdef_formula_fedcba9876543210.png';

test('each equation marker becomes its own token paragraph', () => {
  const text = `It is:\n\n<!-- echo:formula ${NAME} 11.2 -->\n\nSo it holds.\n\n<!-- echo:formula ${NAME} -->`;
  const { text: out, formulas } = extractFormulas(text);
  const paras = out.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean);
  assert.deepEqual(paras.map(formulaTokenIndex), [null, 0, null, 1]);
  assert.deepEqual(formulas, [{ name: NAME, label: '11.2' }, { name: NAME, label: '' }]);
});

test('text without equations is unchanged', () => {
  const text = 'Plain words.\n\n<!-- echo:contents -->\n- A {{page:1}}\n<!-- /echo:contents -->';
  assert.deepEqual(extractFormulas(text), { text, formulas: [] });
  assert.equal(formulaTokenIndex('Plain words.'), null);
});

test('the picture has a readable name for screen readers', () => {
  assert.equal(formulaAlt({ name: NAME, label: '11.2' }), 'Equation 11.2');
  assert.equal(formulaAlt({ name: NAME, label: '' }), 'Equation');
});

const FIG = '0123456789abcdef_figure_fedcba9876543210.png';

test('figures, tables, charts and contents pages become picture tokens too', () => {
  const text = `Intro.\n\n<!-- echo:figure ${FIG} table -->\n\n*Table 1 Steps.*\n\n<!-- echo:figure ${FIG} picture -->`;
  const { text: out, formulas } = extractFormulas(text);
  const paras = out.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean);
  assert.deepEqual(paras.map(formulaTokenIndex), [null, 0, null, 1]);
  assert.deepEqual(formulas, [
    { name: FIG, label: '', kind: 'table' },
    { name: FIG, label: '', kind: 'picture' },
  ]);
  assert.equal(formulaAlt(formulas[0]), 'Table');
  assert.equal(formulaAlt(formulas[1]), 'Figure');
  assert.equal(formulaAlt({ name: FIG, label: '', kind: 'contents' }), 'Contents page');
  assert.equal(formulaAlt({ name: FIG, label: '', kind: 'chart' }), 'Chart');
});

test('contents pages and charts blend in like equations; figures and tables keep their colours', () => {
  assert.equal(blendsLikeText({ name: FIG, label: '11.2' }), true);
  assert.equal(blendsLikeText({ name: FIG, label: '', kind: 'contents' }), true);
  assert.equal(blendsLikeText({ name: FIG, label: '', kind: 'chart' }), true);
  assert.equal(blendsLikeText({ name: FIG, label: '', kind: 'picture' }), false);
  assert.equal(blendsLikeText({ name: FIG, label: '', kind: 'table' }), false);
});

test('figures and tables blend into the page in Cream and Sepia, and keep their white card in Night', async () => {
  const { readFileSync } = await import('node:fs');
  const css = readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /:root\[data-theme='cream'\] \.echo-figure,\s*:root\[data-theme='sepia'\] \.echo-figure\s*\{\s*mix-blend-mode: multiply;/);
  assert.match(css, /:root\[data-theme='dark'\] \.echo-figure \{ background: #fff;/);
});

test("an EPUB's own pictures (jpg, gif, webp, svg) are read too", () => {
  for (const ext of ['jpg', 'gif', 'webp', 'svg']) {
    const name = `0123456789abcdef_figure_fedcba9876543210.${ext}`;
    const { formulas } = extractFormulas(`Text.\n\n<!-- echo:figure ${name} picture -->`);
    assert.deepEqual(formulas, [{ name, label: '', kind: 'picture' }]);
  }
});

// A cut picture that is only dark ink on the page blends in like text whatever Docling called it (user,
// 2026-12-22: a chart's first page blended in and its next page, labelled a table, sat on a white card).
import { inkOnly } from '../src/lib/formulas.ts';

function picture(w: number, h: number, paint: (x: number, y: number) => [number, number, number, number]): Uint8ClampedArray {
  const px = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) px.set(paint(x, y), (y * w + x) * 4);
  return px;
}

test('inkOnly: black text on a see-through page blends in', () => {
  const text = picture(40, 20, (x, y) => (y % 5 === 0 && x % 3 !== 0 ? [20, 20, 20, 255] : [0, 0, 0, 0]));
  assert.equal(inkOnly(text), true);
});

test('inkOnly: a little grey shading and grey lines still count as ink', () => {
  const ruled = picture(40, 20, (x, y) => (y === 0 ? [120, 120, 120, 255] : x < 4 ? [235, 235, 235, 255] : [0, 0, 0, 0]));
  assert.equal(inkOnly(ruled), true);
});

test('inkOnly: black text on a white page cut with its paper blends in too', () => {
  const paper = picture(40, 20, (x, y) => (y % 5 === 0 && x % 3 !== 0 ? [10, 10, 10, 255] : [250, 250, 250, 255]));
  assert.equal(inkOnly(paper), true);
});

test('inkOnly: colour, a photo or a filled picture keeps its card', () => {
  const coloured = picture(40, 20, (x) => (x < 10 ? [200, 40, 40, 255] : [0, 0, 0, 0]));
  const photo = picture(40, 20, (x, y) => [(x * 6) % 255, (y * 12) % 255, 90, 255]);
  const greyPhoto = picture(40, 20, (x, y) => [(x * 6) % 255, (x * 6) % 255, (x * 6) % 255, 255]);
  const empty = picture(10, 10, () => [0, 0, 0, 0]);
  assert.equal(inkOnly(coloured), false);
  assert.equal(inkOnly(photo), false);
  assert.equal(inkOnly(greyPhoto), false);
  assert.equal(inkOnly(empty), false);
});

// Pictures cut from a PDF page show their letters at the reader's text size (user, 2026-12-22).
import { CUT_SCALE, pictureWidth } from '../src/lib/formulas.ts';

test('pictureWidth: the book letters come out as big as the reader text', () => {
  // A 300 pt wide picture from a book whose small letters are 5 pt high, read at 20 px (Echo's small
  // letters are half its size: 10 px). 1 pt of the book shows as 2 px: 600 px.
  assert.equal(pictureWidth(300 * CUT_SCALE, 5, 20), 600);
  // Bigger reader text, bigger picture.
  assert.equal(pictureWidth(300 * CUT_SCALE, 5, 24), 720);
});

test('pictureWidth: unknown sizes leave the picture as it is', () => {
  assert.equal(pictureWidth(900, null, 20), null);
  assert.equal(pictureWidth(900, 0, 20), null);
  assert.equal(pictureWidth(0, 5, 20), null);
});

import { zoomView } from '../src/lib/formulas.ts';

test('enlarged pictures are clearly bigger and never run off the screen unannounced (user, 2026-12-22)', () => {
  const laptop = { w: 1536, h: 890 };
  // Mars ch 11 chart: shown 727 px on the page; whole on the screen at 1171 px (1.6x).
  assert.deepEqual(zoomView({ w: 1354, h: 927 }, 727, laptop), { w: 1171, h: 802, scrolls: false });
  // Mars ch 10 tall chart: fitting it whole would make it smaller than the page, so fill the width and scroll.
  assert.deepEqual(zoomView({ w: 1271, h: 1775 }, 757, laptop), { w: 1271, h: 1775, scrolls: true });
  // Never past the picture's own pixels.
  assert.deepEqual(zoomView({ w: 600, h: 200 }, 400, laptop), { w: 600, h: 200, scrolls: false });
  // Hardly bigger: not offered.
  assert.equal(zoomView({ w: 450, h: 200 }, 400, laptop), null);
  // A phone: bigger than the screen, scrolled both ways.
  assert.deepEqual(zoomView({ w: 1354, h: 927 }, 342, { w: 390, h: 800 }), { w: 684, h: 468, scrolls: true });
});
