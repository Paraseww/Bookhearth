'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  activateClaude, activateChatGpt, cancelChatGptLogin, cancelClaudeLogin, chatGptLogout, claudeLogout, getChatGptLoginState,
  getChatGptStatus, getClaudeLoginState, getClaudeStatus, getModelConfig, startChatGptLogin, startClaudeLogin, submitClaudeLoginCode,
  updateModelConfig,
} from './api';
import { chatgptSignInLink, claudeSignInLink, type AiId } from './ai';
import type { AiLoginState, ChatGptStatus, ClaudeEngineStatus, ModelConfigResponse } from './types';

const API = {
  claude_code: { state: getClaudeLoginState, cancel: cancelClaudeLogin, use: activateClaude, signOut: claudeLogout, link: claudeSignInLink },
  chatgpt: { state: getChatGptLoginState, cancel: cancelChatGptLogin, use: activateChatGpt, signOut: chatGptLogout, link: chatgptSignInLink },
};

const POLL_MS = 2000;
const LOOK_MS = 5000;

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

export interface SignIn {
  ai: AiId;
  /** The company's own sign-in page. */
  link: string | null;
  /** ChatGPT's "Use a code instead": the code to type on OpenAI's page. */
  userCode: string | null;
}

/** Both AIs' status, the sign-in that is waiting, and what the reader can do about them. Used by the first screen
 * and by the "Your AI" window; loads when it appears. */
export function useAi(onConfigUpdated: (updated: ModelConfigResponse) => void) {
  const [claude, setClaude] = useState<ClaudeEngineStatus | null>(null);
  const [chatgpt, setChatgpt] = useState<ChatGptStatus | null>(null);
  const [signIn, setSignIn] = useState<SignIn | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(
    async (fresh = false) => {
      const [c, g] = await Promise.all([getClaudeStatus(fresh), getChatGptStatus(fresh)]);
      const config = await getModelConfig();
      setClaude({ ...c, signed_in: c.app.signed_in, plan: c.app.plan ?? null }); // Claude has one sign-in inside Echo
      setChatgpt(g);
      onConfigUpdated(config);
    },
    [onConfigUpdated]
  );
  // The latest refresh: `onConfigUpdated` may change on every render, and that must not reload the window.
  const refreshRef = useRef(refresh);
  useEffect(() => {
    refreshRef.current = refresh;
  });

  /** Shows where a sign-in stands: waiting, finished, or ended with a reason. */
  const follow = useCallback(async (ai: AiId, state: AiLoginState) => {
    if (state.phase === 'starting') return;
    if (state.phase === 'waiting') {
      setSignIn({ ai, link: API[ai].link(state.authorization_url), userCode: state.user_code ?? null });
      return;
    }
    setSignIn(null);
    if (state.phase === 'succeeded') await refreshRef.current(true);
    else if (state.phase === 'failed' || state.phase === 'expired') setError(state.message);
  }, []);

  // Fresh status, and a sign-in already waiting, when the screen appears.
  useEffect(() => {
    let live = true;
    refreshRef.current(true).catch((err) => live && setError(errorText(err, 'Echo could not check your AI.')));
    for (const ai of ['claude_code', 'chatgpt'] as const) {
      API[ai].state().then((s) => live && s.phase === 'waiting' && void follow(ai, s)).catch(() => {});
    }
    return () => {
      live = false;
    };
  }, [follow]);

  // While a sign-in waits, look every two seconds whether it finished in the browser.
  const waitingFor = signIn?.ai;
  useEffect(() => {
    if (!waitingFor) return;
    let live = true;
    const timer = window.setInterval(() => {
      API[waitingFor]
        .state()
        .then((s) => {
          if (live && s.phase !== 'waiting') return follow(waitingFor, s);
        })
        .catch(() => {}); // the next tick tries again
    }, POLL_MS);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [waitingFor, follow]);

  // Nothing waiting: keep the cards true while they are on screen.
  const idle = !signIn && busy === null;
  useEffect(() => {
    if (!idle) return;
    const timer = window.setInterval(() => void refreshRef.current().catch(() => {}), LOOK_MS);
    return () => window.clearInterval(timer);
  }, [idle]);

  const run = async (kind: string, action: () => Promise<unknown>, fallback: string) => {
    setBusy(kind);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, fallback));
    } finally {
      setBusy(null);
    }
  };

  const begin = async (ai: AiId, withCode = false) => {
    const state = ai === 'chatgpt' ? await startChatGptLogin(withCode) : await startClaudeLogin();
    await follow(ai, state);
    const link = state.phase === 'waiting' ? API[ai].link(state.authorization_url) : null;
    // ChatGPT's program opens its page itself; Claude's page is opened here.
    if (ai === 'claude_code' && link) window.open(link, '_blank', 'noopener,noreferrer');
  };

  return {
    claude,
    chatgpt,
    signIn,
    busy,
    error,
    reload: () => run('load', () => refresh(true), 'Echo could not check your AI.'),
    startSignIn: (ai: AiId, withCode = false) =>
      run(`sign-in:${ai}`, () => begin(ai, withCode), 'The sign-in could not start.'),
    /** Signs this account out of Echo and starts a new sign-in: another account, or the same one again. */
    changeAccount: (ai: AiId) =>
      run(`sign-in:${ai}`, async () => { await API[ai].signOut(true); await begin(ai); await refresh(); }, 'The sign-in could not start.'),
    submitCode: (code: string) =>
      run('code', async () => follow('claude_code', await submitClaudeLoginCode(code)), 'The sign-in could not finish.'),
    cancel: () =>
      run(
        'cancel',
        async () => {
          if (signIn) await API[signIn.ai].cancel();
          setSignIn(null);
        },
        'The sign-in could not be cancelled.'
      ),
    use: (ai: AiId) => run(`use:${ai}`, async () => { await API[ai].use(); await refresh(); }, 'Echo could not use that account.'),
    signOut: (ai: AiId) => run(`out:${ai}`, async () => { await API[ai].signOut(); await refresh(true); }, 'Echo could not sign you out.'),
    setModel: (model: string) =>
      run('model', async () => onConfigUpdated(await updateModelConfig('claude_code', model)), 'Echo could not change the model.'),
  };
}

export type Ai = ReturnType<typeof useAi>;
