import { test } from 'node:test';
import assert from 'node:assert/strict';
import { agentBusy, textChanged, type AgentState } from '../src/lib/agent.ts';

const state = (steps: Record<string, string>): AgentState => ({
  steps: Object.fromEntries(Object.entries(steps).map(([k, v]) => [k, { status: v, error: null }])),
  rules_version: 'x',
});

test('the agent is busy while a step runs or the next one is about to start', () => {
  assert.equal(agentBusy(state({ extract: 'done', layout: 'running', guide: 'waiting' })), true);
  assert.equal(agentBusy(state({ extract: 'done', layout: 'done', guide: 'waiting', fix: 'waiting' }), true), true);
  assert.equal(agentBusy(state({ extract: 'done', layout: 'done', guide: 'waiting' })), false);
  assert.equal(agentBusy(state({ extract: 'done', layout: 'done', guide: 'failed' }), true), false);
  assert.equal(agentBusy(null), false);
});

test('the text changed when the layout or fix step has just finished', () => {
  const before = state({ layout: 'running', fix: 'waiting' });
  assert.equal(textChanged(before, state({ layout: 'done', fix: 'waiting' })), true);
  assert.equal(textChanged(state({ layout: 'done', fix: 'running' }), state({ layout: 'done', fix: 'done' })), true);
  assert.equal(textChanged(state({ layout: 'done' }), state({ layout: 'done' })), false);
  assert.equal(textChanged(null, state({ layout: 'done' })), false);
  assert.equal(textChanged(before, state({ layout: 'running' })), false);
});
