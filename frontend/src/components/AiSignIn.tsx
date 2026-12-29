'use client';

import React, { useState } from 'react';
import type { Ai, SignIn } from '@/lib/useAi';

export const PRIMARY =
  'inline-block rounded border border-ink bg-ink px-4 py-2.5 text-center text-sm font-semibold text-paper transition hover:opacity-90 disabled:opacity-50';
export const QUIET =
  'inline-block rounded border border-line px-3 py-1.5 text-center text-xs text-ink transition hover:bg-page disabled:opacity-50';
export const LINK = 'text-sm text-ink underline underline-offset-2 disabled:opacity-50';

const WaitingLine: React.FC = () => (
  <div className="relative my-4 h-0.5 overflow-hidden bg-hairline" aria-hidden="true">
    <div className="echo-progress-bar absolute inset-y-0 w-1/3 bg-accent" />
  </div>
);

/** A problem in plain words, above the cards or the sign-in. */
export const AiProblem: React.FC<{ text: string | null }> = ({ text }) =>
  text ? (
    <p role="alert" className="mb-4 break-words rounded border border-ink px-3 py-2 text-sm text-ink">
      {text}
    </p>
  ) : null;

/** The step while a sign-in waits: the reader approves on the company's own page. */
export const AiSignIn: React.FC<{ ai: Ai; signIn: SignIn }> = ({ ai, signIn }) => {
  const [code, setCode] = useState('');
  const pageLink = (label: string, style: string) =>
    signIn.link && (
      <a href={signIn.link} target="_blank" rel="noopener noreferrer" className={style}>
        {label}
      </a>
    );

  if (signIn.ai === 'claude_code' || signIn.ai === 'google') {
    const page = signIn.ai === 'google' ? 'Google’s page' : 'Claude’s page';
    return (
      <div className="rounded border border-hairline bg-paper p-5 text-ink">
        <p className="mb-2 text-base font-semibold">Waiting for you to sign in…</p>
        <p className="text-sm leading-relaxed">Sign in on {page} and approve. Then copy the code it shows and paste it here.</p>
        <WaitingLine />
        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (code.trim()) void ai.submitCode(signIn.ai, code.trim());
          }}
        >
          <input
            type="text"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder={`Code from ${page}`}
            aria-label={`Code from ${page}`}
            autoComplete="off"
            spellCheck={false}
            className="min-w-0 flex-1 rounded border border-line bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-ink focus:outline-none"
          />
          <button type="submit" disabled={!code.trim() || ai.busy === 'code'} className={PRIMARY}>
            {ai.busy === 'code' ? 'Checking…' : 'Finish'}
          </button>
        </form>
        <div className="mt-4">{pageLink('Open the page again', QUIET)}</div>
      </div>
    );
  }

  if (signIn.ai === 'grok') {
    return (
      <div className="rounded border border-hairline bg-paper p-5 text-ink">
        <p className="mb-2 text-base font-semibold">Waiting for you to sign in…</p>
        <p className="mb-3 text-sm leading-relaxed">
          Your browser has opened Grok’s page. Sign in there, check that it shows this code, and approve. Bookhearth continues by itself.
        </p>
        <p className="select-all rounded border border-dashed border-line py-3 text-center text-3xl font-semibold tracking-widest">{signIn.userCode}</p>
        <WaitingLine />
        {pageLink('Open the page again', QUIET)}
      </div>
    );
  }

  if (signIn.userCode) {
    return (
      <div className="rounded border border-hairline bg-paper p-5 text-ink">
        <p className="mb-3 text-center text-sm">Type this code on OpenAI’s page.</p>
        <p className="select-all rounded border border-dashed border-line py-3 text-center text-3xl font-semibold tracking-widest">{signIn.userCode}</p>
        <p className="mb-4 mt-2 text-center text-xs text-muted">The code works for 15 minutes.</p>
        <p className="text-center">{pageLink('Open OpenAI’s page', PRIMARY)}</p>
        <WaitingLine />
        <p className="text-xs leading-relaxed text-muted">
          If the page refuses the code, turn on device codes in ChatGPT’s security settings, then try again.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded border border-hairline bg-paper p-5 text-ink">
      <p className="mb-2 text-base font-semibold">Waiting for you to sign in…</p>
      <p className="text-sm leading-relaxed">
        Your browser has opened OpenAI’s page. Sign in there and approve. Bookhearth continues by itself, with nothing to copy.
      </p>
      <WaitingLine />
      <div className="flex items-center justify-between gap-3">
        {pageLink('Open the page again', QUIET)}
        <button type="button" onClick={() => ai.startSignIn('chatgpt', true)} disabled={ai.busy !== null} className={LINK}>
          {ai.busy === 'sign-in:chatgpt' ? 'Getting a code…' : 'Use a code instead'}
        </button>
      </div>
    </div>
  );
};
