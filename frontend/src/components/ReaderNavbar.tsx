'use client';

import React from 'react';
import { AccountMenu } from './AccountMenu';
import type { AccountUser } from '@/lib/types';

interface ReaderNavbarProps {
  bookTitle?: string;
  chapterTitle?: string;
  onBackToLibrary: () => void;
  onOpenToc: () => void;
  onOpenDisplay: () => void;
  /** A plain "Voices" button until the audio bar takes it over. */
  onOpenVoiceStudio: () => void;
  onOpenNotes: () => void;
  onOpenGateway: () => void;
  user: AccountUser;
  onSignOut: () => void;
}

const BUTTON =
  'px-2.5 py-1.5 rounded text-sm font-serif text-ink hover:bg-paper outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** A quiet top bar: back to the shelf, where you are, and the reader's few controls. */
export const ReaderNavbar: React.FC<ReaderNavbarProps> = ({
  bookTitle,
  chapterTitle,
  onBackToLibrary,
  onOpenToc,
  onOpenDisplay,
  onOpenVoiceStudio,
  onOpenNotes,
  onOpenGateway,
  user,
  onSignOut,
}) => (
  <header className="sticky top-0 z-30 w-full border-b border-hairline bg-page px-3 sm:px-6 py-2">
    <div className="mx-auto flex max-w-6xl items-center justify-between gap-3">
      <button type="button" onClick={onBackToLibrary} className={`${BUTTON} shrink-0`}>
        <span aria-hidden="true">← </span>Shelf
      </button>

      <p className="min-w-0 flex-1 truncate text-center font-serif text-sm text-muted">
        {bookTitle && <span>{bookTitle}</span>}
        {bookTitle && chapterTitle && <span aria-hidden="true"> · </span>}
        <span className="text-ink">{chapterTitle || 'Reading'}</span>
      </p>

      <div className="flex shrink-0 items-center gap-0.5 sm:gap-1">
        <button type="button" onClick={onOpenToc} className={BUTTON}>
          <span aria-hidden="true">☰ </span>Chapters
        </button>
        <button type="button" onClick={onOpenNotes} className={BUTTON}>
          Notes
        </button>
        <button type="button" onClick={onOpenDisplay} aria-label="Display settings" className={BUTTON}>
          Aa
        </button>
        <button type="button" onClick={onOpenVoiceStudio} className={BUTTON}>
          Voices
        </button>
        <AccountMenu user={user} onSignOut={onSignOut} onOpenClaudeSettings={onOpenGateway} />
      </div>
    </div>
  </header>
);
