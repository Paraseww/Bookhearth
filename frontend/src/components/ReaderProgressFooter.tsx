'use client';

import React from 'react';

/**
 * A quiet line while reading (user, 2026-12-05, like Kindle): time left in the chapter on the left, the book's percent
 * and time left on the right, and a thin line filled to where the reader is now. Sits at the top of the audio bar so it
 * is always visible.
 */
export const ReaderProgressFooter: React.FC<{ left: string; right: string; percent: number }> = ({ left, right, percent }) => (
  <div className="mx-auto max-w-3xl px-3 pt-1.5 sm:px-6" data-reading-progress>
    <div className="flex items-baseline justify-between gap-3 text-[11px] italic leading-tight text-muted">
      <span className="truncate">{left}</span>
      <span className="shrink-0">{right}</span>
    </div>
    <div
      className="mt-1 h-[2px] w-full bg-hairline"
      role="progressbar"
      aria-label="Share of the book read"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
    >
      <div className="h-full bg-accent" style={{ width: `${Math.min(100, Math.max(0, percent))}%` }} />
    </div>
  </div>
);
