'use client';

import React, { useEffect, useRef, useState } from 'react';
import type { BookMetadata } from '@/lib/types';
import { coverColor, coverText, coverOrnament, leans, wrapLines, COVER_TEXT, COVER_GOLD } from '@/lib/shelf';

/** Id of the shared texture filters rendered once by CoverFilters. */
export const COVER_GRAIN_ID = 'echo-cover-grain';
export const COVER_ROUGH_ID = 'echo-cover-rough';

const INK = '#3A2E24';
export const COVER_CLIP_ID = 'echo-cover-clip';

/** Longest a text line may be inside the inner gold frame (x 18 to 64). */
const MAX_LINE = 44;
function fit(line: string, perChar: number): { textLength?: number; lengthAdjust?: 'spacingAndGlyphs' } {
  const w = line.length * perChar;
  return w > MAX_LINE ? { textLength: MAX_LINE, lengthAdjust: 'spacingAndGlyphs' } : {};
}

/** Hidden SVG defs, rendered once per page: leather grain and slightly hand-drawn edges. */
export const CoverFilters: React.FC = () => (
  <svg width="0" height="0" aria-hidden="true" focusable="false" style={{ position: 'absolute' }}>
    <defs>
      <clipPath id={COVER_CLIP_ID}>
        <rect x="0.6" y="0.6" width="72.8" height="102.8" rx="3" />
      </clipPath>
      <filter id={COVER_GRAIN_ID} x="0" y="0" width="100%" height="100%">
        <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="4" result="n" />
        <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 .22 0" />
        <feComposite in2="SourceGraphic" operator="in" />
        <feBlend in="SourceGraphic" mode="multiply" />
      </filter>
      <filter id={COVER_ROUGH_ID}>
        <feTurbulence baseFrequency="0.04" numOctaves="2" seed="2" />
        <feDisplacementMap in="SourceGraphic" scale="1.2" />
      </filter>
    </defs>
  </svg>
);

interface BookCoverProps {
  book: BookMetadata;
  note: string;
  onOpen: () => void;
  onRemove: () => void;
}

export const BookCover: React.FC<BookCoverProps> = ({ book, note, onOpen, onRemove }) => {
  const color = coverColor(book.book_id);
  const text = coverText(book.title, book.author || 'Author unknown');
  const lean = leans(book.book_id);
  const ornament = coverOrnament(book.book_id);
  const titleLines = wrapLines(text.title, 9, 3);
  const titleY = titleLines.length === 3 ? 26 : titleLines.length === 2 ? 31 : 36;
  const authorLine = wrapLines(text.author, 14, 1)[0] ?? '';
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
        <svg
          viewBox="0 0 74 104"
          className="block w-full h-auto"
          aria-hidden="true"
          focusable="false"
          fontFamily="inherit"
        >
          <g filter={`url(#${COVER_ROUGH_ID})`}>
            <rect x="0.6" y="0.6" width="72.8" height="102.8" rx="3" fill={color} filter={`url(#${COVER_GRAIN_ID})`} stroke={INK} strokeWidth="1.2" />
            <rect x="0.6" y="0.6" width="9" height="102.8" clipPath={`url(#${COVER_CLIP_ID})`} style={{ fill: `color-mix(in srgb, ${color} 75%, #000)` }} stroke={INK} strokeWidth="1" />
            <rect x="15" y="8" width="52" height="88" fill="none" stroke={COVER_GOLD} strokeWidth="1.2" />
            <rect x="18" y="11" width="46" height="82" fill="none" stroke={COVER_GOLD} strokeWidth="0.5" />
            {titleLines.map((line, i) => (
              <text key={i} x="41" y={titleY + i * 10} fill={COVER_TEXT} fontSize="8" textAnchor="middle" {...fit(line, 5)}>
                {line}
              </text>
            ))}
            {ornament === 'rule' && <path d="M33 62 h16 M37 65 h8" stroke={COVER_GOLD} strokeWidth="0.8" fill="none" />}
            {ornament === 'circle' && <circle cx="41" cy="63" r="4.5" stroke={COVER_GOLD} strokeWidth="0.8" fill="none" />}
            {ornament === 'diamond' && <path d="M41 58.5 l4.5 4.5 l-4.5 4.5 l-4.5 -4.5 Z" stroke={COVER_GOLD} strokeWidth="0.8" fill="none" />}
            <text x="41" y="87" fill={COVER_TEXT} fontSize="6" fontStyle="italic" textAnchor="middle" {...fit(authorLine, 3.4)}>
              {authorLine}
            </text>
          </g>
        </svg>
      </button>
      <p className="mt-2 text-[11px] text-muted font-serif text-center">{note}</p>

      <button
        type="button"
        onClick={() => setMenuOpen((o) => !o)}
        aria-expanded={menuOpen}
        aria-label={`More for ${book.title}`}
        className="absolute -top-2 -right-2 w-6 h-6 rounded-full border border-hairline bg-paper text-ink text-sm leading-none flex items-center justify-center opacity-0 group-hover:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100"
      >
        ⋯
      </button>
      {menuOpen && (
        <div className="absolute top-5 right-0 z-10 rounded border border-hairline bg-paper py-1 min-w-[96px]">
          <button
            type="button"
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
