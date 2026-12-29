'use client';

import React from 'react';
import { StudySummary, Chapter } from '@/lib/types';
import { useEscapeKey } from '@/lib/hooks';
import { SummaryReport } from './SummaryReport';
import type { Word } from '@/lib/readalong';
import { PACE_KEY, parsePace, spokenWords, voiceSeconds, voiceWait } from '@/lib/summaryVoice';
import { summarySeconds, summaryWait, takesAbout } from '@/lib/summaryWait';
import { summaryLineTaps, useSummaryReadAlong } from '@/lib/useSummaryReadAlong';
import {
  HIGHLIGHT_COLORS,
  MAX_CHAPTER_NOTES,
  MAX_NOTE,
  chapterBubbles,
  formatNoteTime,
  savesNote,
  type ChapterBubble,
  type Highlight,
  type HighlightColor,
  type Place,
} from '@/lib/highlights';

interface ReaderNotesDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: Chapter | null;
  bookTitle: string;
  summary: StudySummary | null;
  isLoadingSummary: boolean;
  onGenerateSummary: () => void;
  /** The summary read aloud by the narrator voice. */
  summaryListen: 'idle' | 'loading' | 'playing' | 'paused';
  onListenSummary: () => void;
  /** A line of the summary was tapped: listen from page word `from` of the words shown. */
  onListenSummaryFrom: (from: number, page: string[]) => void;
  /** The summary's playing line was moved to this second. */
  onSeekSummary: (seconds: number) => void;
  /** When each word of the summary is spoken, and where its audio is (ms), for the highlight. */
  summaryWords: Word[] | null;
  summaryClock: () => number;
  /** A voice was already made since Echo opened (the first one takes a little longer). */
  voiceStarted: boolean;
  /** The summary's listening speed (1 = normal), and the button that changes it. */
  summarySpeed: number;
  onSummarySpeed: () => void;
  /** Where the summary's audio is (seconds), once it has loaded. */
  summaryTime?: { t: number; d: number } | null;
  /** The reader's notes on this chapter, one bubble each (any order; shown oldest first). */
  chapterNotes: ChapterBubble[];
  onAddNote: (chapterId: string, text: string) => void;
  onEditNote: (id: string, text: string) => void;
  onRemoveNote: (id: string) => void;
  /** This chapter's highlights in reading order; `at` null when the words are no longer in the text. */
  highlights: { h: Highlight; at: { from: Place; to: Place } | null }[];
  onOpenHighlight: (h: Highlight, at: { from: Place; to: Place }) => void;
  onRemoveHighlight: (id: string) => void;
  onEditHighlight: (id: string, change: { color: HighlightColor; note: string }) => void;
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

const smallButton =
  'rounded px-1.5 py-0.5 text-xs text-muted hover:bg-paper hover:text-ink outline-offset-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** A note being changed: grows with its text; Enter or Save keeps it, Escape or Cancel leaves it as it was. */
const NoteEditor: React.FC<{ initial: string; label: string; onSave: (text: string) => void; onCancel: () => void; allowEmpty?: boolean }> = ({
  initial,
  label,
  onSave,
  onCancel,
}) => {
  const [text, setText] = React.useState(initial);
  const box = React.useRef<HTMLTextAreaElement>(null);
  React.useLayoutEffect(() => {
    grow(box.current);
    const el = box.current;
    el?.setSelectionRange(el.value.length, el.value.length);
  }, []);
  return (
    <div>
      <textarea
        ref={box}
        autoFocus
        value={text}
        maxLength={MAX_NOTE}
        rows={1}
        aria-label={`${label} (Enter to save, Escape to cancel)`}
        placeholder="Your note…"
        onChange={(e) => {
          setText(e.target.value.slice(0, MAX_NOTE));
          grow(e.target);
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault();
            e.nativeEvent.stopPropagation(); // cancels the change only; the Notebook stays open
            onCancel();
          } else if (savesNote(keyOf(e))) {
            e.preventDefault();
            onSave(text);
          }
        }}
        className="block w-full resize-none rounded border border-hairline bg-paper px-2.5 py-1.5 leading-relaxed text-ink placeholder:italic placeholder:text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
      />
      <div className="mt-1.5 flex justify-end gap-1">
        <button type="button" onClick={onCancel} className={smallButton}>
          Cancel
        </button>
        <button type="button" onClick={() => onSave(text)} className={`${smallButton} border border-ink text-ink`}>
          Save
        </button>
      </div>
    </div>
  );
};

