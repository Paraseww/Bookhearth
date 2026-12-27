import React, { useState } from 'react';
import { progressWords } from '@/lib/profile';

export interface FavouriteBook {
  id: string;
  title: string;
  author: string;
  /** Its cover colour on the shelf. */
  colour: string;
  progress: number | 'done' | null;
}

const SHOWN = 5;

/** The favourite books in the profile (user, 2026-12-27, picked the plain list): a click opens the book. */
export const FavouriteBooks: React.FC<{ books: FavouriteBook[]; onOpen: (id: string) => void }> = ({ books, onOpen }) => {
  const [all, setAll] = useState(false);
  return (
    <section aria-label="Favourite books" className="mt-6">
      <div className="mb-1.5 flex items-baseline justify-between gap-3">
        <h3 className="text-sm font-semibold">Favourite books</h3>
        {books.length > SHOWN && (
          <button type="button" onClick={() => setAll(!all)} className="text-xs text-muted underline underline-offset-2 hover:text-ink">
            {all ? 'Show fewer' : `Show all ${books.length}`}
          </button>
        )}
      </div>
      {books.length === 0 && (
        <p className="text-xs leading-relaxed text-muted">None yet. Click the star at the top while you read a book you love.</p>
      )}
      <ul>
        {(all ? books : books.slice(0, SHOWN)).map((b) => (
          <li key={b.id} className="border-b border-hairline">
            <button
              type="button"
              onClick={() => onOpen(b.id)}
              aria-label={`Open ${b.title}`}
              className="flex w-full items-center gap-3 px-1 py-2.5 text-left hover:bg-page outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
            >
              <span aria-hidden="true" className="h-9 w-2 shrink-0 rounded-[1px]" style={{ background: b.colour }} />
              <span className="min-w-0 flex-1">
                <span className="block break-words text-sm font-semibold leading-snug">{b.title}</span>
                {b.author && <span className="block break-words text-xs text-muted">{b.author}</span>}
              </span>
              <span className="shrink-0 text-xs text-muted">{progressWords(b.progress)}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
};
