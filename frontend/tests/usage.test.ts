import { test } from 'node:test';
import assert from 'node:assert/strict';
import { usageLine } from '../src/lib/usage.ts';

test('no calls: no Claude use yet', () => {
  assert.equal(usageLine({ calls: 0, tokens: 0, cache_read: 0 }), 'No Claude use yet');
});

test('calls and rounded tokens in plain words', () => {
  assert.equal(usageLine({ calls: 1, tokens: 800, cache_read: 0 }), '1 call, about 800 tokens');
  assert.equal(usageLine({ calls: 3, tokens: 12_345, cache_read: 0 }), '3 calls, about 12k tokens');
  assert.equal(usageLine({ calls: 40, tokens: 1_234_567, cache_read: 0 }), '40 calls, about 1.2M tokens');
});
