'use client';

import React, { useEffect, useRef } from 'react';
import { scrollShare } from '@/lib/scrollLine';
import { barChapterName } from '@/lib/chapterHead';
import { favouriteWords } from '@/lib/profile';
import { ProfileButton, type ProfileButtonProps } from './ProfileButton';

interface ReaderNavbarProps {
  bookTitle?: string;
  chapterTitle?: string;
  onBackToLibrary: () => void;
  onOpenToc: () => void;
  onOpenDisplay: () => void;
  onOpenNotes: () => void;
  /** This book is one of the reader's favourites, and the star that changes it. */
  favourite: boolean;
  onFavourite: () => void;
  /** The reader's avatar and name on the button that opens their profile. */
  profileButton: Omit<ProfileButtonProps, 'compact'>;
}

const ICON_BUTTON =
  'grid h-9 w-9 place-items-center rounded text-ink hover:bg-paper outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** A quiet top bar (user picked mockup A, 2026-12-22): back, the book over the chapter like a book's running header,
 * and the reader's controls as icons whose names show on hover (screen readers hear the full names). */
export const ReaderNavbar: React.FC<ReaderNavbarProps> = ({
  bookTitle,
  chapterTitle,
  onBackToLibrary,
  onOpenToc,
  onOpenDisplay,
  onOpenNotes,
  favourite,
  onFavourite,
  profileButton,
}) => (
  <header className="sticky top-0 z-30 w-full border-b border-hairline bg-page px-3 py-1.5 sm:px-6">
    <div className="mx-auto flex max-w-6xl items-center justify-between gap-3">
      {/* Both sides take equal room, so the title sits in the bar's true middle (user, 2026-12-22). */}
      <div data-bar-side className="flex flex-1 basis-0 items-center">
        <button type="button" onClick={onBackToLibrary} aria-label="Back to the shelf" title="Back to the shelf" className={ICON_BUTTON}>
          <Icon d="M12 4l-6 6 6 6" />
        </button>
      </div>

      <p className="min-w-0 max-w-[60%] shrink text-center font-serif leading-tight">
        {bookTitle && (
          <span data-bar-book className="block truncate text-[10px] uppercase tracking-[0.18em] text-muted">
            {bookTitle}
          </span>
        )}
        <span className="block truncate text-sm text-ink" title={chapterTitle}>
          {chapterTitle ? barChapterName(chapterTitle) : 'Reading'}
        </span>
      </p>

      <div data-bar-side className="flex flex-1 basis-0 items-center justify-end gap-0.5 sm:gap-1.5">
        <button type="button" onClick={onOpenToc} aria-label="Chapters" title="Chapters" className={ICON_BUTTON}>
          <Icon d="M4 6h12M4 10h12M4 14h12" />
        </button>
        <button type="button" onClick={onFavourite} aria-label="Favourite book" aria-pressed={favourite} title={favouriteWords(favourite)} className={ICON_BUTTON}>
          <svg
            aria-hidden="true"
            width="20"
            height="20"
            viewBox="0 0 24 24"
            strokeWidth="1.7"
            strokeLinejoin="round"
            className={favourite ? 'fill-[var(--accent)] stroke-[var(--accent)]' : 'fill-none stroke-current'}
          >
            <path d="M12 2.6l2.9 6 6.5.9-4.7 4.6 1.1 6.5-5.8-3.1-5.8 3.1 1.1-6.5-4.7-4.6 6.5-.9z" />
          </svg>
        </button>
        <button type="button" onClick={onOpenNotes} aria-label="Notebook" title="Notebook" className={ICON_BUTTON}>
          <Icon d="M6 3h8a1 1 0 011 1v12l-5-3-5 3V4a1 1 0 011-1z" />
        </button>
        <button type="button" onClick={onOpenDisplay} aria-label="Text size and theme" title="Text size and theme" className={`${ICON_BUTTON} font-serif`}>
          <span aria-hidden="true" className="leading-none">
            <span className="text-base">A</span>
            <span className="text-xs">a</span>
          </span>
        </button>
        <ProfileButton {...profileButton} compact />
      </div>
    </div>
    <ScrollLine />
  </header>
);

/** A small line icon in the ink colour. */
const Icon: React.FC<{ d: string }> = ({ d }) => (
  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <path d={d} />
  </svg>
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