/** One note bubble, with its time and Edit / Delete (an emptied note is deleted). */
const NoteBubble: React.FC<{ note: ChapterBubble; onEdit: (text: string) => void; onRemove: () => void }> = ({ note, onEdit, onRemove }) => {
  const [editing, setEditing] = React.useState(false);
  if (editing) {
    return (
      <li className="rounded-2xl border border-hairline bg-page px-3 py-2">
        <NoteEditor
          initial={note.text}
          label="Change this note"
          onCancel={() => setEditing(false)}
          onSave={(text) => {
            if (text !== note.text) onEdit(text);
            setEditing(false);
          }}
        />
      </li>
    );
  }
  return (
    <li className="flex flex-col items-end">
      <p data-my-bubble className={MY_BUBBLE}>
        {note.text}
      </p>
      <span className="mt-1 flex items-center gap-1.5 text-xs text-muted">
        {formatNoteTime(note.made)}
        <RoundIcon label={`Edit note: ${note.text.slice(0, 60)}`} onClick={() => setEditing(true)}>
          ✎
        </RoundIcon>
        <RoundIcon label={`Delete note: ${note.text.slice(0, 60)}`} onClick={onRemove}>
          ×
        </RoundIcon>
      </span>
    </li>
  );
};

/** The reader's own words in the notebook: a gold bubble on the right, like a reply (user picked chat bubbles, 2026-12-22).
 * The gold is darkened toward the ink so the paper-coloured words stay readable (>= 4.5:1 in every theme). */
const MY_BUBBLE =
  'max-w-[88%] whitespace-pre-wrap break-words rounded-[18px_18px_4px_18px] bg-[color-mix(in_srgb,var(--accent)_70%,var(--ink))] px-3.5 py-2.5 text-sm leading-relaxed text-paper';

/** A note on a highlight: the same reply bubble, in the highlight's colour with ink words (readable in every theme). */
const HL_NOTE_BUBBLE =
  'max-w-[88%] whitespace-pre-wrap break-words rounded-[18px_18px_4px_18px] px-3.5 py-2.5 text-sm leading-relaxed text-ink';

/** A small round icon button (edit, remove) under a bubble. */
const RoundIcon: React.FC<{ label: string; onClick: () => void; children: React.ReactNode }> = ({ label, onClick, children }) => (
  <button
    type="button"
    onClick={onClick}
    aria-label={label}
    title={label.split(':')[0]}
    className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-page text-xs text-muted hover:text-ink outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
  >
    <span aria-hidden="true">{children}</span>
  </button>
);

/** Changing a highlight from the list: its colour and its note. */
const HighlightEditor: React.FC<{ h: Highlight; onSave: (change: { color: HighlightColor; note: string }) => void; onCancel: () => void }> = ({
  h,
  onSave,
  onCancel,
}) => {
  const [color, setColor] = React.useState<HighlightColor>(h.color);
  return (
    <div
      style={{ borderLeftColor: `var(--hl-${color})`, background: `color-mix(in srgb, var(--hl-${color}) 45%, transparent)` }}
      className="rounded-r border-l-4 px-3 py-2"
    >
      <span className="line-clamp-3 font-serif text-sm italic leading-relaxed text-muted">&ldquo;{h.text}&rdquo;</span>
      <div role="radiogroup" aria-label="Highlight colour" className="my-2 flex gap-1.5">
        {HIGHLIGHT_COLORS.map((c) => (
          <button
            key={c}
            type="button"
            role="radio"
            aria-checked={color === c}
            aria-label={`Highlight ${c}`}
            onClick={() => setColor(c)}
            className="grid h-7 w-7 place-items-center rounded-full outline-offset-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
          >
            <span
              aria-hidden="true"
              className="block h-5 w-5 rounded-full"
              style={{ background: `var(--hl-${c})`, border: `${color === c ? 2.5 : 1}px solid var(--ink)` }}
            />
          </button>
        ))}
      </div>
      <NoteEditor initial={h.note ?? ''} label="Note on this highlight" onCancel={onCancel} onSave={(note) => onSave({ color, note })} />
    </div>
  );
};

