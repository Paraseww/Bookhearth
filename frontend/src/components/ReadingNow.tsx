import React from 'react';
import { leftText, minutesLeft, paceText, type ProfileBook, type ShelfChapter } from '@/lib/profileBooks';

const ROW = 'outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** The book the reader is in: how much is left, and how long that takes at their own pace (user, 2026-12-27). */
export const ReadingNow: React.FC<{
  book: ProfileBook & { percent: number };
  chapters: ShelfChapter[] | undefined;
  rate: number;
  dailySeconds: number;
  onOpen: () => void;
}> = ({ book, chapters, rate, dailySeconds, onOpen }) => {
  const left = minutesLeft(chapters, book.percent, rate);
  const pace = left === null ? null : paceText(left, dailySeconds);
  return (
    <section aria-label="Reading now" className="mt-6">
      <h3 className="mb-1.5 text-sm font-semibold">Reading now</h3>
      <button type="button" onClick={onOpen} aria-label={`Continue ${book.title}`} className={`flex w-full items-center gap-3 px-1 py-2 text-left ${ROW}`}>
        <span aria-hidden="true" className="h-12 w-2 shrink-0 rounded-[1px]" style={{ background: book.colour }} />
        <span className="min-w-0 flex-1">
          <span className="block break-words text-sm font-semibold leading-snug">{book.title}</span>
          <span aria-hidden="true" className="my-1.5 block h-[3px] overflow-hidden rounded-full bg-hairline">
            <span className="block h-full bg-accent" style={{ width: `${book.percent}%` }} />
          </span>
          <span className="block min-h-4 text-xs text-muted">
            {left !== null && <span className="text-ink">{leftText(left)}</span>}
            {pace && ` · ${pace}`}
          </span>
        </span>
      </button>
    </section>
  );
};
