import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SKIP_AI_UPLOAD_PROMPT_KEY, shouldAskAiOnUpload } from '../src/lib/aiPrompt.ts';

const storage = (value: string | null) => ({ getItem: () => value });
const broken = { getItem: (): string | null => { throw new Error('blocked'); } };

test('asks when AI is not connected and the person did not opt out', () => {
  assert.equal(shouldAskAiOnUpload(false, storage(null)), true);
});

test('never asks when AI is connected', () => {
  assert.equal(shouldAskAiOnUpload(true, storage(null)), false);
});

test('does not ask after "Don\'t ask again"', () => {
  assert.equal(shouldAskAiOnUpload(false, storage('1')), false);
});

test('asks when storage cannot be read', () => {
  assert.equal(shouldAskAiOnUpload(false, broken), true);
});

test('storage key', () => {
  assert.equal(SKIP_AI_UPLOAD_PROMPT_KEY, 'echo.skipAiUploadPrompt');
});
