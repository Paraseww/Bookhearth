'use client';

import React, { useState } from 'react';
import { Check, Loader2, Undo2 } from 'lucide-react';
import { ChapterFix } from '@/lib/types';

interface IssueMarkProps {
  text: string;
  /** A fix Echo applied by itself (green underline). */
  fix: ChapterFix;
  isBusy: boolean;
  isDark: boolean;
  onUndo?: (fix: ChapterFix) => void;
}

/**
 * A spot Echo fixed by itself. Hover, focus or tap opens a small popover that says so and offers
 * Undo. Problems are fixed automatically: the reader never asks the user to fix anything.
 */
export const IssueMark: React.FC<IssueMarkProps> = ({ text, fix, isBusy, isDark, onUndo }) => {
  const [open, setOpen] = useState(false);
  const underline = 'decoration-emerald-500 decoration-dotted underline underline-offset-4 decoration-2';
  const panel = isDark
    ? 'bg-[#1B1F28] border-[#30363F] text-slate-100 shadow-black/40'
    : 'bg-white border-[#E2D8C6] text-[#2C241B] shadow-black/10';
  const title = fix.by === 'ai' ? 'Fixed by AI' : 'Fixed';

  return (
    <span className="relative inline" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <span
        role="button"
        tabIndex={0}
        aria-label={title}
        onClick={() => setOpen((v) => !v)}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
        className={`cursor-pointer rounded-sm ${underline} ${isBusy ? 'animate-pulse' : ''}`}
      >
        {text}
      </span>
      {open && (
        // Padding, not margin, above the panel: the pointer can move onto it without closing it.
        <span className="absolute left-0 top-full z-30 pt-1">
          <span
            role="dialog"
            className={`flex w-max max-w-[260px] flex-col gap-2 rounded-lg border p-3 text-left font-reader-sans text-xs not-italic shadow-lg ${panel}`}
          >
            <span className="flex items-center gap-1.5 font-semibold">
              <Check className="w-3.5 h-3.5 text-emerald-500" />
              {title}
            </span>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onUndo?.(fix)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold border border-current/30 opacity-80 hover:opacity-100 disabled:opacity-60"
            >
              {isBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Undo2 className="w-3.5 h-3.5" />}
              <span>Undo</span>
            </button>
          </span>
        </span>
      )}
    </span>
  );
};
