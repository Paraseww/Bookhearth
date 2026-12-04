import { test } from 'node:test';
import assert from 'node:assert/strict';
import { captionText } from '../src/lib/captions.ts';

test('a block wrapped in single asterisks is a caption; its text comes without them', () => {
  assert.equal(
    captionText('*Figure 1.2 The state vector of the quantum coin. (c) The state |K⟩ is a superposition.*'),
    'Figure 1.2 The state vector of the quantum coin. (c) The state |K⟩ is a superposition.',
  );
  assert.equal(captionText('  *Table 3: Results*  '), 'Table 3: Results');
});

test('other blocks are not captions', () => {
  assert.equal(captionText('**Notes**'), null); // bold
  assert.equal(captionText('* a bulleted item'), null); // a list
  assert.equal(captionText('He said *yes* and left.'), null); // one word in italics
  assert.equal(captionText('*Figure 1 one line*\n*Figure 2 another*'), null); // two lines
  assert.equal(captionText('**'), null);
  assert.equal(captionText(''), null);
});
