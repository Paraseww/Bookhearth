import React from 'react';
import type { BookNotes, NoteItem } from '@/lib/profileBooks';
import { LINK } from './AiSignIn';

const ROW = 'outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** The line in the profile that leads to them. */
export const NotesLine: React.FC<{ count: number; onOpen: () => void }> = ({ count, onOpen }) => (
  <button type="button" onClick={onOpen} className={`mt-6 flex w-full items-center justify-between gap-3 border-b border-hairline px-1 py-3 text-left ${ROW}`}>
    <span className="text-sm font-semibold">Notes and highlights</span>
    <span className="text-xs text-muted">
      {count} <span aria-hidden="true">›</span>
    </span>
  </button>
);

/** Every note and highlight, book by book; a click opens the book there. */
export const AllNotes: React.FC<{ books: BookNotes[]; onBack: () => void; onOpen: (bookId: string, item: NoteItem) => void }> = ({ books, onBack, onOpen }) => (
  <div>
    <button type="button" onClick={onBack} className={`${LINK} mb-3`}>
      ← Profile
    </button>
    {books.length === 0 && <p className="text-sm text-muted">None yet. Select words in a book to highlight them or write a note.</p>}
    {books.map((b) => (
      <section key={b.id} aria-label={b.title} className="mb-6">
        <h3 className="mb-1 flex items-center gap-2.5 text-sm font-semibold">
          <span aria-hidden="true" className="h-[18px] w-2 shrink-0 rounded-[1px]" style={{ background: b.colour }} />
          <span className="min-w-0 break-words">{b.title}</span>
        </h3>
        <ul>
          {b.items.map((n) => (
            <li key={n.id} className="border-b border-hairline">
              <button type="button" onClick={() => onOpen(b.id, n)} className={`block w-full px-1 py-2.5 text-left ${ROW}`}>
                {n.quote && (
                  <span className="block break-words font-serif text-sm leading-relaxed">
                    <mark className="whitespace-pre-line text-inherit" style={{ background: `var(--hl-${n.colour})` }}>
                      {n.quote}
                    </mark>
                  </span>
                )}
                {n.note && <span className={`block whitespace-pre-line break-words text-sm ${n.quote ? 'mt-1 italic' : ''}`}>{n.note}</span>}
                {n.where && <span className="mt-0.5 block text-xs text-muted">{n.where}</span>}
              </button>
            </li>
          ))}
        </ul>
      </section>
    ))}
  </div>
);
