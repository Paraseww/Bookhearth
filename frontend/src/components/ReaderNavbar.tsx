'use client';

import React, { useEffect, useRef } from 'react';
import { scrollShare } from '@/lib/scrollLine';
import { AccountMenu } from './AccountMenu';
import type { AccountUser } from '@/lib/types';

interface ReaderNavbarProps {
  bookTitle?: string;
  chapterTitle?: string;
  onBackToLibrary: () => void;
  onOpenToc: () => void;
  onOpenDisplay: () => void;
  onOpenNotes: () => void;
  onOpenGateway: () => void;
  user: AccountUser;
  onSignOut: () => void;
}

const BUTTON =
  'px-2 sm:px-2.5 py-1.5 rounded text-sm font-serif text-ink hover:bg-paper outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** A quiet top bar: back to the shelf, where you are, and the reader's few controls. */
export const ReaderNavbar: React.FC<ReaderNavbarProps> = ({
  bookTitle,
  chapterTitle,
  onBackToLibrary,
  onOpenToc,
  onOpenDisplay,
  onOpenNotes,
  onOpenGateway,
  user,
  onSignOut,
}) => (
  <header className="sticky top-0 z-30 w-full border-b border-hairline bg-page px-3 sm:px-6 py-2">
    <div className="mx-auto flex max-w-6xl items-center justify-between gap-3">
      <button type="button" onClick={onBackToLibrary} aria-label="Back to the shelf" className={`${BUTTON} shrink-0`}>
        <span aria-hidden="true">←</span>
        <span className="hidden sm:inline"> Shelf</span>
      </button>

      <p className="min-w-0 flex-1 truncate text-center font-serif text-sm text-muted">
        {bookTitle && <span>{bookTitle}</span>}
        {bookTitle && chapterTitle && <span aria-hidden="true"> · </span>}
        <span className="text-ink">{chapterTitle || 'Reading'}</span>
      </p>

      <div className="flex shrink-0 items-center gap-0.5 sm:gap-1">
        <button type="button" onClick={onOpenToc} aria-label="Chapters" className={BUTTON}>
          <span aria-hidden="true">☰</span>
          <span className="hidden sm:inline"> Chapters</span>
        </button>
        <button type="button" onClick={onOpenNotes} aria-label="Notebook" className={BUTTON}>
          Notebook
        </button>
        <button type="button" onClick={onOpenDisplay} aria-label="Display settings (Aa)" className={BUTTON}>
          Aa
        </button>
        <AccountMenu user={user} onSignOut={onSignOut} onOpenClaudeSettings={onOpenGateway} />
      </div>
    </div>
    <ScrollLine />
  </header>
);

/** A thin gold line along the bar's bottom edge that grows as the reader scrolls down the chapter, like Kindle (user
 * picked mockup A, 2026-12-22). Drawn straight on the element (no re-render per scroll). */
const ScrollLine: React.FC = () => {
  const line = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    let frame = 0;
    const draw = () => {
      frame = 0;
      const doc = document.documentElement;
      const share = scrollShare(window.scrollY, doc.scrollHeight, window.innerHeight);
      if (line.current) line.current.style.transform = `scaleX(${share})`;
    };
    const ask = () => {
      if (!frame) frame = requestAnimationFrame(draw);
    };
    draw();
    window.addEventListener('scroll', ask, { passive: true });
    window.addEventListener('resize', ask);
    // The chapter's length changes as its text and pictures load.
    const grow = new ResizeObserver(ask);
    grow.observe(document.body);
    return () => {
      if (frame) cancelAnimationFrame(frame);
      window.removeEventListener('scroll', ask);
      window.removeEventListener('resize', ask);
      grow.disconnect();
    };
  }, []);
  return (
    <span aria-hidden="true" className="pointer-events-none absolute inset-x-0 -bottom-px h-0.5">
      <span ref={line} className="block h-full origin-left bg-accent" style={{ transform: 'scaleX(0)' }} />
    </span>
  );
};
