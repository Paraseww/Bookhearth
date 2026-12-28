'use client';

import React from 'react';
import { ContentsEntry } from '@/lib/contents';

interface ContentsGridProps {
  entries: ContentsEntry[];
}

/** A book's contents page as a clean grid: title, dotted leader, page number. */
export const ContentsGrid: React.FC<ContentsGridProps> = ({ entries }) => (
  <ol className="my-8 space-y-1 list-none p-0" aria-label="Contents">
    {entries.map((entry, i) => {
      const indent = { paddingLeft: `${entry.level * 1.5}rem` };
      if (entry.group) {
        return (
          <li key={i} style={indent} className="pt-5 pb-1 font-sans text-xs font-semibold uppercase tracking-[0.15em] text-muted">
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
          <span aria-hidden className="border-b-2 border-dotted border-line translate-y-[-0.3em]" />
          <span className="tabular-nums text-muted">{entry.page}</span>
        </li>
      );
    })}
  </ol>
);
