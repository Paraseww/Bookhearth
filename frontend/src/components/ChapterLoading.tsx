'use client';

import React, { useEffect, useState } from 'react';
import { loadingLine } from '@/lib/loadingLines';

interface ChapterLoadingProps {
  /** "Preparing chapter 3…": what screen readers hear (once). */
  label: string;
  /** The chapter's pages, for the funny lines; null for a book without pages. */
  pages: [number, number] | null;
  scanned: boolean;
  /** The plain sentence under the funny line. */
  note: string;
}

const LINE_WIDTHS = [50, 44, 52, 40, 50, 30];
const ROTATE_MS = 4000;

/** While a chapter's text is being extracted: a page read line by line by a soft scan line, and a funny line. */
export const ChapterLoading: React.FC<ChapterLoadingProps> = ({ label, pages, scanned, note }) => {
  // Start at a random line so every wait does not open with the same joke.
  const [index, setIndex] = useState(() => Math.floor(Math.random() * 8));
  useEffect(() => {
    const timer = window.setInterval(() => setIndex((i) => i + 1), ROTATE_MS);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div className="py-8 text-center font-serif" role="status">
      <span className="sr-only">{label}</span>
      <div className="echo-loading-page mx-auto" aria-hidden="true">
        <span className="echo-loading-beam" />
        {LINE_WIDTHS.map((width, i) => (
          <i key={i} style={{ top: `${14 + i * 12}px`, width: `${width}px`, animationDelay: `${0.1 + i * 0.35}s` }} />
        ))}
      </div>
      <p key={index} className="echo-loading-line mt-5 text-sm italic text-ink" aria-hidden="true">
        {loadingLine(index, pages, scanned)}
      </p>
      <p className="mx-auto mt-1.5 max-w-md text-xs text-muted" aria-hidden="true">
        {note}
      </p>
    </div>
  );
};
