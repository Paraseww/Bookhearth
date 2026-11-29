'use client';

import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { BookMetadata } from '@/lib/types';
import { coverColor, coverText, coverOrnament, titleFontSize, COVER_TEXT, COVER_GOLD } from '@/lib/shelf';

/** Id of the shared texture filters rendered once by CoverFilters. */
export const COVER_GRAIN_ID = 'echo-cover-grain';
export const COVER_ROUGH_ID = 'echo-cover-rough';

const INK = '#3A2E24';
export const COVER_CLIP_ID = 'echo-cover-clip';
export const PAGE_LINES_ID = 'echo-page-lines';

/** Book size in CSS px (aspect 74:104, the cover art's viewBox) and the depth of spine and page edges. */
export const BOOK_W = 112;
export const BOOK_H = 157;
const DEPTH = 18;

/** Hidden SVG defs, rendered once per page: leather grain and slightly hand-drawn edges. */
export const CoverFilters: React.FC = () => (
  <svg width="0" height="0" aria-hidden="true" focusable="false" style={{ position: 'absolute' }}>
    <defs>
      <clipPath id={COVER_CLIP_ID}>
        <rect x="0.6" y="0.6" width="72.8" height="102.8" rx="3" />
      </clipPath>
      <pattern id={PAGE_LINES_ID} width="18" height="3" patternUnits="userSpaceOnUse">
        <rect width="18" height="3" fill="#F3EAD3" />
        <path d="M0 2.5H18" stroke="#CDBB95" strokeWidth="0.8" />
      </pattern>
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
  const ornament = coverOrnament(book.book_id);
  const spine = `color-mix(in srgb, ${color} 70%, #000)`;
  const [menuOpen, setMenuOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const titleBox = useRef<HTMLSpanElement>(null);

  // Shrink the title step by step until all of it fits the box (never below 7px).
  useLayoutEffect(() => {
    const el = titleBox.current;
    if (!el) return;
    const fit = () => {
      let size = titleFontSize(text.title);
      el.style.fontSize = `${size}px`;
      while (el.scrollHeight > el.clientHeight && size > 7) {
        size -= 0.5;
        el.style.fontSize = `${size}px`;
      }
    };
    fit();
    // A web font that arrives late can be wider; measure again once fonts are ready.
    let cancelled = false;
    document.fonts?.ready.then(() => {
      if (!cancelled) fit();
    });
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(fit);
    ro?.observe(el);
    return () => {
      cancelled = true;
      ro?.disconnect();
    };
  }, [text.title]);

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
    <div ref={ref} className="relative group mx-auto" style={{ width: BOOK_W }}>
      <button
        type="button"
        onClick={onOpen}
        aria-label={`Open ${book.title}`}
        className="echo-book-btn block text-left font-serif outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        style={{ width: BOOK_W, height: BOOK_H }}
      >
        <span aria-hidden="true" className="block relative" style={{ width: BOOK_W, height: BOOK_H, perspective: 900 }}>
          {/* Flat contact shadow on the plank: one ellipse, no blur. Not turned with the book. */}
          <svg className="absolute left-0 -bottom-1 pointer-events-none" width={BOOK_W} height="8" viewBox="0 0 112 8" focusable="false">
            <ellipse cx="58" cy="4" rx="46" ry="3.2" style={{ fill: 'color-mix(in srgb, var(--ink) 18%, transparent)' }} />
          </svg>
          <span className="echo-book block relative" style={{ width: BOOK_W, height: BOOK_H, transformStyle: 'preserve-3d' }}>
            <span
              className="absolute top-0 bottom-0 left-0 block box-border"
              style={{
                width: DEPTH,
                background: spine,
                border: `1.3px solid ${INK}`,
                backfaceVisibility: 'hidden',
                transformOrigin: 'left center',
                transform: `rotateY(-90deg) translateX(-${DEPTH / 2}px)`,
              }}
            >
              {[14, 20].map((t) => (
                <i key={t} className="absolute left-0 right-0 block" style={{ top: t, height: 2, background: COVER_GOLD }} />
              ))}
              <i className="absolute left-0 right-0 block" style={{ bottom: 14, height: 2, background: COVER_GOLD }} />
            </span>
            <span className="absolute inset-0 block overflow-hidden">
              <svg viewBox="0 0 74 104" className="absolute inset-0 w-full h-full" focusable="false" preserveAspectRatio="none">
                <g filter={`url(#${COVER_ROUGH_ID})`}>
                  <rect x="0.6" y="0.6" width="72.8" height="102.8" rx="3" fill={color} filter={`url(#${COVER_GRAIN_ID})`} stroke={INK} strokeWidth="1.2" />
                  <rect x="0.6" y="0.6" width="9" height="102.8" clipPath={`url(#${COVER_CLIP_ID})`} style={{ fill: spine }} stroke={INK} strokeWidth="1" />
                  <rect x="15" y="8" width="52" height="88" fill="none" stroke={COVER_GOLD} strokeWidth="1.2" />
                  <rect x="18" y="11" width="46" height="82" fill="none" stroke={COVER_GOLD} strokeWidth="0.5" />
                </g>
              </svg>
              {/* Title, ornament and author sit inside the inner gold frame; the browser wraps the title by words. */}
              <span
                className="absolute flex flex-col items-center text-center"
                style={{ left: 29, right: 16, top: 21, bottom: 17 }}
              >
                <span
                  ref={titleBox}
                  className="flex-1 min-h-0 w-full flex flex-col justify-start overflow-hidden"
                  style={{ color: COVER_TEXT, fontSize: titleFontSize(text.title), lineHeight: 1.2, overflowWrap: 'break-word', hyphens: 'auto' }}
                >
                  <span className="block w-full my-auto">{text.title}</span>
                </span>
                <svg width="24" height="10" viewBox="0 0 24 10" fill="none" stroke={COVER_GOLD} strokeWidth="0.9" className="my-1 shrink-0" focusable="false">
                  {ornament === 'rule' && <path d="M4 3.5h16M8 6.5h8" />}
                  {ornament === 'circle' && <circle cx="12" cy="5" r="4" />}
                  {ornament === 'diamond' && <path d="M12 1l4 4-4 4-4-4z" />}
                </svg>
                <span className="block w-full truncate italic shrink-0" style={{ color: COVER_TEXT, fontSize: 9, lineHeight: 1.2 }}>
                  {text.author}
                </span>
              </span>
            </span>
            <span
              className="absolute block box-border"
              style={{
                top: 3,
                bottom: 3,
                right: 0,
                width: DEPTH,
                border: `1px solid ${INK}`,
                backfaceVisibility: 'hidden',
                transformOrigin: 'right center',
                transform: `rotateY(90deg) translateX(${DEPTH / 2}px)`,
              }}
            >
              <svg width="100%" height="100%" focusable="false" className="block">
                <rect width="100%" height="100%" fill={`url(#${PAGE_LINES_ID})`} />
              </svg>
            </span>
          </span>
        </span>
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
