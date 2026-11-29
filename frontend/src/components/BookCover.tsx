'use client';

import React, { useEffect, useRef, useState } from 'react';
import type { BookMetadata } from '@/lib/types';
import { coverColor, coverText, leans } from '@/lib/shelf';

interface BookCoverProps {
  book: BookMetadata;
  note: string;
  onOpen: () => void;
  onRemove: () => void;
}

/** A drawn book cover: one calm colour, darker spine edge, title and author in Lora. */
export const BookCover: React.FC<BookCoverProps> = ({ book, note, onOpen, onRemove }) => {
  const color = coverColor(book.book_id);
  const text = coverText(book.title, book.author || 'Author unknown');
  const lean = leans(book.book_id);
  const [menuOpen, setMenuOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setMenuOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [menuOpen]);

  return (
    <div ref={ref} className="relative group mx-auto w-full max-w-[120px]">
      <button
        type="button"
        onClick={onOpen}
        aria-label={`Open ${book.title}`}
        className="block w-full text-left font-serif outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        style={{ transform: lean ? 'rotate(4deg)' : undefined, transformOrigin: 'bottom left' }}
      >
        <div
          className="relative w-full aspect-[5/7] overflow-hidden rounded-[2px] flex flex-col justify-between py-3 pr-2 pl-4"
          style={{
            background: color,
            color: '#F6EEDC',
          }}
        >
          <span
            className="absolute inset-y-0 left-0 w-[7px]"
            style={{ background: `color-mix(in srgb, ${color} 62%, #000)` }}
            aria-hidden="true"
          />
          <span className="block text-[12px] leading-snug font-semibold line-clamp-3 break-words">{text.title}</span>
          <span className="block text-[10px] italic leading-tight line-clamp-1 opacity-90">{text.author}</span>
        </div>
      </button>
      <p className="mt-2 text-[11px] text-muted font-serif text-center">{note}</p>

      <button
        type="button"
        onClick={() => setMenuOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        aria-label={`More for ${book.title}`}
        className="absolute -top-2 -right-2 w-6 h-6 rounded-full border border-hairline bg-paper text-ink text-sm leading-none flex items-center justify-center opacity-0 group-hover:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100"
      >
        ⋯
      </button>
      {menuOpen && (
        <div role="menu" className="absolute top-5 right-0 z-10 rounded border border-hairline bg-paper py-1 min-w-[96px]">
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setMenuOpen(false);
              onRemove();
            }}
            className="w-full px-3 py-1.5 text-left text-xs font-serif text-ink hover:bg-page"
          >
            Remove
          </button>
        </div>
      )}
    </div>
  );
};
