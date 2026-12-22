'use client';

import React, { useEffect, useState } from 'react';
import { Chapter } from '@/lib/types';
import { useEscapeKey } from '@/lib/hooks';
import { othersLine, splitParts, startsOpen } from '@/lib/parts';
import { barChapterName } from '@/lib/chapterHead';
import { chapterMatches, listSummary, rowNote } from '@/lib/tocProgress';

interface ReaderTocDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapters: Chapter[];
  showPages?: boolean;
  activeChapterId: string | null;
  onSelectChapter: (chapter: Chapter) => void;
  /** How much of each chapter has really been read or listened to (0..1). */
  readShares?: Record<string, number>;
  /** Listening speed (1 = normal); the minutes follow it. */
  listenRate?: number;
  /** Minutes from where the reader is to the end of the book (as the listening bar shows). */
  minutesToEnd?: number | null;
}

const OVERLAY = { background: 'color-mix(in srgb, var(--ink) 20%, transparent)' };

export const ReaderTocDrawer: React.FC<ReaderTocDrawerProps> = ({
  isOpen,
  onClose,
  chapters,
  showPages = true,
  activeChapterId,
  onSelectChapter,
  readShares,
  listenRate = 1,
  minutesToEnd,
}) => {
  const [query, setQuery] = useState('');
  // null: follow the default (open when the open part or a search result is among the other parts)
  const [othersToggled, setOthersToggled] = useState<boolean | null>(null);
  useEscapeKey(isOpen, onClose);
  useEffect(() => {
    if (!isOpen) setOthersToggled(null);
  }, [isOpen]);

  if (!isOpen) return null;

  const matches = (c: Chapter) => chapterMatches(c, query);
  const { main, others } = splitParts(chapters);
  const othersOpen = othersToggled ?? startsOpen(others, activeChapterId, query);
  const shownMain = main.filter(matches);
  const shownOthers = others.filter(matches);
  const readyCount = chapters.filter((c) => c.extraction_status === 'ready' || Boolean(c.enhanced_layout_text)).length;
  const progressPct = chapters.length ? Math.round((readyCount / chapters.length) * 100) : 0;
  const shares = readShares ?? {};

  return (
    <div onClick={onClose} style={OVERLAY} className="fixed inset-0 z-50 flex items-stretch justify-end">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="toc-drawer-title"
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-sm flex-col border-l border-hairline bg-paper p-6 font-serif text-ink sm:max-w-md"
      >
        <div className="mb-4 flex items-start justify-between border-b border-hairline pb-4">
          <div>
            <h3 id="toc-drawer-title" className="text-xl font-semibold">
              Chapters
            </h3>
            <span className="text-xs text-muted">
              {listSummary(chapters, shares, listenRate, minutesToEnd)}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close chapters"
            className="rounded px-2 py-1 text-lg leading-none hover:bg-page"
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>

        <label className="mb-3 flex items-center gap-2 border-b border-hairline px-1 py-1.5 text-sm text-muted focus-within:border-ink">
          <span aria-hidden="true">⌕</span>
          <input
            type="text"
            placeholder="Find a chapter"
            aria-label="Find a chapter"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="w-full bg-transparent text-ink placeholder:italic placeholder:text-muted outline-none"
          />
        </label>

        {chapters.length > 0 && readyCount < chapters.length && (
          <div className="mb-4">
            <p className="mb-1 text-xs text-muted">
              {readyCount} of {chapters.length} chapters ready
            </p>
            <div
              role="progressbar"
              aria-label="Chapters ready"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={progressPct}
              className="h-px w-full bg-hairline"
            >
              <div className="h-px bg-accent" style={{ width: `${progressPct}%` }} />
            </div>
          </div>
        )}

        <div className="flex-1 overflow-y-auto">
          {query.trim() && shownMain.length === 0 && shownOthers.length === 0 && (
            <p role="status" className="px-1 py-6 text-center text-sm text-muted">
              No chapter matches &ldquo;{query.trim()}&rdquo;.
            </p>
          )}
          {shownMain.map((chapter) => (
            <PartRow
              key={chapter.id}
              chapter={chapter}
              isActive={chapter.id === activeChapterId}
              share={shares[chapter.id]}
              listenRate={listenRate}
              showPages={showPages}
              onSelect={() => {
                onSelectChapter(chapter);
                onClose();
              }}
            />
          ))}

          {/* While searching, only when one of these matches (user, 2026-12-22: an unrelated "Also in this book" under "No chapter matches" is noise). */}
          {(query.trim() ? shownOthers.length > 0 : others.length > 0) && (
            <div className="mt-3 border-t border-hairline pt-2">
              <button
                type="button"
                aria-expanded={othersOpen}
                aria-controls="toc-other-parts"
                onClick={() => setOthersToggled(!othersOpen)}
                className="flex w-full items-start gap-2 px-3 py-2 text-left text-xs italic text-muted hover:bg-page outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
              >
                <span className="min-w-0 flex-1">{othersLine(others)}</span>
                <span aria-hidden="true" className="shrink-0 not-italic">
                  {othersOpen ? '▾' : '▸'}
                </span>
              </button>
              {othersOpen && (
                <div id="toc-other-parts">
                  {shownOthers.map((chapter) => (
                    <PartRow
                      key={chapter.id}
                      chapter={chapter}
                      isActive={chapter.id === activeChapterId}
                      share={shares[chapter.id]}
                      listenRate={listenRate}
                      showPages={showPages}
                      onSelect={() => {
                        onSelectChapter(chapter);
                        onClose();
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

/** One chapter (user picked mockup B, 2026-12-22): a small label, its full name (wrapping, never "…") and a thin line
 * showing how much of it is read. The open chapter has a soft gold background; page numbers show on hover. */
const PartRow: React.FC<{ chapter: Chapter; isActive: boolean; share?: number; listenRate?: number; showPages: boolean; onSelect: () => void }> = ({
  chapter,
  isActive,
  share,
  listenRate = 1,
  showPages,
  onSelect,
}) => {
  const status = chapter.extraction_status || (chapter.enhanced_layout_text ? 'ready' : 'queued');
  const pages =
    showPages && chapter.start_page
      ? `p. ${chapter.start_page}${chapter.end_page && chapter.end_page !== chapter.start_page ? `–${chapter.end_page}` : ''}`
      : undefined;
  const label = chapter.chapter_number ? `Chapter ${chapter.chapter_number}` : '';
  const name = chapter.chapter_number ? barChapterName(chapter.title) : chapter.title;
  const note = status === 'extracting' ? 'Preparing…' : status === 'queued' ? 'Waiting' : rowNote(chapter, share, listenRate);
  return (
    <button
      type="button"
      aria-current={isActive ? 'true' : undefined}
      onClick={onSelect}
      title={pages}
      className={`block w-full rounded-md px-3 py-2.5 text-left outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] ${
        isActive ? 'bg-[color-mix(in_srgb,var(--accent)_12%,transparent)]' : 'hover:bg-page'
      }`}
    >
      {label && (
        <span className={`block text-[10px] uppercase tracking-[0.15em] ${isActive ? 'text-accent' : 'text-muted'}`}>{label}</span>
      )}
      <span className="mt-0.5 block text-sm leading-snug text-ink">{name}</span>
      <span className="mt-1.5 flex items-center gap-2">
        {share !== undefined && (
          <span data-chapter-progress aria-hidden="true" className="h-0.5 flex-1 bg-hairline">
            <span className="block h-full bg-accent" style={{ width: `${Math.round(share * 100)}%` }} />
          </span>
        )}
        <span className={`shrink-0 text-[11px] text-muted ${share === undefined ? 'italic' : ''}`}>{note}</span>
      </span>
    </button>
  );
};
