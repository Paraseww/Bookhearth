'use client';

import React, { useState } from 'react';
import { ChapterFix } from '@/lib/types';

interface IssueMarkProps {
  text: string;
  /** A fix Echo applied by itself (green dotted underline). */
  fix: ChapterFix;
}

/**
 * A spot Echo fixed by itself. Hover, focus or tap opens a small note that says so. Problems are
 * fixed automatically, and readers never fix or undo anything (user, 2026-12-02).
 */
export const IssueMark: React.FC<IssueMarkProps> = ({ text, fix }) => {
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
        <span className="absolute left-0 top-full z-30 pt-1">
          <span
            role="note"
            className="block w-max max-w-[260px] rounded border border-hairline bg-paper px-3 py-2 text-left font-serif text-xs font-semibold not-italic"
            style={{ color: 'var(--fixed)' }}
          >
            {title}
          </span>
        </span>
      )}
    </span>
  );
};
