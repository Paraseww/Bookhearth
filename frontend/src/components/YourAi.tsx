'use client';

import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { getAiUsage, getEchoChoices, saveEchoChoices, type EchoChoices } from '@/lib/api';
import { AI_IDS, AI_NAMES, BEFORE_SIGN_IN, FREE_PLAN, cardState, refusedText, requestsLine, type AiId, type AiStatus } from '@/lib/ai';
import { useEscapeKey } from '@/lib/hooks';
import { useAi } from '@/lib/useAi';
import type { ModelConfigResponse } from '@/lib/types';
import { AiProblem, AiSignIn, LINK, QUIET } from './AiSignIn';
import { GetProgram } from './GetProgram';

interface YourAiProps {
  onClose: () => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
}

const MODEL_LABELS: Record<string, string> = {
  sonnet: 'Sonnet (recommended)',
  haiku: 'Haiku (fastest, lightest on your plan)',
  opus: 'Opus (most capable, uses your plan fastest)',
  default: 'Claude’s own default',
};

/** The "Your AI" window: which AI is in use, change it, sign out, and when Echo prepares chapters. */
export const YourAi: React.FC<YourAiProps> = ({ onClose, config, onConfigUpdated }) => {
  const ai = useAi(onConfigUpdated);
  const [choices, setChoices] = useState<EchoChoices | null>(null);
  const [today, setToday] = useState<Partial<Record<AiId, number>>>({});
  const [leaving, setLeaving] = useState<AiId | null>(null);

  // A sign-in nobody watches any more must not change the AI later.
  const close = () => {
    if (ai.signIn) void ai.cancel();
    onClose();
  };
  useEscapeKey(true, close);

  useEffect(() => {
    let live = true;
    getEchoChoices().then((c) => live && setChoices(c)).catch(() => {});
    for (const id of AI_IDS) {
      getAiUsage(id).then((u) => live && setToday((t) => ({ ...t, [id]: u.today.calls }))).catch(() => {});
    }
    return () => {
      live = false;
    };
  }, []);

  const choose = (aiAuto: boolean) => {
    setChoices((c) => (c ? { ...c, ai_auto: aiAuto } : c));
    saveEchoChoices({ ai_auto: aiAuto }).then(setChoices).catch(() => {});
  };

  const card = (id: AiId, status: AiStatus | null) => {
    const name = AI_NAMES[id];
    const state = status && cardState(status);
    const signedIn = state === 'use' || state === 'in-use' || state === 'free-plan' || state === 'refused';
    const line =
      !state ? 'One moment…'
      : state === 'missing' ? 'Not on this computer yet'
      : !signedIn ? 'Not signed in'
      : (id === 'claude_code' && ai.claude?.app.email) || `Signed in with your ${id === 'google' ? 'Google account' : `${name} plan`}`;
    const models = config?.providers.find((p) => p.id === id)?.popular_models ?? [];
    return (
      <section aria-label={name} className="rounded border border-hairline bg-page p-4">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h4 className="text-base font-semibold">{name}</h4>
            <p className="truncate text-xs text-muted">{line}</p>
          </div>
          {state === 'in-use' && <span className="shrink-0 rounded-lg border border-fixed px-2 py-1 text-[11px] font-semibold text-fixed">In use</span>}
          {state === 'use' && (
            <button type="button" onClick={() => ai.use(id)} disabled={ai.busy !== null} className={`${QUIET} shrink-0`}>
              {ai.busy === `use:${id}` ? 'One moment…' : 'Use this one'}
            </button>
          )}
          {state === 'sign-in' && (
            <button type="button" onClick={() => ai.startSignIn(id)} disabled={ai.busy !== null} className={`${QUIET} shrink-0`}>
              {ai.busy === `sign-in:${id}` ? 'One moment…' : `Sign in with ${name}`}
            </button>
          )}
          {(state === 'free-plan' || state === 'refused') && (
            <button type="button" onClick={() => ai.changeAccount(id)} disabled={ai.busy !== null} className={`${QUIET} shrink-0`}>
              {ai.busy === `sign-in:${id}` ? 'One moment…' : state === 'refused' ? 'Sign in again' : 'Use another account'}
            </button>
          )}
        </div>
        {state === 'missing' && (
          <div className="mt-3">
            <GetProgram id={id} ai={ai} button={QUIET} />
          </div>
        )}
        {(state === 'missing' || state === 'sign-in') && BEFORE_SIGN_IN[id] && <p className="mt-2 text-xs leading-relaxed text-muted">{BEFORE_SIGN_IN[id]}</p>}
        {state === 'refused' && <p className="mt-2 text-xs leading-relaxed">{refusedText(id)}</p>}
        {state === 'free-plan' && <p className="mt-2 text-xs leading-relaxed">{FREE_PLAN[id]}</p>}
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
        {signedIn && (
          <div className="mt-3 flex items-center justify-between gap-3">
            <span className="text-xs text-muted">{today[id] !== undefined && requestsLine(today[id] ?? 0)}</span>
            {leaving === id ? (
              <span className="flex gap-2">
                <button type="button" onClick={() => ai.signOut(id).then(() => setLeaving(null))} disabled={ai.busy !== null} className={QUIET}>
                  {ai.busy === `out:${id}` ? 'One moment…' : 'Yes, sign out'}
                </button>
                <button type="button" onClick={() => setLeaving(null)} className={QUIET}>
                  Stay signed in
                </button>
              </span>
            ) : (
              <button type="button" onClick={() => setLeaving(id)} className={QUIET}>
                Sign out
              </button>
            )}
          </div>
        )}
      </section>
    );
  };

  const radio = (value: boolean, label: string) => (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input
        type="radio"
        name="prepare-chapters"
        className="accent-[var(--ink)]"
        checked={choices?.ai_auto === value}
        disabled={!choices}
        onChange={() => choose(value)}
      />
      {label}
    </label>
  );

  const order = [...AI_IDS].sort((a, b) => Number(!!ai.statuses[b]?.active) - Number(!!ai.statuses[a]?.active)); // the one in use first
  return (
    <div onClick={close} className="fixed inset-0 z-50 flex items-center justify-center bg-[color-mix(in_srgb,var(--ink)_35%,transparent)] p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="your-ai-title"
        onClick={(e) => e.stopPropagation()}
        className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded border border-line bg-paper p-6 font-serif text-ink"
      >
        <div className="mb-4 flex items-center justify-between">
          <h3 id="your-ai-title" className="text-xl font-semibold">
            {ai.signIn ? `Sign in to ${AI_NAMES[ai.signIn.ai]}` : 'Your AI'}
          </h3>
          <button type="button" onClick={close} aria-label="Close" className="rounded p-1 text-ink transition hover:bg-page">
            <X className="h-5 w-5" />
          </button>
        </div>
        <AiProblem text={ai.error} />
        {ai.signIn ? (
          <>
            <AiSignIn ai={ai} signIn={ai.signIn} />
            <p className="mt-4 text-center">
              <button type="button" onClick={ai.cancel} disabled={ai.busy === 'cancel'} className={LINK}>
                Back to the choices
              </button>
            </p>
          </>
        ) : (
          <div className="space-y-3">
            {order.map((id) => (
              <React.Fragment key={id}>{card(id, ai.statuses[id])}</React.Fragment>
            ))}
            <p className="text-xs leading-relaxed text-muted">
              New chapters are prepared by the AI in use. Chapters already prepared stay as they are. Echo never changes it by itself.
            </p>
            <fieldset className="space-y-1.5 rounded border border-hairline bg-page p-4">
              <legend className="sr-only">Prepare chapters</legend>
              <p aria-hidden="true" className="text-sm font-semibold">Prepare chapters</p>
              {radio(true, 'By itself, for the open chapter and the next one')}
              {radio(false, 'Only when I ask')}
            </fieldset>
          </div>
        )}
      </div>
    </div>
  );
};
