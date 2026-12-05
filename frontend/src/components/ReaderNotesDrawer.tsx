'use client';

import React from 'react';
import { StudySummary, Chapter } from '@/lib/types';
import { useEscapeKey } from '@/lib/hooks';
import { MAX_NOTE, type Highlight, type Place } from '@/lib/highlights';

interface ReaderNotesDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: Chapter | null;
  summary: StudySummary | null;
  isLoadingSummary: boolean;
  onGenerateSummary: () => void;
  /** The reader's note on this chapter, and its change (saved a moment after typing stops, and on close). */
  chapterNote: string;
  onChapterNoteChange: (chapterId: string, text: string) => void;
  /** This chapter's highlights in reading order; `at` null when the words are no longer in the text. */
  highlights: { h: Highlight; at: { from: Place; to: Place } | null }[];
  onOpenHighlight: (h: Highlight, at: { from: Place; to: Place }) => void;
  onRemoveHighlight: (id: string) => void;
}

type Tab = 'notes' | 'summary';
const SAVE_AFTER_MS = 800;

/**
 * The Notebook (Notes and Summary) for the open chapter (user, 2026-12-05): the reader's own note on the chapter and their
 * highlights (tap one to go to it), and the 2-minute summary.
 */
export const ReaderNotesDrawer: React.FC<ReaderNotesDrawerProps> = ({
  isOpen,
  onClose,
  chapter,
  summary,
  isLoadingSummary,
  onGenerateSummary,
  chapterNote,
  onChapterNoteChange,
  highlights,
  onOpenHighlight,
  onRemoveHighlight,
}) => {
  const [tab, setTab] = React.useState<Tab>('notes');
  const [draft, setDraft] = React.useState(chapterNote);
  const pending = React.useRef<{ chapterId: string; text: string } | null>(null);
  const timer = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const save = React.useRef(onChapterNoteChange);
  save.current = onChapterNoteChange;

  const flush = React.useCallback(() => {
    clearTimeout(timer.current);
    if (pending.current) save.current(pending.current.chapterId, pending.current.text);
    pending.current = null;
  }, []);

  // A new chapter, or the drawer opening: start from the saved note (anything unsaved is saved first).
  const chapterId = chapter?.id ?? '';
  React.useEffect(() => {
    flush();
    setDraft(chapterNote);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chapterId, isOpen]);
  React.useEffect(() => flush, [flush]);

  const close = () => {
    flush();
    onClose();
  };
  useEscapeKey(isOpen, close);

  if (!isOpen) return null;

  const typed = (text: string) => {
    setDraft(text);
    pending.current = { chapterId, text };
    clearTimeout(timer.current);
    timer.current = setTimeout(flush, SAVE_AFTER_MS);
  };

  const actionButton =
    'rounded border border-line px-3 py-2 text-sm text-ink hover:bg-page disabled:opacity-50 outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';
  const card = 'rounded border border-hairline bg-page p-4';
  const label = 'mb-1.5 block text-[11px] uppercase tracking-[0.18em] text-muted';
  const tabClass = (t: Tab) =>
    `-mb-px border-b-2 px-1 pb-2 text-sm outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] ${
      tab === t ? 'border-accent text-ink' : 'border-transparent text-muted hover:text-ink'
    }`;

  return (
    <div
      onClick={close}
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
        <div className="mb-3 flex items-start justify-between">
          <div className="min-w-0">
            <h3 id="notes-drawer-title" className="text-xl font-semibold">
              Notebook
            </h3>
            {chapter && <p className="truncate text-xs text-muted">{chapter.title}</p>}
          </div>
          <button type="button" onClick={close} aria-label="Close notebook" className="rounded px-2 py-1 text-lg leading-none hover:bg-page">
            <span aria-hidden="true">×</span>
          </button>
        </div>

        <div role="tablist" aria-label="Notes or summary" className="mb-5 flex gap-5 border-b border-hairline">
          <button type="button" role="tab" aria-selected={tab === 'notes'} onClick={() => setTab('notes')} className={tabClass('notes')}>
            Notes
          </button>
          <button type="button" role="tab" aria-selected={tab === 'summary'} onClick={() => setTab('summary')} className={tabClass('summary')}>
            Summary
          </button>
        </div>

        {tab === 'notes' ? (
          <div className="space-y-6 text-sm">
            <label className="block">
              <span className={label}>My note on this chapter</span>
              <textarea
                value={draft}
                onChange={(e) => typed(e.target.value.slice(0, MAX_NOTE))}
                onBlur={flush}
                maxLength={MAX_NOTE}
                rows={6}
                placeholder="Write anything about this chapter…"
                className="w-full resize-y rounded border border-hairline bg-page p-3 leading-relaxed text-ink placeholder:italic placeholder:text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
              />
              {draft.length > MAX_NOTE - 500 && (
                <span className="mt-1 block text-right text-xs text-muted">
                  {draft.length} / {MAX_NOTE}
                </span>
              )}
            </label>

            <section aria-labelledby="highlights-title">
              <h4 id="highlights-title" className={label}>
                Highlights ({highlights.length})
              </h4>
              {highlights.length === 0 ? (
                <p className="leading-relaxed text-muted">Select words on the page to highlight them.</p>
              ) : (
                <ul className="space-y-3">
                  {highlights.map(({ h, at }) => {
                    const body = (
                      <>
                        {/* The book's words: quoted, italic and quieter; the reader's own note: upright on a card. */}
                        <span className="line-clamp-4 text-[13px] italic leading-relaxed text-muted">&ldquo;{h.text}&rdquo;</span>
                        {h.note && (
                          <span className="mt-2 block rounded border border-hairline bg-paper px-2.5 py-2">
                            <span className="mb-0.5 block text-[10px] uppercase tracking-[0.18em] text-accent">
                              <span aria-hidden="true">✎ </span>My note
                            </span>
                            <span className="block whitespace-pre-wrap leading-relaxed text-ink">{h.note}</span>
                          </span>
                        )}
                        {!at && <span className="mt-1 block text-xs italic text-muted">text changed</span>}
                      </>
                    );
                    const style = { borderLeftColor: `var(--hl-${h.color})`, background: `color-mix(in srgb, var(--hl-${h.color}) 45%, transparent)` };
                    return (
                      <li key={h.id} className="flex items-start gap-1">
                        <div className="min-w-0 flex-1">
                        {at ? (
                          <button
                            type="button"
                            onClick={() => {
                              flush();
                              onOpenHighlight(h, at);
                            }}
                            style={style}
                            className="block w-full rounded-r border-l-4 px-3 py-2 text-left hover:opacity-90 outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
                          >
                            {body}
                          </button>
                        ) : (
                          <div style={style} className="rounded-r border-l-4 px-3 py-2 opacity-60">
                            {body}
                          </div>
                        )}
                        </div>
                        <button
                          type="button"
                          onClick={() => onRemoveHighlight(h.id)}
                          aria-label={`Remove highlight: ${h.text.slice(0, 60)}`}
                          title="Remove"
                          className="shrink-0 rounded px-2 py-1 text-xs text-muted hover:bg-page hover:text-ink outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
                        >
                          Remove
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </div>
        ) : (
          <div className="text-sm">
            <button type="button" onClick={onGenerateSummary} disabled={isLoadingSummary} className={`${actionButton} mb-5 w-full`}>
              {isLoadingSummary ? 'Summarizing…' : '2-minute summary'}
            </button>
            {summary ? (
              <div className="space-y-4">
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
              <p className="mt-2 text-center leading-relaxed text-muted">A short summary of this chapter, with its key points.</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
