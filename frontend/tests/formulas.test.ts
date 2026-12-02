import { test } from 'node:test';
import assert from 'node:assert/strict';
import { extractFormulas, formulaTokenIndex, formulaAlt } from '../src/lib/formulas.ts';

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
