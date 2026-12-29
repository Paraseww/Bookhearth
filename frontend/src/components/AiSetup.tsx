'use client';

import React, { useEffect, useState } from 'react';
import { getAiUsage } from '@/lib/api';
import { useOnline } from '@/lib/useOnline';
import { AI_IDS, AI_NAMES, BEFORE_SIGN_IN, FREE_PLAN, aiHint, cardState, hintText, refusedText, requestsLine, type AiId } from '@/lib/ai';
import type { Ai } from '@/lib/useAi';
import type { ModelConfigResponse } from '@/lib/types';
import { AiLogo } from './AiLogo';
import { AiProblem, AiSignIn, PRIMARY, QUIET } from './AiSignIn';
import { GetProgram } from './GetProgram';

const ABOUT: Record<AiId, { short: string; plan: string; page: string }> = {
  claude_code: { short: 'Paid plan', plan: 'Needs a paid Claude plan, such as Pro or Max.', page: 'Anthropic’s page' },
  chatgpt: { short: 'Free or paid', plan: 'Best with Plus or Pro, for more chapters a day. A free account works too, with a smaller daily limit.', page: 'OpenAI’s page' },
  google: { short: 'Free or paid', plan: 'Any personal Google account works, also a free one, with a weekly limit. Google AI Pro and Ultra give more.', page: 'Google’s page' },
  grok: { short: 'Paid plan', plan: 'Needs a paid Grok plan: SuperGrok or SuperGrok Heavy.', page: 'xAI’s page' },
};

/** These two show a code that the reader copies into Echo. */
const PASTES_CODE: readonly AiId[] = ['claude_code', 'google'];

const MODEL_LABELS: Record<string, string> = {
  sonnet: 'Sonnet (recommended)',
  haiku: 'Haiku (fastest, lightest on your plan)',
  opus: 'Opus (most capable, uses your plan fastest)',
  default: 'Claude’s own default',
};

