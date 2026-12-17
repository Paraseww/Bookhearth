'use client';

import React, { useEffect, useState } from 'react';
import { getClaudeUsage, getEchoChoices, saveEchoChoices, type EchoChoices } from '@/lib/api';
import { usageLine, type ClaudeUsage } from '@/lib/usage';

/** In the Claude account dialog: how much Claude Echo used, and whether Echo prepares chapters with Claude by
 * itself (after a chapter has been open 30 seconds) or only when the reader asks. */
export const ClaudeCare: React.FC<{ bookId?: string | null }> = ({ bookId }) => {
  const [usage, setUsage] = useState<ClaudeUsage | null>(null);
  const [choices, setChoices] = useState<EchoChoices | null>(null);

  useEffect(() => {
    let live = true;
    getClaudeUsage(bookId ?? undefined).then((u) => live && setUsage(u)).catch(() => {});
    getEchoChoices().then((c) => live && setChoices(c)).catch(() => {});
    return () => {
      live = false;
    };
  }, [bookId]);

  const choose = (aiAuto: boolean) => {
    setChoices((c) => (c ? { ...c, ai_auto: aiAuto } : c));
    saveEchoChoices({ ai_auto: aiAuto }).then(setChoices).catch(() => {});
  };

  const radio = (value: boolean, label: string, hint: string) => (
    <label className="flex items-start gap-2 text-xs text-ink cursor-pointer">
      <input
        type="radio"
        name="claude-prepare"
        className="mt-0.5 accent-[var(--ink)]"
        checked={choices?.ai_auto === value}
        disabled={!choices}
        onChange={() => choose(value)}
      />
      <span>
        {label}
        <span className="block text-[11px] text-muted">{hint}</span>
      </span>
    </label>
  );

  return (
    <section className="mt-5 pt-4 border-t border-hairline space-y-4" aria-label="Claude use by Echo">
      <div>
        <p className="text-xs font-bold text-ink">Claude use by Echo</p>
        {usage ? (
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
            <dt className="text-muted">Today</dt>
            <dd className="text-ink">{usageLine(usage.today)}</dd>
            <dt className="text-muted">Last 7 days</dt>
            <dd className="text-ink">{usageLine(usage.week)}</dd>
            {bookId && (
              <>
                <dt className="text-muted">This book</dt>
                <dd className="text-ink">{usageLine(usage.book)}</dd>
              </>
            )}
          </dl>
        ) : (
          <p className="mt-1 text-xs text-muted">…</p>
        )}
      </div>
      <fieldset className="space-y-2">
        <legend className="text-xs font-bold text-ink mb-1">Prepare chapters with Claude</legend>
        {radio(true, 'Automatically', 'After a chapter has been open 30 seconds: that chapter and the next one.')}
        {radio(false, 'Only when I ask', 'Use “Prepare this chapter with Claude” in the Voices panel.')}
      </fieldset>
    </section>
  );
};
