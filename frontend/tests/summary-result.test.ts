import { test } from 'node:test';
import assert from 'node:assert/strict';
import { usableSummary, SUMMARY_FAILED } from '../src/lib/summaryResult.ts';

test('a summary Claude could not make is an error, not an empty summary', () => {
  assert.throws(() => usableSummary({ quick_summary: '', error: 'limit' }), { message: SUMMARY_FAILED });
  assert.throws(() => usableSummary({ quick_summary: '   ' }), { message: SUMMARY_FAILED });
  const ok = { quick_summary: 'Stephen starts school.' };
  assert.equal(usableSummary(ok), ok);
});
