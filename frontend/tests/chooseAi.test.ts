import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { aiHint, hintText, withAiState, aiInUse, aiName, cardState, chatgptSignInLink, claudeSignInLink, googleSignInLink, grokSignInLink, AI_IDS, BEFORE_SIGN_IN, FREE_PLAN, requestsLine } from '../src/lib/ai.ts';

const config = (active: string, providers: { id: string; name: string }[]) => ({ active_provider: active, providers }) as never;
const both = [{ id: 'claude_code', name: 'Claude' }, { id: 'chatgpt', name: 'ChatGPT' }];

test('the AI in use is called by its name', () => {
  assert.equal(aiName(config('chatgpt', both)), 'ChatGPT');
  assert.equal(aiName(config('claude_code', both)), 'Claude');
  assert.equal(aiName(null), 'your AI');
});

test('the logo on the avatar is that of the AI in use', () => {
  assert.equal(aiInUse(config('chatgpt', both)), 'chatgpt');
  assert.equal(aiInUse(config('something_else', both)), null);
  assert.equal(aiInUse(null), null);
});

test('a refused account is never called in use', () => {
  assert.equal(cardState({ installed: true, signed_in: true, active: true, refused: true }), 'refused');
  assert.equal(cardState({ installed: true, signed_in: false, active: false, refused: true }), 'sign-in');
  assert.equal(cardState({ installed: true, signed_in: true, active: true, plan: 'free', refused: true }), 'free-plan');
});

test('a fresh look changes the button, and nothing is drawn again when nothing changed', () => {
  const before = { ...(config('chatgpt', both) as object), configured: true, set_up: true } as never;
  assert.equal(withAiState(before, { configured: true, set_up: true }), before);
  assert.equal(withAiState(before, { configured: false, set_up: true })?.configured, false);
  assert.equal(withAiState(null, { configured: true, set_up: true }), null);
  assert.match(read('app/page.tsx'), /getAiState\(\)/);
});

test('the shelf stays open when the AI cannot be used', () => {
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
  const code = read('components/AiSetup.tsx');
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

test('Grok is a third choice, with a paid plan only', () => {
  assert.equal(cardState({ installed: true, signed_in: true, active: false, plan: 'Free' }), 'free-plan');
  assert.match(FREE_PLAN.grok ?? '', /SuperGrok or SuperGrok Heavy/);
  assert.match(read('components/AiSetup.tsx'), /Needs a paid Grok plan: SuperGrok or SuperGrok Heavy\./);
  assert.ok(grokSignInLink('https://accounts.x.ai/oauth2/device?user_code=A'));
  for (const bad of ['http://accounts.x.ai/x', 'https://accounts.x.ai.evil.com/x', 'https://a:b@accounts.x.ai/x', 'https://cursor.com/x', null])
    assert.equal(grokSignInLink(bad), null, String(bad));
});

test('Gemini is a fourth choice, for any Google account, and says what Google may do with the text', () => {
  assert.deepEqual(AI_IDS, ['claude_code', 'chatgpt', 'google', 'grok']);
  assert.equal(cardState({ installed: true, signed_in: true, active: false }), 'use');
  assert.equal(FREE_PLAN.google, undefined);
  assert.match(BEFORE_SIGN_IN.google ?? '', /Google may use .* people at Google may read it/);
  assert.match(read('components/AiSetup.tsx'), /BEFORE_SIGN_IN\[/);
  assert.ok(googleSignInLink('https://accounts.google.com/o/oauth2/auth?x=1'));
  for (const bad of ['http://accounts.google.com/o/oauth2/auth', 'https://accounts.google.com.evil.com/x', 'https://a:b@accounts.google.com/x', 'https://google.com/x', null])
    assert.equal(googleSignInLink(bad), null, String(bad));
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
});

test('ChatGPT opens its own page: Echo must not open a second one', () => {
  const code = read('lib/useAi.ts');
  assert.equal(code.match(/window\.open/g)?.length, 1);
  assert.match(code, /ai !== 'chatgpt' && link\) window\.open/);
});

test('every AI problem has its own hint, with what to do', () => {
  const now = new Date(2026, 11, 27, 14, 0).getTime();
  const at = (problem: string | null, until: number | null = null, online = true) => {
    const h = aiHint({ ...(config('claude_code', both) as object), configured: problem === 'limit' || problem === null, set_up: true, problem, until } as never, online, now);
    return h && [hintText(h, 'claude_code'), h.stays];
  };
  assert.equal(at(null), null);
  assert.equal(aiHint(null, false), null);
  assert.deepEqual(at('missing'), ['The Claude program is missing. Click here to get it again.', true]);
  assert.deepEqual(at('signed-out'), ['You’re signed out of Claude. Click here to sign in.', true]);
  assert.deepEqual(at('no-plan'), ['This Claude account has no paid plan. Click here to see what you can do.', true]);
  assert.deepEqual(at('refused'), ['Claude didn’t accept your account. Check your plan, or click here to sign in again.', true]);
  assert.deepEqual(at('unreachable'), ['I can’t reach Claude now. Check your internet. You don’t need to sign in again.', false]);
  assert.deepEqual(at('limit', new Date(2026, 11, 27, 15, 45).getTime() / 1000), ['Your Claude plan is used up until 3:45 PM.', false]);
  assert.deepEqual(at('limit', new Date(2026, 11, 28, 9, 0).getTime() / 1000), ['Your Claude plan is used up until Monday, 9:00 AM.', false]);
  assert.deepEqual(at('limit'), ['Your Claude plan is used up for now. Try again a little later.', false]);
  assert.deepEqual(at('signed-out', null, false), ['No internet. Claude can help again when you’re back online.', false]);
});

test('a new reason is drawn even when the AI was already not connected', () => {
  const before = { ...(config('chatgpt', both) as object), configured: false, set_up: true, problem: 'unreachable', until: null } as never;
  assert.equal(withAiState(before, { configured: false, set_up: true, problem: 'unreachable', until: null }), before);
  assert.equal(withAiState(before, { configured: false, set_up: true, problem: 'signed-out', until: null })?.problem, 'signed-out');
});
