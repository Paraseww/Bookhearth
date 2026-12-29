import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pollDelay, restNote, textChanged, type AgentState } from '../src/lib/agent.ts';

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

test('a plan at its limit is told in plain words, with the time when it is known', () => {
  const now = new Date(2026, 11, 26, 14, 0).getTime();
  const until = (d: Date) => ({ ai: 'Claude', until: d.getTime() / 1000, known: true });
  const today = restNote(until(new Date(2026, 11, 26, 15, 45)), now);
  assert.match(today!, /^Your Claude plan has reached its limit until 3:45\sPM\. You can keep reading and listening/);
  assert.match(restNote(until(new Date(2026, 11, 28, 0, 0)), now)!, /until Monday, 12:00\sAM\./);
  assert.match(restNote(until(new Date(2027, 0, 20, 9, 0)), now)!, /until January 20, 9:00\sAM\./);
  const unknown = restNote({ ai: 'ChatGPT', until: now / 1000 + 1800, known: false }, now);
  assert.match(unknown!, /^Your ChatGPT plan has reached its limit for now\./);
  assert.equal(restNote(null, now), null);
  assert.equal(restNote(undefined, now), null);
});

test('Bookhearth keeps looking while the plan rests', () => {
  assert.equal(pollDelay({ ...state({ layout: 'done', guide: 'waiting' }), resting: { ai: 'Claude', until: 1, known: true } }), 10000);
});

test('an account that cannot be used is told, with what to do', () => {
  const note = restNote({ ai: 'Claude', until: 1, known: false, reason: 'account' });
  assert.equal(note, 'Bookhearth can’t use your Claude account right now. Open your profile to check it. You can keep reading and listening.');
});
