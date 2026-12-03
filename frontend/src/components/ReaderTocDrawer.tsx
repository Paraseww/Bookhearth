'use client';

import React, { useEffect, useState } from 'react';
import { Chapter } from '@/lib/types';
import { useEscapeKey } from '@/lib/hooks';
import { othersLine, splitParts, startsOpen } from '@/lib/parts';

interface ReaderTocDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapters: Chapter[];
  showPages?: boolean;
  activeChapterId: string | null;
  onSelectChapter: (chapter: Chapter) => void;
}

const OVERLAY = { background: 'color-mix(in srgb, var(--ink) 20%, transparent)' };

export const ReaderTocDrawer: React.FC<ReaderTocDrawerProps> = ({
  isOpen,
  onClose,
  chapters,
  showPages = true,
  activeChapterId,
  onSelectChapter,
}) => {
  const [query, setQuery] = useState('');
  // null: follow the default (open when the open part or a search result is among the other parts)
  const [othersToggled, setOthersToggled] = useState<boolean | null>(null);
  useEscapeKey(isOpen, onClose);
  useEffect(() => {
    if (!isOpen) setOthersToggled(null);
  }, [isOpen]);

  if (!isOpen) return null;

  const matches = (c: Chapter) => c.title.toLowerCase().includes(query.trim().toLowerCase());
  const { main, others } = splitParts(chapters);
  const othersOpen = othersToggled ?? startsOpen(others, activeChapterId, query);
  const shownMain = main.filter(matches);
  const shownOthers = others.filter(matches);
  const readyCount = chapters.filter((c) => c.extraction_status === 'ready' || Boolean(c.enhanced_layout_text)).length;
  const progressPct = chapters.length ? Math.round((readyCount / chapters.length) * 100) : 0;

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
              {chapters.filter((c) => (c.kind ?? 'chapter') === 'chapter').length} chapters in this book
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

        <input
          type="text"
          placeholder="Search chapters"
          aria-label="Search chapters"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="mb-3 w-full rounded border border-hairline bg-page px-3 py-2 text-sm text-ink placeholder:text-muted outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        />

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
          {shownMain.map((chapter) => (
            <PartRow
              key={chapter.id}
              chapter={chapter}
              isActive={chapter.id === activeChapterId}
              showPages={showPages}
              onSelect={() => {
                onSelectChapter(chapter);
                onClose();
              }}
            />
          ))}

          {others.length > 0 && (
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

const PartRow: React.FC<{ chapter: Chapter; isActive: boolean; showPages: boolean; onSelect: () => void }> = ({
  chapter,
  isActive,
  showPages,
  onSelect,
}) => {
  const minutes = Math.max(1, Math.round((chapter.word_count || 1000) / 150));
  const status = chapter.extraction_status || (chapter.enhanced_layout_text ? 'ready' : 'queued');
  return (
    <button
      type="button"
      aria-current={isActive ? 'true' : undefined}
      onClick={onSelect}
      className={`flex w-full items-start justify-between gap-3 border-l-2 px-3 py-2.5 text-left text-sm hover:bg-page ${
        isActive ? 'border-accent font-semibold' : 'border-transparent'
      }`}
    >
      <span className="min-w-0 flex-1">
        <span className="block truncate">{chapter.title}</span>
        <span className="mt-0.5 block text-xs font-normal text-muted">
          ~{minutes} min{showPages ? ` · p. ${chapter.start_page}` : ''}
          {showPages && chapter.end_page !== chapter.start_page ? `-${chapter.end_page}` : ''}
        </span>
      </span>
      {status === 'extracting' && <span className="shrink-0 pt-0.5 text-xs text-muted">Preparing…</span>}
      {status === 'queued' && <span className="shrink-0 pt-0.5 text-xs text-muted">Waiting</span>}
    </button>
  );
};
