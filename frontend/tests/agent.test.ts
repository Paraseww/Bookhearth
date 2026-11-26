import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pollDelay, textChanged, type AgentState } from '../src/lib/agent.ts';

const state = (steps: Record<string, string>): AgentState => ({
  steps: Object.fromEntries(Object.entries(steps).map(([k, v]) => [k, { status: v, error: null }])),
  rules_version: 'x',
});

test('poll fast while a step runs, slowly while steps wait, never after a failure or when all is done', () => {
  assert.equal(pollDelay(state({ extract: 'done', layout: 'running', guide: 'waiting' })), 3000);
  // the agent may be busy with another chapter, or between two steps: keep looking, slowly
  assert.equal(pollDelay(state({ extract: 'done', layout: 'done', guide: 'waiting' })), 10000);
  assert.equal(pollDelay(state({ extract: 'done', layout: 'done', guide: 'failed', fix: 'waiting' })), null);
  assert.equal(pollDelay(state({ extract: 'done', layout: 'done' })), null);
  assert.equal(pollDelay(null), null);
});

test('the text changed when the layout or fix step has just finished', () => {
  const before = state({ layout: 'running', fix: 'waiting' });
  assert.equal(textChanged(before, state({ layout: 'done', fix: 'waiting' })), true);
  assert.equal(textChanged(state({ layout: 'done', fix: 'running' }), state({ layout: 'done', fix: 'done' })), true);
  assert.equal(textChanged(state({ layout: 'done' }), state({ layout: 'done' })), false);
  assert.equal(textChanged(null, state({ layout: 'done' })), false);
  assert.equal(textChanged(before, state({ layout: 'running' })), false);
});
