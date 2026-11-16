'use client';

import React, { useState } from 'react';
import { X, Search, Clock, CheckCircle2, Loader2, Hourglass } from 'lucide-react';
import { Chapter } from '@/lib/types';
import { ReaderTheme } from './ReaderDisplayModal';
import { useEscapeKey } from '@/lib/hooks';

interface ReaderTocDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapters: Chapter[];
  activeChapterId: string | null;
  onSelectChapter: (chapter: Chapter) => void;
  theme: ReaderTheme;
}

export const ReaderTocDrawer: React.FC<ReaderTocDrawerProps> = ({
  isOpen,
  onClose,
  chapters,
  activeChapterId,
  onSelectChapter,
  theme,
}) => {
  const [query, setQuery] = useState('');
  useEscapeKey(isOpen, onClose);

  if (!isOpen) return null;

  const isDark = theme === 'dark';
  const isSepia = theme === 'sepia';

  const drawerBg = isDark
    ? 'bg-[#15171B] border-[#252A34] text-[#DDD7CE]'
    : isSepia
    ? 'bg-[#F1E8D2] border-[#DECFA9] text-[#3D3222]'
    : 'bg-[#F7F1E4] border-[#E3D7C3] text-[#2C2621]';

  const itemHover = isDark
    ? 'hover:bg-[#1E222A]'
    : isSepia
    ? 'hover:bg-[#E8DCBF]'
    : 'hover:bg-[#ECE0CD]';

  const activeItem = isDark
    ? 'bg-[#212733] text-amber-400 font-bold border-l-2 border-amber-400'
    : isSepia
    ? 'bg-[#E3D4B0] text-[#784B16] font-bold border-l-2 border-[#966733]'
    : 'bg-[#E6D7BE] text-[#694212] font-bold border-l-2 border-[#966733]';

  const inputBg = isDark
    ? 'bg-[#0E0F12] border-[#252A34] text-slate-200 placeholder-slate-500'
    : isSepia
    ? 'bg-[#EAE0C7] border-[#DECFA9] text-[#2A2114] placeholder-[#8C7A65]'
    : 'bg-[#EFE5D4] border-[#DFD3BF] text-[#1E1914] placeholder-[#8A7D6E]';

  const filtered = chapters.filter((c) =>
    c.title.toLowerCase().includes(query.toLowerCase())
  );

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-stretch justify-start bg-black/50 backdrop-blur-[2px] animate-in fade-in duration-150"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="toc-drawer-title"
        onClick={(e) => e.stopPropagation()}
        className={`w-full max-w-sm sm:max-w-md h-full border-r p-6 shadow-2xl flex flex-col transition-all ${drawerBg}`}
      >
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-black/10 dark:border-white/10 mb-4">
          <div>
            <h3 id="toc-drawer-title" className="text-base font-bold tracking-tight">Table of Contents</h3>
            <span className="text-xs opacity-60">
              {chapters.filter((c) => (c.kind ?? 'chapter') === 'chapter').length} chapters in this book
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close table of contents"
            className="p-1.5 rounded-xl hover:bg-black/5 dark:hover:bg-white/10 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Search Input */}
        <div className="relative mb-3">
          <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 opacity-50" />
          <input
            type="text"
            placeholder="Search chapters..."
            aria-label="Search chapters"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className={`w-full pl-8 pr-3 py-2 rounded-xl text-xs border focus:outline-none transition ${inputBg}`}
          />
        </div>

        {/* Live Extraction Progress Meter */}
        {chapters.length > 0 && (() => {
          const readyCount = chapters.filter((c) => c.extraction_status === 'ready' || Boolean(c.enhanced_layout_text)).length;
          const progressPct = Math.round((readyCount / chapters.length) * 100);
          return (
            <div className="mb-4 px-3 py-2.5 rounded-xl border border-black/5 dark:border-white/10 bg-black/[0.02] dark:bg-white/[0.02]">
              <div className="flex items-center justify-between text-[11px] mb-1.5">
                <span className="font-medium opacity-70">Chapters Ready</span>
                <span className="font-mono font-semibold">{readyCount} / {chapters.length} ({progressPct}%)</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-black/10 dark:bg-white/10 overflow-hidden">
                <div
                  className="h-full bg-emerald-500 transition-all duration-500 ease-out"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>
          );
        })()}

        {/* Chapters Scroll List */}
        <div className="flex-1 overflow-y-auto space-y-1 pr-1">
          {filtered.map((chapter, position) => {
            const isActive = chapter.id === activeChapterId;
            const minutes = Math.max(1, Math.round((chapter.word_count || 1000) / 150));
            const status = chapter.extraction_status || (chapter.enhanced_layout_text ? 'ready' : 'queued');
            const kind = chapter.kind ?? 'chapter';
            const previousKind = position > 0 ? filtered[position - 1].kind ?? 'chapter' : null;
            const groupLabel =
              kind !== previousKind
                ? kind === 'front'
                  ? 'Front matter'
                  : kind === 'back'
                  ? 'Back matter'
                  : 'Chapters'
                : null;

            return (
              <React.Fragment key={chapter.id}>
              {groupLabel && (
                <div className="px-3 pt-3 pb-1 text-[10px] font-bold uppercase tracking-wider opacity-50">
                  {groupLabel}
                </div>
              )}
              <button
                type="button"
                aria-current={isActive ? 'true' : undefined}
                onClick={() => {
                  onSelectChapter(chapter);
                  onClose();
                }}
                className={`w-full text-left p-3 rounded-xl cursor-pointer transition flex items-start justify-between gap-3 text-xs ${
                  isActive ? activeItem : itemHover
                } ${kind !== 'chapter' && !isActive ? 'opacity-60' : ''}`}
              >
                <div className="min-w-0 flex-1">
                  <h4 className="font-medium truncate">{chapter.title}</h4>
                  <div className="flex items-center gap-2 mt-1 opacity-60 text-[11px]">
                    <span className="flex items-center gap-1">
                      <Clock className="w-2.5 h-2.5" />
                      ~{minutes}m
                    </span>
                    <span>•</span>
                    <span>
                      p. {chapter.start_page}
                      {chapter.end_page !== chapter.start_page ? `-${chapter.end_page}` : ''}
                    </span>
                  </div>
                </div>

                {/* Status Badges */}
                <div className="flex items-center gap-1.5 shrink-0 pt-0.5">
                  {status === 'ready' && (
                    <span
                      title="Ready to read & listen"
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                    >
                      <CheckCircle2 className="w-2.5 h-2.5 text-emerald-400" />
                      Ready
                    </span>
                  )}
                  {status === 'extracting' && (
                    <span
                      title="Formatting this chapter for comfortable reading"
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-medium bg-amber-500/15 text-amber-400 border border-amber-500/30 animate-pulse"
                    >
                      <Loader2 className="w-2.5 h-2.5 animate-spin text-amber-400" />
                      Preparing
                    </span>
                  )}
                  {status === 'queued' && (
                    <span
                      title="Waiting in line to be prepared"
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-medium bg-slate-500/10 text-slate-400 border border-slate-500/20"
                    >
                      <Hourglass className="w-2.5 h-2.5 text-slate-400" />
                      Queued
                    </span>
                  )}
                </div>
              </button>
              </React.Fragment>
            );
          })}
        </div>
      </div>
    </div>
  );
};

