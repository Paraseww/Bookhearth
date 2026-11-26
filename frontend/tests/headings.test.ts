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

test('an unmarked wrapped title in capitals is still glued, with no stray marks', () => {
  assert.equal(fuseHeadingPair('TEN COMMON COMPLAINTS THAT ARE EASILY', 'MISINTERPRETED'), 'TEN COMMON COMPLAINTS THAT ARE EASILY MISINTERPRETED');
  assert.equal(fuseHeadingPair('## TEN COMMON COMPLAINTS', 'MISINTERPRETED'), '## TEN COMMON COMPLAINTS MISINTERPRETED');
});

test('only marked lines and lines in capitals are headings: no guessing from capitalised words', () => {
  assert.equal(isSubheading('1. Caring'), false);
  assert.equal(isSubheading('Women Need To Receive Men Need To Receive'), false);
  assert.equal(isSubheading('Dear Date'), false);
  assert.equal(isSubheading('1. For Anger'), false);
  assert.equal(isSubheading('Understanding Your Primary Needs'), false);
  assert.equal(isSubheading('WARNING SIGNS FOR MEN THAT SHE MAY BE GOING INTO HER WELL'), true);
  assert.equal(isSubheading('## Understanding Your Primary Needs'), true);
  assert.equal(fuseHeadingPair('Understanding Your', 'Primary Needs'), null);
});

test('the shown heading text never contains a # mark', () => {
  assert.equal(headingText('## 1. Be direct.'), '1. Be direct.');
  assert.equal(headingText('# Chapter 12'), 'Chapter 12');
  assert.equal(headingText('## Say ## Don’t Say'), 'Say Don’t Say');
});
