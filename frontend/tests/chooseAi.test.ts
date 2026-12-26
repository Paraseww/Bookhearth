import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { aiButtonLabel, aiName, cardState, chatgptSignInLink, claudeSignInLink, requestsLine } from '../src/lib/ai.ts';

const config = (active: string, providers: { id: string; name: string }[]) => ({ active_provider: active, providers }) as never;
const both = [{ id: 'claude_code', name: 'Claude' }, { id: 'chatgpt', name: 'ChatGPT' }];

test('the AI in use is called by its name', () => {
  assert.equal(aiName(config('chatgpt', both)), 'ChatGPT');
  assert.equal(aiName(config('claude_code', both)), 'Claude');
  assert.equal(aiName(null), 'your AI');
});

test('the button asks to check an AI that cannot be used', () => {
  assert.equal(aiButtonLabel({ ...(config('claude_code', both) as object), configured: true } as never), 'Your AI: Claude');
  assert.equal(aiButtonLabel({ ...(config('claude_code', both) as object), configured: false } as never), 'Check your AI');
  assert.match(read('app/page.tsx'), /configured \|\| modelConfig\?\.set_up/); // the shelf stays open
});

test('what a card offers', () => {
  assert.equal(cardState({ installed: false, signed_in: false, active: false }), 'missing');
  assert.equal(cardState({ installed: true, signed_in: false, active: false }), 'sign-in');
  assert.equal(cardState({ installed: true, signed_in: true, active: false }), 'use');
  assert.equal(cardState({ installed: true, signed_in: true, active: true }), 'in-use');
});

test('a free Claude plan cannot be used, whatever else is true', () => {
  assert.equal(cardState({ installed: true, signed_in: true, active: false, plan: 'free' }), 'free-plan');
  assert.equal(cardState({ installed: true, signed_in: true, active: true, plan: 'Free' }), 'free-plan');
  assert.equal(cardState({ installed: true, signed_in: true, active: true, plan: 'max' }), 'in-use');
  assert.equal(cardState({ installed: true, signed_in: true, active: false, plan: null }), 'free-plan');
  assert.equal(cardState({ installed: true, signed_in: false, active: false, plan: 'free' }), 'sign-in');
});

test('the cards say which plans work', () => {
  const code = read('components/ChooseAi.tsx');
  assert.match(code, /Needs a paid Claude plan, such as Pro or Max\./);
  assert.match(code, /Best with Plus or Pro/);
  assert.match(code, /free account works too/);
});

test('sign-in links only ever go to the company itself', () => {
  assert.ok(chatgptSignInLink('https://auth.openai.com/oauth/authorize?x=1'));
  for (const bad of ['http://auth.openai.com/x', 'https://auth.openai.com.evil.com/x', 'https://a:b@auth.openai.com/x', 'https://openai.com/x', 'x', null])
    assert.equal(chatgptSignInLink(bad), null, String(bad));
  assert.ok(claudeSignInLink('https://claude.com/oauth'));
  assert.equal(claudeSignInLink('https://auth.openai.com/x'), null);
});

test('use is told in requests, not tokens', () => {
  assert.equal(requestsLine(0), 'Today: no requests yet');
  assert.equal(requestsLine(1), 'Today: 1 request');
  assert.equal(requestsLine(6), 'Today: 6 requests');
});

const read = (name: string) => readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8');

test('the old Claude-only screens are gone and the new ones are used', () => {
  for (const old of ['AiGate', 'ClaudeAccountModal', 'ClaudeAccountButton', 'ClaudeCare'])
    assert.ok(!existsSync(new URL(`../src/components/${old}.tsx`, import.meta.url)), old);
  assert.match(read('app/page.tsx'), /<ChooseAi/);
  assert.match(read('app/page.tsx'), /<YourAi/);
});

test('ChatGPT opens its own page: Echo must not open a second one', () => {
  const code = read('lib/useAi.ts');
  assert.equal(code.match(/window\.open/g)?.length, 1);
  assert.match(code, /ai === 'claude_code' && link\) window\.open/);
});
