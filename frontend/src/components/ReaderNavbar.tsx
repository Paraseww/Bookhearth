'use client';

import React from 'react';
import {
  ChevronLeft,
  List,
  Sparkles,
  Theater,
  BookOpen,
} from 'lucide-react';
import { ReaderTheme } from './ReaderDisplayModal';

interface ReaderNavbarProps {
  theme: ReaderTheme;
  bookTitle?: string;
  chapterTitle?: string;
  onBackToLibrary: () => void;
  onOpenToc: () => void;
  onOpenDisplay: () => void;
  onOpenVoiceStudio: () => void;
  onOpenNotes: () => void;
  onOpenGateway: () => void;
  isAiConfigured?: boolean;
  activeProviderName?: string;
}

export const ReaderNavbar: React.FC<ReaderNavbarProps> = ({
  theme,
  bookTitle,
  chapterTitle,
  onBackToLibrary,
  onOpenToc,
  onOpenDisplay,
  onOpenVoiceStudio,
  onOpenNotes,
  onOpenGateway,
  isAiConfigured,
  activeProviderName,
}) => {
  const isDark = theme === 'dark';
  const isSepia = theme === 'sepia';

  const navBg = isDark
    ? 'bg-[#121316]/95 border-[#20242D] text-[#DDD7CE]'
    : isSepia
    ? 'bg-[#F4ECD8]/95 border-[#E2D5B7] text-[#3D3222]'
    : 'bg-[#FBF8F1]/95 border-[#ECE2D2] text-[#2C2621]';

  const buttonClass = isDark
    ? 'hover:bg-[#1E222A] text-slate-300 hover:text-white'
    : isSepia
    ? 'hover:bg-[#EAE0C7] text-[#5A4833] hover:text-[#2A2114]'
    : 'hover:bg-[#F0E6D5] text-[#615546] hover:text-[#1E1914]';

  return (
    <header
      className={`sticky top-0 z-30 w-full backdrop-blur-md border-b px-4 sm:px-8 py-2.5 transition-colors duration-200 ${navBg}`}
    >
      <div className="max-w-6xl mx-auto flex items-center justify-between gap-4">
        {/* Left: Back to Bookshelf */}
        <button
          onClick={onBackToLibrary}
          aria-label="Back to library"
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium transition ${buttonClass}`}
          title="Return to your Bookshelf Library"
        >
          <ChevronLeft className="w-4 h-4" />
          <span className="font-semibold hidden sm:inline">Library</span>
        </button>

        {/* Center: Book & Chapter Title */}
        <div className="text-center min-w-0 max-w-md truncate px-2">
          <h2 className="text-xs sm:text-sm font-bold truncate">
            {chapterTitle || 'Reading'}
          </h2>
          {bookTitle && (
            <p className="text-[11px] opacity-60 truncate mt-0.5">
              {bookTitle}
            </p>
          )}
        </div>

        {/* Right Action Bar */}
        <div className="flex items-center gap-1 sm:gap-1.5">
          {/* Table of Contents */}
          <button
            onClick={onOpenToc}
            aria-label="Table of contents"
            className={`p-2 rounded-xl transition ${buttonClass}`}
            title="Table of Contents (Chapters)"
          >
            <List className="w-4 h-4" />
          </button>

          {/* Aa Display Settings */}
          <button
            onClick={onOpenDisplay}
            aria-label="Display settings"
            className={`px-2.5 py-1.5 rounded-xl text-xs font-bold transition flex items-center gap-1 ${buttonClass}`}
            title="Display Settings (Noir / Warm Paper / Sepia, Font, Size)"
          >
            <span className="text-sm font-bookerly">Aa</span>
          </button>

          {/* X-Ray / Casting Studio */}
          <button
            onClick={onOpenVoiceStudio}
            aria-label="Voice studio"
            className={`p-2 rounded-xl transition ${buttonClass}`}
            title="Cast Drama Studio (Voice Actors)"
          >
            <Theater className="w-4 h-4" />
          </button>

          {/* Study Notes & Summary */}
          <button
            onClick={onOpenNotes}
            aria-label="Study companion"
            className={`p-2 rounded-xl transition ${buttonClass}`}
            title="Study Companion (Executive Summary & Notes)"
          >
            <BookOpen className="w-4 h-4" />
          </button>

          {/* Universal AI Gateway Hub */}
          <button
            onClick={onOpenGateway}
            aria-label={isAiConfigured ? `AI settings (${activeProviderName || 'ready'})` : 'Connect an AI key'}
            className={`hidden md:flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-medium transition border ${
              !isAiConfigured
                ? 'border-amber-500/40 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20 shadow-sm shadow-amber-500/10'
                : isDark
                ? 'border-slate-800 bg-[#17191E] text-slate-300 hover:text-white'
                : isSepia
                ? 'border-[#DECFA9] bg-[#EDE2C6] text-[#4A3B29] hover:text-[#2A2114]'
                : 'border-[#E0D4C0] bg-[#F2E8D7] text-[#524637] hover:text-[#1E1914]'
            }`}
            title={isAiConfigured ? 'AI Engine Ready' : 'AI Key Required - Click to connect free API key'}
          >
            {!isAiConfigured ? (
              <>
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse shrink-0" />
                <span className="text-[11px] font-semibold text-amber-300">Connect AI Key</span>
              </>
            ) : (
              <>
                <Sparkles className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                <span className="text-[11px] font-semibold">{activeProviderName || 'AI Ready'}</span>
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" />
              </>
            )}
          </button>
        </div>
      </div>
    </header>
  );
};

