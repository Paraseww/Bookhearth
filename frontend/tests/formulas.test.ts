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
