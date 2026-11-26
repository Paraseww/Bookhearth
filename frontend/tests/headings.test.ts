import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isSubheading, fuseHeadingPair, headingText } from '../src/lib/headings.ts';

test('a marked heading is a heading even when it ends in punctuation', () => {
  assert.equal(isSubheading('## 1. Be direct.'), true);
  assert.equal(isSubheading('## To ask a man for support:'), true);
  assert.equal(isSubheading('## 3. Use "would you" or "will you" phrases.'), true);
});

test('a long marked heading is still a heading', () => {
  assert.equal(isSubheading('## ' + 'word '.repeat(40).trim()), true);
});

test('unmarked sentences ending in punctuation are not headings', () => {
  assert.equal(isSubheading('He went home.'), false);
  assert.equal(isSubheading('Love, Samantha'), false);
});

test('two marked headings are never glued into one line', () => {
  assert.equal(fuseHeadingPair('## Say', "## Don't Say"), null);
});

test('an unmarked wrapped title is still glued, with no stray marks', () => {
  assert.equal(fuseHeadingPair('TEN COMMON COMPLAINTS THAT ARE EASILY', 'MISINTERPRETED'), 'TEN COMMON COMPLAINTS THAT ARE EASILY MISINTERPRETED');
  const glued = fuseHeadingPair('## Understanding Your', 'Primary Needs');
  assert.equal(glued, '## Understanding Your Primary Needs');
  assert.equal(fuseHeadingPair('Understanding Your', '## Primary Needs'), 'Understanding Your Primary Needs');
});

test('the shown heading text never contains a # mark', () => {
  assert.equal(headingText('## 1. Be direct.'), '1. Be direct.');
  assert.equal(headingText('# Chapter 12'), 'Chapter 12');
  assert.equal(headingText('## Say ## Don’t Say'), 'Say Don’t Say');
});