export const ReaderNotesDrawer: React.FC<ReaderNotesDrawerProps> = ({
  isOpen,
  onClose,
  chapter,
  bookTitle,
  summary,
  isLoadingSummary,
  onGenerateSummary,
  summaryListen,
  onListenSummary,
  onListenSummaryFrom,
  onSeekSummary,
  summaryWords,
  summaryClock,
  voiceStarted,
  summarySpeed,
  onSummarySpeed,
  summaryTime,
  chapterNotes,
  onAddNote,
  onEditNote,
  onRemoveNote,
  highlights,
  onOpenHighlight,
  onRemoveHighlight,
  onEditHighlight,
}) => {
  const [tab, setTab] = React.useState<Tab>('notes');
  // When the summary was asked for; kept here, so closing the panel and coming back shows the right time left.
  const [askedAt, setAskedAt] = React.useState(0);
  const chapterId = chapter?.id ?? '';
  // What is typed but not yet added stays per chapter while Echo is open.
  const [editingHl, setEditingHl] = React.useState<string | null>(null);
  const [drafts, setDrafts] = React.useState<Record<string, string>>({});
  const draft = drafts[chapterId] ?? '';
  const box = React.useRef<HTMLTextAreaElement>(null);
  const list = React.useRef<HTMLUListElement>(null);
  React.useLayoutEffect(() => grow(box.current), [draft, isOpen, tab]);

  const summaryText = React.useRef<HTMLDivElement>(null);
  useSummaryReadAlong(summaryText, summaryWords, summaryListen, summaryClock, isOpen && tab === 'summary' && summary, summaryListen === 'paused' ? (summaryTime?.t ?? 0) : 0);
  const lineTaps = summaryLineTaps(summaryText, onListenSummaryFrom);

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

  const label = 'mb-1.5 block text-xs uppercase tracking-[0.15em] text-muted';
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
        data-scroll
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-sm flex-col overflow-y-auto border-l border-hairline bg-paper p-6 font-sans text-ink sm:max-w-md"
      >
        <div className="mb-3 flex items-start justify-between">
          <div className="min-w-0">
            <h3 id="notes-drawer-title" className="font-serif text-xl font-semibold">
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
              <h4 id="chapter-notes-title" className={notes.length || highlights.length ? label : 'sr-only'}>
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
                placeholder={full ? 'This chapter holds 200 notes, the most it can.' : '✎ Write a note about this chapter…'}
                className="block w-full resize-none border-0 border-b border-hairline bg-transparent px-1 py-2 leading-relaxed text-ink outline-none placeholder:italic placeholder:text-muted focus:border-ink disabled:opacity-60"
              />
              {draft.length > MAX_NOTE - 500 && (
                <span className="mt-1 block text-right text-xs text-muted">
                  {draft.length} / {MAX_NOTE}
                </span>
              )}
            </section>

            {notes.length === 0 && highlights.length === 0 ? (
              <EmptyNotebook />
            ) : (
            <section aria-labelledby="highlights-title">
              <h4 id="highlights-title" className={label}>
                Highlights ({highlights.length})
              </h4>
              {highlights.length === 0 ? (
                <p className="leading-relaxed text-muted">Select words on the page to highlight them.</p>
              ) : (
                <ul className="space-y-4">
                  {highlights.map(({ h, at }) => {
                    if (editingHl === h.id) {
                      return (
                        <li key={h.id}>
                          <HighlightEditor
                            h={h}
                            onCancel={() => setEditingHl(null)}
                            onSave={(change) => {
                              if (change.color !== h.color || change.note !== (h.note ?? '')) onEditHighlight(h.id, change);
                              setEditingHl(null);
                            }}
                          />
                        </li>
                      );
                    }
                    // The book's words: a bubble from the left, tinted with its highlight colour and topped with it.
                    const style = { borderTopColor: `var(--hl-${h.color})`, background: `color-mix(in srgb, var(--hl-${h.color}) 45%, var(--page))` };
                    const quote = <span className="line-clamp-5 font-serif text-sm leading-relaxed text-ink">{h.text}</span>;
                    return (
                      <li key={h.id} className="space-y-2">
                        <div data-book-bubble style={style} className={`max-w-[94%] rounded-[18px_18px_18px_4px] border-t-[5px] px-3.5 pb-2 pt-2.5 ${at ? '' : 'opacity-60'}`}>
                          {at ? (
                            <button
                              type="button"
                              onClick={() => onOpenHighlight(h, at)}
                              title="Show it on the page"
                              className="block w-full text-left hover:opacity-90 outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
                            >
                              {quote}
                            </button>
                          ) : (
                            quote
                          )}
                          <span className="mt-1.5 flex items-center justify-between gap-2 text-xs text-muted">
                            <span>{at ? formatNoteTime(h.at) : 'text changed'}</span>
                            <span className="flex gap-1.5">
                              <RoundIcon label={`Edit highlight: ${h.text.slice(0, 60)}`} onClick={() => setEditingHl(h.id)}>
                                ✎
                              </RoundIcon>
                              <RoundIcon label={`Remove highlight: ${h.text.slice(0, 60)}`} onClick={() => onRemoveHighlight(h.id)}>
                                ×
                              </RoundIcon>
                            </span>
                          </span>
                        </div>
                        {h.note && (
                          <p className="flex justify-end">
                            {/* The note wears its highlight's own colour (user, 2026-12-22), not the gold of chapter notes. */}
                            <span data-hl-note-bubble style={{ background: `var(--hl-${h.color})` }} className={HL_NOTE_BUBBLE}>
                              <span className="sr-only">My note: </span>
                              {h.note}
                            </span>
                          </p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
            )}
          </div>
        ) : (
          <div className="text-sm">
            {summary ? (
              <>
              <div ref={summaryText} {...lineTaps} className="space-y-3 font-serif">
                <SummaryPlayer words={spokenWords(summary)} firstVoice={!voiceStarted} state={summaryListen} time={summaryTime ?? null} onToggle={onListenSummary} onSeek={onSeekSummary} speed={summarySpeed} onSpeed={onSummarySpeed} />
                <div className="rounded-lg bg-page p-4">
                  <h4 className="mb-1.5 font-semibold text-ink">The main idea</h4>
                  <p data-say className="leading-relaxed">{summary.quick_summary}</p>
                </div>
                {summary.key_takeaways && summary.key_takeaways.length > 0 && (
                  <div className="rounded-lg bg-page p-4">
                    <h4 data-say className="mb-1.5 font-semibold text-ink">Key points</h4>
                    <ul className="list-disc space-y-2 pl-5 leading-relaxed">
                      {summary.key_takeaways.map((point, idx) => (
                        <li key={idx} data-say>{point}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {summary.discussion_question && (
                  <div className="rounded-lg bg-page p-4">
                    <h4 className="mb-1.5 font-semibold text-ink">To think about</h4>
                    <p className="italic leading-relaxed">&ldquo;{summary.discussion_question}&rdquo;</p>
                  </div>
                )}
              </div>
              <SummaryReport key={chapter?.id} summary={summary} book={bookTitle} chapter={chapter?.title ?? ''} />
              </>
            ) : (
              <div className="pt-10 text-center">
                <SummaryArt />
                <p className="mt-4 text-base text-ink">Short on time?</p>
                <p className="mx-auto mt-1.5 max-w-[17rem] text-sm leading-relaxed text-muted">
                  Get this chapter&rsquo;s main idea in 2 minutes, to read or to listen to on the way.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setAskedAt(Date.now());
                    onGenerateSummary();
                  }}
                  disabled={isLoadingSummary}
                  className="mt-5 rounded-full bg-ink px-6 py-2.5 text-sm text-paper hover:opacity-90 disabled:opacity-60 outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
                >
                  {isLoadingSummary ? 'Making the summary…' : '▶ Make a 2-minute summary'}
                </button>
                {isLoadingSummary ? (
                  <SummaryWait key={askedAt} askedAt={askedAt} seconds={summarySeconds(chapter?.word_count)} />
                ) : (
                  <p className="mt-3 text-xs text-muted">{takesAbout(summarySeconds(chapter?.word_count))}</p>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

/** Seconds since `from`, once a second. */
function usePassed(from: number): number {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return Math.max(0, (now - from) / 1000);
}

/** While the narrator's voice is prepared: a line that fills and the time left. A voice made before comes at once, so
 * nothing shows for the first moment. */
const VoiceWait: React.FC<{ words: number; first: boolean }> = ({ words, first }) => {
  const [from] = React.useState(() => Date.now());
  const [seconds] = React.useState(() => {
    try {
      return voiceSeconds(words, parsePace(localStorage.getItem(PACE_KEY)), first);
    } catch {
      return voiceSeconds(words, parsePace(null), first);
    }
  });
  const passed = usePassed(from);
  const wait = voiceWait(passed, seconds);
  return (
    <div data-voice-wait className="echo-late mt-2.5">
      <span aria-hidden="true" className="relative block h-0.5 rounded bg-hairline">
        <span className="absolute inset-y-0 left-0 rounded bg-accent transition-[width] duration-1000 ease-linear" style={{ width: `${wait.share * 100}%` }} />
      </span>
      <p className="mt-2 text-xs text-muted">{wait.text}</p>
    </div>
  );
};

/** While the summary is made: a line that fills, the time left, and that the reader need not wait here. */
const SummaryWait: React.FC<{ askedAt: number; seconds: number }> = ({ askedAt, seconds }) => {
  const wait = summaryWait(usePassed(askedAt), seconds);
  return (
    <div data-summary-wait className="mx-auto mt-4 max-w-[15rem]">
      <span aria-hidden="true" className="relative block h-0.5 rounded bg-hairline">
        <span className="absolute inset-y-0 left-0 rounded bg-accent transition-[width] duration-1000 ease-linear" style={{ width: `${wait.share * 100}%` }} />
      </span>
      <p className="mt-2.5 text-xs text-ink">{wait.text}</p>
      <p className="mt-1 text-xs text-muted">You can keep reading. It will be here when it is ready.</p>
    </div>
  );
};

/** While a chapter has no notes or highlights: a short looping demo on a sample sentence (a highlight sweeps across
 * a few words, then a note bubble appears), so readers see what to do (user picked mockup A, 2026-12-22). The demo
 * is decoration; the words under it say the same for screen readers. Still when motion is reduced. */
const EmptyNotebook: React.FC = () => (
  <div data-notebook-empty className="pt-8 text-center">
    <div aria-hidden="true" className="relative mx-auto inline-block rounded-md border border-hairline bg-page px-4 py-3.5 text-left text-base leading-relaxed">
      <span className="text-muted">…the more she is able to</span>
      <br />
      <span className="relative inline-block">
        <span className="echo-demo echo-demo-sweep absolute inset-y-0.5 left-0 rounded-sm bg-[color-mix(in_srgb,var(--accent)_50%,transparent)]" />
        <span className="relative text-ink">express herself, the more</span>
        <span className="echo-demo echo-demo-cursor absolute -top-0.5 h-6 w-0.5 bg-ink" />
      </span>
      <br />
      <span className="text-muted">she feels heard.</span>
      <span className="echo-demo echo-demo-bubble absolute -right-3.5 -top-4 rounded-full bg-accent px-2.5 py-1 text-xs text-paper">✎ Note</span>
    </div>
    <p className="mt-6 text-base text-ink">Nothing saved yet</p>
    <p className="mt-1.5 text-sm leading-relaxed text-muted">
      Select words on the page to highlight them,
      <br />
      or add a note to remember a thought.
    </p>
  </div>
);

function clock(s: number): string {
  const n = Math.max(0, Math.round(s));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`;
}

/** The summary's own small player (user picked mockup B, 2026-12-22): play, a progress line, the time. */
const SummaryPlayer: React.FC<{
  state: 'idle' | 'loading' | 'playing' | 'paused';
  time: { t: number; d: number } | null;
  onToggle: () => void;
  onSeek: (seconds: number) => void;
  speed: number;
  onSpeed: () => void;
  /** How many words the narrator says (for the time to prepare the voice). */
  words: number;
  firstVoice: boolean;
}> = ({ state, time, onToggle, onSeek, speed, onSpeed, words, firstVoice }) => {
  const share = time && time.d > 0 ? Math.min(1, time.t / time.d) : 0;
  const label = state === 'loading' ? 'Preparing the voice…' : state === 'playing' ? 'Pause the summary' : 'Listen to the summary';
  return (
    // Stays at the top while the panel follows the voice, on a strip of the panel's own colour that hides the text under it.
    <div className="sticky -top-6 z-10 -mx-6 -mt-3 bg-paper px-6 pb-2 pt-3">
      <div data-summary-player className="rounded-lg font-sans bg-page px-3.5 py-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onToggle}
            disabled={state === 'loading'}
            aria-label={label}
            title={label}
            aria-pressed={state === 'playing'}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent text-xs text-paper disabled:opacity-60 outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
          >
            <span aria-hidden="true">{state === 'playing' ? '❚❚' : state === 'loading' ? '…' : '▶'}</span>
          </button>
          <div className="relative flex min-w-0 flex-1 items-center">
            <span aria-hidden="true" className="absolute inset-x-0 h-0.5 rounded bg-hairline" />
            <span aria-hidden="true" className="absolute left-0 h-0.5 rounded bg-accent" style={{ width: `${share * 100}%` }} />
            <input
              type="range"
              min={0}
              max={time?.d || 100}
              step={0.1}
              value={time?.t ?? 0}
              onChange={(e) => onSeek(Number(e.target.value))}
              disabled={!time || time.d <= 0 || state === 'loading'}
              aria-label="Seek in the summary"
              aria-valuetext={time ? `${clock(time.t)} of ${clock(time.d)}` : undefined}
              className="echo-seek relative w-full"
            />
          </div>
          <span className="shrink-0 text-xs tabular-nums text-muted">
            {state === 'loading' ? 'Preparing…' : time && time.d > 0 ? (state === 'idle' ? clock(time.d) : `${clock(time.t)} / ${clock(time.d)}`) : 'about 2 min'}
          </span>
          <button type="button" onClick={onSpeed} aria-label={`Summary speed ${speed}x, change speed`} title="Change the speed" className={`${smallButton} shrink-0 tabular-nums`}>
            {speed}×
          </button>
        </div>
        {state === 'loading' ? <VoiceWait words={words} first={firstVoice} /> : <p className="mt-1.5 text-xs text-muted">Tap a line to listen from there</p>}
      </div>
    </div>
  );
};

/** A small line drawing of a page with a play button, before a summary exists. Decoration only. */
const SummaryArt: React.FC = () => (
  <svg aria-hidden="true" width="120" height="70" viewBox="0 0 120 70" fill="none" strokeWidth="1.4" strokeLinecap="round" className="mx-auto">
    <rect x="20" y="8" width="80" height="54" rx="4" stroke="var(--muted)" />
    <path d="M32 24h56M32 34h48M32 44h30" stroke="var(--hairline)" />
    <circle cx="92" cy="54" r="12" fill="var(--paper)" stroke="var(--accent)" />
    <path d="M89 49v10l8-5z" fill="var(--accent)" stroke="none" />
  </svg>
);