const Step: React.FC<{ n: number; title: string; note?: string; state: 'done' | 'now' | 'later'; children?: React.ReactNode }> = ({ n, title, note, state, children }) => (
  <li className="flex gap-3 border-t border-hairline py-3 last:pb-0" aria-current={state === 'now' ? 'step' : undefined}>
    <span
      aria-hidden="true"
      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-sm ${state === 'done' ? 'border-fixed bg-fixed text-paper' : 'border-line'}`}
    >
      {state === 'done' ? '✓' : n}
    </span>
    <div className="min-w-0 flex-1">
      <p className={`text-sm leading-7 ${state === 'later' ? 'text-muted' : ''}`}>
        {title}
        {state === 'done' && <span className="sr-only"> (done)</span>}
      </p>
      {note && state !== 'done' && <p className="text-xs leading-relaxed text-muted">{note}</p>}
      {React.Children.toArray(children).length > 0 && <div className="mt-2.5">{children}</div>}
    </div>
  </li>
);

interface AiSetupOptions {
  ai: Ai;
  config: ModelConfigResponse | null;
  /** Which AI's part is open at first; none in the welcome. */
  first?: AiId | null;
}

interface AiSetupProps extends AiSetupOptions {
  /** The cards' colour: the other one than the screen behind them. */
  card?: 'bg-page' | 'bg-paper';
}

/** The parts of the set-up: the profile window shows them under each other, the welcome on the two pages of its book. */
export function useAiSetup({ ai, config, first = null }: AiSetupOptions) {
  const [picked, setPicked] = useState<AiId | null>(first);
  const [leaving, setLeaving] = useState(false);
  const [today, setToday] = useState<number | null>(null);

  // A sign-in that was already waiting when the screen appeared.
  const waitingFor = ai.signIn?.ai ?? null;
  useEffect(() => {
    if (waitingFor) setPicked(waitingFor);
  }, [waitingFor]);

  useEffect(() => {
    setLeaving(false);
    setToday(null);
    if (!picked) return;
    let live = true;
    getAiUsage(picked).then((u) => live && setToday(u.today.calls)).catch(() => {});
    return () => {
      live = false;
    };
  }, [picked]);

  const pick = (id: AiId | null) => {
    if (waitingFor && waitingFor !== id) void ai.cancel(); // a sign-in nobody watches must not change the AI later
    setPicked(id);
  };

  const small = (id: AiId) => {
    const status = ai.statuses[id];
    const state = status && cardState(status);
    if (state === 'in-use') return <span className="font-semibold text-fixed">In use</span>;
    if (state === 'use') return 'Ready';
    if (state === 'refused') return 'Sign in again';
    return ABOUT[id].short;
  };

  const steps = (id: AiId, missing: boolean) => {
    const name = AI_NAMES[id];
    const waiting = waitingFor === id ? ai.signIn : null;
    const pastes = PASTES_CODE.includes(id);
    const signInHere = waiting && (
      <>
        <AiSignIn ai={ai} signIn={waiting} />
        <button type="button" onClick={ai.cancel} disabled={ai.busy === 'cancel'} className={`${QUIET} mt-2.5`}>
          Cancel
        </button>
      </>
    );
    return (
      <>
        <h3 className="font-serif text-lg font-semibold">Set up {name}</h3>
        <p className="mt-0.5 text-sm leading-relaxed text-muted">{ABOUT[id].plan}</p>
        {BEFORE_SIGN_IN[id] && <p className="mt-2 text-xs leading-relaxed text-muted">{BEFORE_SIGN_IN[id]}</p>}
        <ol className="mt-4">
          <Step n={1} title={`Get the ${name} program`} state={missing ? 'now' : 'done'}>
            {missing && <GetProgram id={id} ai={ai} button={PRIMARY} />}
          </Step>
          <Step
            n={2}
            title={`Sign in on ${ABOUT[id].page}`}
            note={waiting ? undefined : 'Your browser opens it. Bookhearth never sees your password.'}
            state={missing ? 'later' : 'now'}
          >
            {!missing && !waiting && (
              <button type="button" onClick={() => ai.startSignIn(id)} disabled={ai.busy !== null} className={PRIMARY}>
                {ai.busy === `sign-in:${id}` ? 'One moment…' : `Sign in with ${name}`}
              </button>
            )}
            {!pastes && signInHere}
          </Step>
          {pastes && (
            <Step n={3} title="Copy the code and paste it here" note={waiting ? undefined : 'The page shows a code when you have signed in.'} state={waiting ? 'now' : 'later'}>
              {signInHere}
            </Step>
          )}
        </ol>
      </>
    );
  };

  const account = (id: AiId, state: 'use' | 'in-use' | 'refused' | 'free-plan') => {
    const name = AI_NAMES[id];
    const models = config?.providers.find((p) => p.id === id)?.popular_models ?? [];
    const who = (id === 'claude_code' && ai.claude?.app.email) || `Signed in with your ${id === 'google' ? 'Google account' : `${name} plan`}`;
    return (
      <>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="font-serif text-lg font-semibold">{name}</h3>
            <p className="truncate text-xs text-muted">{who}</p>
          </div>
          {state === 'use' && (
            <button type="button" onClick={() => ai.use(id)} disabled={ai.busy !== null} className={`${PRIMARY} shrink-0`}>
              {ai.busy === `use:${id}` ? 'One moment…' : `Use ${name}`}
            </button>
          )}
          {(state === 'refused' || state === 'free-plan') && (
            <button type="button" onClick={() => ai.changeAccount(id)} disabled={ai.busy !== null} className={`${PRIMARY} shrink-0`}>
              {ai.busy === `sign-in:${id}` ? 'One moment…' : state === 'refused' ? 'Sign in again' : 'Use another account'}
            </button>
          )}
        </div>
        {state === 'refused' && <p className="mt-2 text-sm leading-relaxed">{refusedText(id)}</p>}
        {state === 'free-plan' && <p className="mt-2 text-sm leading-relaxed">{FREE_PLAN[id]} You can also use ChatGPT or Gemini with a free account.</p>}
        {state === 'in-use' && id === 'claude_code' && models.length > 1 && (
          <label className="mt-3 flex items-center gap-2 text-xs text-muted">
            Model
            <select
              value={config?.active_model ?? ''}
              disabled={ai.busy !== null}
              onChange={(e) => ai.setModel(e.target.value)}
              className="min-w-0 flex-1 cursor-pointer rounded border border-line bg-paper px-2 py-1.5 text-ink focus:border-ink focus:outline-none"
            >
              {models.map((m) => (
                <option key={m} value={m}>
                  {MODEL_LABELS[m] ?? m}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="mt-3 flex items-center justify-between gap-3">
          <span className="text-xs text-muted">{today !== null && requestsLine(today)}</span>
          {leaving ? (
            <span className="flex gap-2">
              <button type="button" onClick={() => ai.signOut(id).then(() => setLeaving(false))} disabled={ai.busy !== null} className={QUIET}>
                {ai.busy === `out:${id}` ? 'One moment…' : 'Yes, sign out'}
              </button>
              <button type="button" onClick={() => setLeaving(false)} className={QUIET}>
                Stay signed in
              </button>
            </span>
          ) : (
            <button type="button" onClick={() => setLeaving(true)} className={QUIET}>
              Sign out
            </button>
          )}
        </div>
      </>
    );
  };

  // What passes by itself (no internet, a used-up plan): the steps below must not look like the way out.
  const online = useOnline();
  const hint = picked && picked === config?.active_provider ? aiHint(config, online) : null;
  const status = picked && ai.statuses[picked];
  const state = status && cardState(status);
  return {
    picked,
    pick,
    /** What went wrong, or what passes by itself. */
    notices: (
      <>
        <AiProblem text={ai.error} />
        {picked && hint && !hint.stays && (
          <p role="status" className="mb-3 rounded border border-accent bg-paper px-3 py-2 text-sm leading-relaxed">
            {hintText(hint, picked)}
          </p>
        )}
      </>
    ),
    logos: (look: string, logo: string) =>
      AI_IDS.map((id) => (
        <button
          key={id}
          type="button"
          onClick={() => pick(id)}
          aria-pressed={picked === id}
          className={`rounded border ${look} text-center text-ink outline-offset-2 transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)] ${
            picked === id ? 'border-ink ring-1 ring-ink' : 'border-hairline hover:border-line'
          }`}
        >
          <AiLogo id={id} className={`mx-auto mb-2 ${logo}`} />
          <span className="block text-sm font-semibold">{AI_NAMES[id]}</span>
          <span className="block text-xs leading-snug text-muted">{small(id)}</span>
        </button>
      )),
    /** The chosen AI: how to set it up, or the account. */
    panel: picked && (
      <>
        {!state ? (
          <p className="py-2 text-center text-sm text-muted">One moment…</p>
        ) : state === 'missing' || state === 'sign-in' || waitingFor === picked ? (
          steps(picked, state === 'missing')
        ) : (
          account(picked, state)
        )}
      </>
    ),
  };
}

/** The four AIs by their logos and, under them, only the chosen one. */
export const AiSetup: React.FC<AiSetupProps> = ({ card = 'bg-page', ...options }) => {
  const { picked, notices, logos, panel } = useAiSetup(options);
  return (
    <div>
      {notices}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">{logos(`${card} px-1.5 pb-2.5 pt-3.5`, 'h-8 w-8')}</div>
      {picked && (
        <section aria-label={AI_NAMES[picked]} className={`mt-2.5 rounded border border-hairline ${card} p-4 text-ink`}>
          {panel}
        </section>
      )}
    </div>
  );
};
