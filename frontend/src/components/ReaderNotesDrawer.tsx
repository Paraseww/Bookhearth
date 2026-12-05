'use client';

import React from 'react';
import { StudySummary, Chapter } from '@/lib/types';
import { useEscapeKey } from '@/lib/hooks';
import { MAX_CHAPTER_NOTES, MAX_NOTE, chapterBubbles, formatNoteTime, savesNote, type ChapterBubble, type Highlight, type Place } from '@/lib/highlights';

interface ReaderNotesDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: Chapter | null;
  summary: StudySummary | null;
  isLoadingSummary: boolean;
  onGenerateSummary: () => void;
  /** The reader's notes on this chapter, one bubble each (any order; shown oldest first). */
  chapterNotes: ChapterBubble[];
  onAddNote: (chapterId: string, text: string) => void;
  onEditNote: (id: string, text: string) => void;
  onRemoveNote: (id: string) => void;
  /** This chapter's highlights in reading order; `at` null when the words are no longer in the text. */
  highlights: { h: Highlight; at: { from: Place; to: Place } | null }[];
  onOpenHighlight: (h: Highlight, at: { from: Place; to: Place }) => void;
  onRemoveHighlight: (id: string) => void;
}

type Tab = 'notes' | 'summary';
/** The note box grows with its text up to about six lines, then scrolls. */
const MAX_BOX_PX = 168;

function grow(el: HTMLTextAreaElement | null) {
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = `${Math.min(el.scrollHeight + 2, MAX_BOX_PX)}px`;
  el.style.overflowY = el.scrollHeight + 2 > MAX_BOX_PX ? 'auto' : 'hidden';
}

const keyOf = (e: React.KeyboardEvent) => ({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing });

/** One note bubble: tap to change it (Enter saves, Escape cancels, emptied = removed), × removes it. */
const NoteBubble: React.FC<{ note: ChapterBubble; onEdit: (text: string) => void; onRemove: () => void }> = ({ note, onEdit, onRemove }) => {
  const [editing, setEditing] = React.useState<string | null>(null);
  const box = React.useRef<HTMLTextAreaElement>(null);
  // Escape cancels even if the browser sends a blur while the edit box goes away.
  const cancelled = React.useRef(false);
  React.useLayoutEffect(() => grow(box.current), [editing]);
  const save = () => {
    if (cancelled.current) return;
    if (editing !== null && editing !== note.text) onEdit(editing);
    setEditing(null);
  };
  return (
    <li className="group relative rounded-lg border border-hairline bg-page px-3 py-2">
      {editing === null ? (
        <button
          type="button"
          onClick={() => {
            cancelled.current = false;
            setEditing(note.text);
          }}
          aria-label={`Change note: ${note.text.slice(0, 60)}`}
          className="block w-full pr-5 text-left outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        >
          <span className="block whitespace-pre-wrap break-words leading-relaxed text-ink">{note.text}</span>
          <span className="mt-1 block text-[11px] text-muted">{formatNoteTime(note.made)}</span>
        </button>
      ) : (
        <textarea
          ref={box}
          autoFocus
          value={editing}
          maxLength={MAX_NOTE}
          rows={1}
          aria-label="Change this note (Enter to save, Escape to cancel)"
          onChange={(e) => {
            setEditing(e.target.value.slice(0, MAX_NOTE));
            grow(e.target);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.preventDefault();
              e.nativeEvent.stopPropagation(); // cancels the change only; the Notebook stays open
              cancelled.current = true;
              setEditing(null);
            } else if (savesNote(keyOf(e))) {
              e.preventDefault();
              save();
            }
          }}
          onBlur={save}
          className="block w-full resize-none bg-transparent leading-relaxed text-ink focus:outline-none"
        />
      )}
      {editing === null && (
        <button
          type="button"
          onClick={onRemove}
          aria-label={`Delete note: ${note.text.slice(0, 60)}`}
          title="Delete"
          className="absolute right-1.5 top-1.5 rounded px-1.5 leading-none text-muted hover:bg-paper hover:text-ink outline-offset-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        >
          <span aria-hidden="true">×</span>
        </button>
      )}
    </li>
  );
};

/**
 * The Notebook (Notes and Summary) for the open chapter (user, 2026-12-05): the reader's own notes on the chapter (bubbles) and their
 * highlights (tap one to go to it), and the 2-minute summary.
 */
export const ReaderNotesDrawer: React.FC<ReaderNotesDrawerProps> = ({
  isOpen,
  onClose,
  chapter,
  summary,
  isLoadingSummary,
  onGenerateSummary,
  chapterNotes,
  onAddNote,
  onEditNote,
  onRemoveNote,
  highlights,
  onOpenHighlight,
  onRemoveHighlight,
}) => {
  const [tab, setTab] = React.useState<Tab>('notes');
  const chapterId = chapter?.id ?? '';
  // What is typed but not yet added stays per chapter while Echo is open.
  const [drafts, setDrafts] = React.useState<Record<string, string>>({});
  const draft = drafts[chapterId] ?? '';
  const box = React.useRef<HTMLTextAreaElement>(null);
  const list = React.useRef<HTMLUListElement>(null);
  React.useLayoutEffect(() => grow(box.current), [draft, isOpen, tab]);

  const close = onClose;
  useEscapeKey(isOpen, close);

  if (!isOpen) return null;

  const notes = chapterBubbles(chapterNotes, chapterId);
  const full = notes.length >= MAX_CHAPTER_NOTES;
  const add = () => {
    if (!draft.trim() || full || !chapterId) return;
    onAddNote(chapterId, draft);
    setDrafts((d) => ({ ...d, [chapterId]: '' }));
    requestAnimationFrame(() => list.current?.lastElementChild?.scrollIntoView({ block: 'nearest' }));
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
            <section aria-labelledby="chapter-notes-title">
              <h4 id="chapter-notes-title" className={label}>
                My notes on this chapter{notes.length ? ` (${notes.length})` : ''}
              </h4>
              {notes.length > 0 && (
                <ul ref={list} className="mb-3 space-y-2">
                  {notes.map((n) => (
                    <NoteBubble key={n.id} note={n} onEdit={(text) => onEditNote(n.id, text)} onRemove={() => onRemoveNote(n.id)} />
                  ))}
                </ul>
              )}
              <textarea
                ref={box}
                value={draft}
                onChange={(e) => {
                  const text = e.target.value.slice(0, MAX_NOTE);
                  setDrafts((d) => ({ ...d, [chapterId]: text }));
                }}
                onKeyDown={(e) => {
                  if (savesNote(keyOf(e))) {
                    e.preventDefault();
                    add();
                  }
                }}
                maxLength={MAX_NOTE}
                rows={1}
                disabled={full}
                aria-label="New note on this chapter (Enter to add, Shift+Enter for a new line)"
                placeholder={full ? 'This chapter holds 200 notes, the most it can.' : 'Write a note… (Enter to add)'}
                className="block w-full resize-none rounded border border-hairline bg-page px-3 py-2 leading-relaxed text-ink placeholder:italic placeholder:text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] disabled:opacity-60"
              />
              {draft.length > MAX_NOTE - 500 && (
                <span className="mt-1 block text-right text-xs text-muted">
                  {draft.length} / {MAX_NOTE}
                </span>
              )}
            </section>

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
                          <span className="mt-2 block whitespace-pre-wrap rounded border border-hairline bg-paper px-2.5 py-2 leading-relaxed text-ink">
                            <span className="sr-only">My note: </span>
                            {h.note}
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
                            onClick={() => onOpenHighlight(h, at)}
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
