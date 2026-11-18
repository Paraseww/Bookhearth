'use client';

import React from 'react';
import { ContentsEntry } from '@/lib/contents';

interface ContentsGridProps {
  entries: ContentsEntry[];
  isDark: boolean;
  isSepia: boolean;
}

/** A book's contents page as a clean two-column grid: title, dotted leader, page number. */
export const ContentsGrid: React.FC<ContentsGridProps> = ({ entries, isDark, isSepia }) => {
  const muted = isDark ? 'text-slate-400' : isSepia ? 'text-[#7A6A55]' : 'text-[#786E65]';
  const leader = isDark ? 'border-slate-500/40' : 'border-black/25';

  return (
    <ol className="my-8 space-y-1 list-none p-0" aria-label="Contents">
      {entries.map((entry, i) => {
        const indent = { paddingLeft: `${entry.level * 1.5}rem` };
        if (entry.group) {
          return (
            <li
              key={i}
              style={indent}
              className={`pt-5 pb-1 font-reader-sans text-xs font-bold uppercase tracking-[0.2em] ${muted}`}
            >
              {entry.title}
            </li>
          );
        }
        if (entry.page === null) {
          return (
            <li key={i} style={indent} className="py-1">
              {entry.title}
            </li>
          );
        }
        return (
          <li
            key={i}
            style={indent}
            className={`grid grid-cols-[auto_1fr_auto] items-baseline gap-x-2 py-1 ${entry.level > 0 ? 'text-[0.94em]' : ''}`}
          >
            <span className="min-w-0">{entry.title}</span>
            <span aria-hidden className={`border-b-2 border-dotted ${leader} translate-y-[-0.3em]`} />
            <span className={`tabular-nums ${muted}`}>{entry.page}</span>
          </li>
        );
      })}
    </ol>
  );
};
