'use client';

import React, { useState } from 'react';
import { ChapterFix } from '@/lib/types';

interface IssueMarkProps {
  text: string;
  /** A fix Echo applied by itself (green dotted underline). */
  fix: ChapterFix;
  isBusy: boolean;
  onUndo?: (fix: ChapterFix) => void;
}

/**
 * A spot Echo fixed by itself. Hover, focus or tap opens a small note that says so and offers
 * Undo. Problems are fixed automatically: the reader never asks the user to fix anything.
 */
export const IssueMark: React.FC<IssueMarkProps> = ({ text, fix, isBusy, onUndo }) => {
  const [open, setOpen] = useState(false);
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
        style={{ textDecorationColor: 'var(--fixed)' }}
        className="cursor-pointer rounded-sm underline decoration-dotted decoration-2 underline-offset-4"
      >
        {text}
      </span>
      {open && (
        // Padding, not margin, above the note: the pointer can move onto it without closing it.
        <span className="absolute left-0 top-full z-30 pt-1">
          <span
            role="dialog"
            className="flex w-max max-w-[260px] flex-col gap-2 rounded border border-hairline bg-paper p-3 text-left font-serif text-xs not-italic text-ink"
          >
            <span className="font-semibold" style={{ color: 'var(--fixed)' }}>
              {title}
            </span>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onUndo?.(fix)}
              className="self-start rounded border border-line px-2.5 py-1 text-xs hover:bg-page disabled:opacity-60"
            >
              {isBusy ? 'Undoing…' : 'Undo'}
            </button>
          </span>
        </span>
      )}
    </span>
  );
};
