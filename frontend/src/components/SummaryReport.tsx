'use client';

import React, { useEffect, useId, useRef, useState } from 'react';
import { AI_IDS, AI_NAMES } from '@/lib/ai';
import { StudySummary } from '@/lib/types';
import { REPORT_EMAIL, REPORT_REASONS, mailLink, reportText } from '@/lib/report';

const FOCUS = 'outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** Under a summary: it was made by AI, and a bad one can be reported (user picked mockup A, 2026-12-29). */
export const SummaryReport: React.FC<{ summary: StudySummary; book: string; chapter: string }> = ({ summary, book, chapter }) => {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState<string>(REPORT_REASONS[0]);
  const [copied, setCopied] = useState<'yes' | 'no' | null>(null);
  const group = useId();
  const box = useRef<HTMLDivElement>(null);
  // It opens at the end of the panel: bring all of it into view.
  useEffect(() => {
    if (asking) box.current?.scrollIntoView({ block: 'end' });
  }, [asking]);
  // The AI that made this summary, which may not be the one in use now.
  const ai = AI_IDS.find((id) => id === summary.provider);
  const about = { reason, book, chapter, ai: ai ? AI_NAMES[ai] : 'not known' };

  if (!asking) {
    return (
      <p className="mt-4 text-center text-xs text-muted">
        Made by AI, so it can be wrong.{' '}
        <button type="button" onClick={() => setAsking(true)} className={`rounded text-ink underline underline-offset-2 ${FOCUS}`}>
          Report it
        </button>
      </p>
    );
  }

  const copy = () =>
    navigator.clipboard.writeText(`To: ${REPORT_EMAIL}\n\n${reportText(about, summary)}`).then(
      () => setCopied('yes'),
      () => setCopied('no'),
    );

  return (
    <div ref={box} className="mt-4 border-t border-hairline pt-4 text-sm">
      <fieldset>
        <legend className="mb-2 font-semibold text-ink">What’s wrong with it?</legend>
        {REPORT_REASONS.map((r, i) => (
          <label key={r} className="flex cursor-pointer items-center gap-2.5 py-1 text-ink">
            <input
              type="radio"
              name={group}
              checked={reason === r}
              autoFocus={i === 0}
              onChange={() => {
                setReason(r);
                setCopied(null);
              }}
              className="h-4 w-4 accent-[var(--accent)]"
            />
            {r}
          </label>
        ))}
      </fieldset>
      <p className="mt-2 text-xs leading-relaxed text-muted">
        Your email program opens with the summary in it. Nothing is sent until you press Send there.
      </p>
      <div className="mt-3 flex items-center justify-end gap-4">
        <button type="button" onClick={() => setAsking(false)} className={`rounded text-muted hover:text-ink ${FOCUS}`}>
          Cancel
        </button>
        <a href={mailLink(about, summary)} target="_blank" rel="noopener noreferrer" className={`rounded-full bg-ink px-4 py-1.5 text-paper hover:opacity-90 ${FOCUS}`}>
          Write the email
        </a>
      </div>
      <p role="status" className="mt-3 text-right text-xs text-muted">
        {copied === 'yes' ? (
          `Copied. Paste it into an email to ${REPORT_EMAIL}`
        ) : copied === 'no' ? (
          `Copying didn’t work. Write to ${REPORT_EMAIL}`
        ) : (
          <>
            No email program?{' '}
            <button type="button" onClick={copy} className={`rounded text-ink underline underline-offset-2 ${FOCUS}`}>
              Copy it instead
            </button>
          </>
        )}
      </p>
    </div>
  );
};
