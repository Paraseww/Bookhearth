'use client';

import React from 'react';
import { AI_NAMES, FREE_CLAUDE, cardState, refusedText, type AiId, type AiStatus } from '@/lib/ai';
import { useAi } from '@/lib/useAi';
import type { ModelConfigResponse } from '@/lib/types';
import { AiProblem, AiSignIn, LINK, PRIMARY, QUIET } from './AiSignIn';

const CARDS: { id: AiId; by: string; plan: string }[] = [
  { id: 'claude_code', by: 'by Anthropic', plan: 'Needs a paid Claude plan, such as Pro or Max.' },
  { id: 'chatgpt', by: 'by OpenAI', plan: 'Best with Plus or Pro, for more chapters a day. A free account works too, with a smaller daily limit.' },
];

/** The first screen: Echo needs one AI, signed in with the reader's own plan, before anything else. */
export const ChooseAi: React.FC<{ onConfigUpdated: (updated: ModelConfigResponse) => void }> = ({ onConfigUpdated }) => {
  const ai = useAi(onConfigUpdated);

  const button = (id: AiId, status: AiStatus | null) => {
    if (!status) return <p className="py-2.5 text-center text-sm text-muted">One moment…</p>;
    const state = cardState(status);
    if (state === 'missing') {
      return (
        <div className="space-y-2 text-xs leading-relaxed text-muted">
          <p>
            The {AI_NAMES[id]} program isn’t on this computer yet.{' '}
            {id === 'claude_code' && ai.claude && (
              <a href={ai.claude.install_url} target="_blank" rel="noopener noreferrer" className="text-ink underline">
                Get it from Anthropic
              </a>
            )}
          </p>
          <button type="button" onClick={ai.reload} disabled={ai.busy !== null} className={QUIET}>
            {ai.busy === 'load' ? 'Checking…' : 'Check again'}
          </button>
        </div>
      );
    }
    if (state === 'free-plan' || state === 'refused') {
      return (
        <div className="space-y-2">
          <p role="status" className="text-xs leading-relaxed">{state === 'refused' ? refusedText(id) : `${FREE_CLAUDE} You can also use ChatGPT.`}</p>
          <button type="button" onClick={() => ai.changeAccount(id)} disabled={ai.busy !== null} className={`${QUIET} w-full`}>
            {ai.busy === `sign-in:${id}` ? 'One moment…' : state === 'refused' ? 'Sign in again' : 'Sign in with another account'}
          </button>
        </div>
      );
    }
    const use = state !== 'sign-in';
    const working = ai.busy === `${use ? 'use' : 'sign-in'}:${id}`;
    return (
      <button type="button" onClick={() => (use ? ai.use(id) : ai.startSignIn(id))} disabled={ai.busy !== null} className={`${PRIMARY} w-full`}>
        {working ? 'One moment…' : use ? `Use ${AI_NAMES[id]}` : `Sign in with ${AI_NAMES[id]}`}
      </button>
    );
  };

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-10 font-serif text-ink">
      {ai.signIn ? (
        <div className="w-full max-w-lg">
          <h1 className="mb-6 text-center text-3xl font-semibold">Sign in to {AI_NAMES[ai.signIn.ai]}</h1>
          <AiProblem text={ai.error} />
          <AiSignIn ai={ai} signIn={ai.signIn} />
          <p className="mt-6 text-center">
            <button type="button" onClick={ai.cancel} disabled={ai.busy === 'cancel'} className={LINK}>
              Back to both choices
            </button>
          </p>
        </div>
      ) : (
        <div className="w-full max-w-2xl">
          <h1 className="text-center text-3xl font-semibold">Choose your AI</h1>
          <p className="mx-auto mb-7 mt-3 max-w-lg text-center text-sm leading-relaxed text-muted">
            Echo uses it to prepare your books for listening: summaries, character voices and fixing misread words.
          </p>
          <AiProblem text={ai.error} />
          <div className="grid gap-4 sm:grid-cols-2">
            {CARDS.map((card) => (
              <section key={card.id} aria-label={AI_NAMES[card.id]} className="flex flex-col rounded border border-hairline bg-paper p-5">
                <h2 className="text-xl font-semibold">{AI_NAMES[card.id]}</h2>
                <p className="text-xs text-muted">{card.by}</p>
                <p className="mb-5 mt-3 flex-1 text-sm leading-relaxed">{card.plan}</p>
                {button(card.id, card.id === 'chatgpt' ? ai.chatgpt : ai.claude)}
              </section>
            ))}
          </div>
          <p className="mt-6 text-center text-xs leading-relaxed text-muted">
            You need only one, and you can change it later.
            <br />
            You sign in on the company’s own page. Echo never sees your password.
          </p>
        </div>
      )}
    </main>
  );
};
