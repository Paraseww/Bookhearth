import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isAiRequiredError } from '../src/lib/api.ts';

const DETAIL = 'Choose your AI to use Bookhearth.';

test('isAiRequiredError is true for 409 with the exact detail', () => {
  assert.equal(isAiRequiredError(409, DETAIL), true);
});

test('isAiRequiredError is false for other statuses or details', () => {
  assert.equal(isAiRequiredError(500, DETAIL), false);
  assert.equal(isAiRequiredError(409, 'Something else'), false);
  assert.equal(isAiRequiredError(409, 'Choose your AI to use Bookhearth. '), false);
  assert.equal(isAiRequiredError(409, null), false);
});
