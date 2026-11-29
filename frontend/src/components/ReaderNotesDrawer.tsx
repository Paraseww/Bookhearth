'use client';

import React from 'react';
import { StudySummary, Chapter } from '@/lib/types';
import { useEscapeKey } from '@/lib/hooks';

interface ReaderNotesDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: Chapter | null;
  summary: StudySummary | null;
  isLoadingSummary: boolean;
  onGenerateSummary: () => void;
  isLoadingScriptDoctor: boolean;
  onRunScriptDoctor: () => void;
}

export const ReaderNotesDrawer: React.FC<ReaderNotesDrawerProps> = ({
  isOpen,
  onClose,
  chapter,
  summary,
  isLoadingSummary,
  onGenerateSummary,
  isLoadingScriptDoctor,
  onRunScriptDoctor,
}) => {
  useEscapeKey(isOpen, onClose);

  if (!isOpen) return null;

  const actionButton =
    'rounded border border-line px-3 py-2 text-sm text-ink hover:bg-page disabled:opacity-50 outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';
  const card = 'rounded border border-hairline bg-page p-4';
  const label = 'mb-1.5 block text-[11px] uppercase tracking-[0.18em] text-muted';

  return (
    <div
      onClick={onClose}
      style={{ background: 'color-mix(in srgb, var(--ink) 20%, transparent)' }}
      className="fixed inset-0 z-50 flex items-stretch justify-end"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="notes-drawer-title"
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-sm flex-col overflow-y-auto border-l border-hairline bg-paper p-6 font-serif text-ink sm:max-w-md"
      >
        <div className="mb-4 flex items-start justify-between border-b border-hairline pb-4">
          <div className="min-w-0">
            <h3 id="notes-drawer-title" className="text-xl font-semibold">
              Notes
            </h3>
            {chapter && <p className="truncate text-xs text-muted">{chapter.title}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close notes"
            className="rounded px-2 py-1 text-lg leading-none hover:bg-page"
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>

        <div className="mb-5 grid grid-cols-2 gap-2">
          <button type="button" onClick={onGenerateSummary} disabled={isLoadingSummary} className={actionButton}>
            {isLoadingSummary ? 'Summarizing…' : '2-minute summary'}
          </button>
          <button type="button" onClick={onRunScriptDoctor} disabled={isLoadingScriptDoctor} className={actionButton}>
            {isLoadingScriptDoctor ? 'Tidying…' : 'Tidy narration'}
          </button>
        </div>

        {summary ? (
          <div className="space-y-4 text-sm">
            <div className={card}>
              <span className={label}>Summary</span>
              <p className="leading-relaxed">{summary.quick_summary}</p>
            </div>

            {summary.key_takeaways && summary.key_takeaways.length > 0 && (
              <div className={card}>
                <span className={label}>Key points</span>
                <ul className="list-inside list-disc space-y-2 leading-relaxed">
                  {summary.key_takeaways.map((point, idx) => (
                    <li key={idx}>{point}</li>
                  ))}
                </ul>
              </div>
            )}

            {summary.discussion_question && (
              <div className={card}>
                <span className={label}>To think about</span>
                <p className="italic">&ldquo;{summary.discussion_question}&rdquo;</p>
              </div>
            )}
          </div>
        ) : (
          <p className="mt-6 text-center text-sm leading-relaxed text-muted">
            Make a short summary of this chapter, or tidy its text for listening.
          </p>
        )}
      </div>
    </div>
  );
};
