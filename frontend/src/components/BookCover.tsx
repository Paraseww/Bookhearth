'use client';

import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { BookMetadata } from '@/lib/types';
import {
  coverText, coverOrnament, titleFontSize, displayAuthor, displayTitle, bookSize, COVER_TITLE_BOXES, LABEL_PAPER, LABEL_INK,
  HALF_LEATHER_AUTHOR_LINES,
  TITLE_LINE_HEIGHT, TITLE_MIN_PX, applyRescue, rescueSteps,
} from '@/lib/shelf';
import type { CoverDesign } from '@/lib/shelf';

/** Id of the shared texture filters rendered once by CoverFilters. */
export const COVER_GRAIN_ID = 'echo-cover-grain';
export const COVER_ROUGH_ID = 'echo-cover-rough';

const INK = '#3A2E24';
/** Sand base of the half-leather design's marbled paper. */
const MARBLE = '#C7A46A';
/** Where the marbled paper starts, in the cover face's 74-unit-wide drawing: the right 42% of the face. */
const MARBLE_X = 74 * 0.58;
/** Six wavy marbling strokes across the paper part. */
const MARBLE_WAVES = [12, 29, 46, 63, 80, 97]
  .map((y, i) => `M${MARBLE_X} ${y} C${MARBLE_X + 6} ${y - 5 + i % 2 * 2} ${MARBLE_X + 16} ${y + 7} 74 ${y - 1}`)
  .join(' ');
export const COVER_CLIP_ID = 'echo-cover-clip';
export const PAGE_LINES_ID = 'echo-page-lines';

/** Depth of spine and page edges as a share of the book's width. */
const DEPTH_SHARE = 0.155;
/** Title and author sizes are set for the smallest book and grow with it. */
const BASE_W = bookSize(0).w;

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

/**
 * Sets the largest font size (0.5px grid, from `startPx` down to `minPx`) at which `overflows` is false, by a short
 * binary search; re-fits on resize and once fonts are ready. If the text still overflows at `minPx`, `onStuck` is called
 * (the caller changes something, which re-runs the fit once).
 */
function useShrinkToFit(
  ref: React.RefObject<HTMLElement | null>,
  text: string,
  startPx: number,
  overflows: (el: HTMLElement) => boolean,
  minPx = TITLE_MIN_PX,
  onStuck?: () => void,
) {
  const check = useRef(overflows);
  check.current = overflows;
  const stuck = useRef(onStuck);
  stuck.current = onStuck;
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const fit = () => {
      const set = (i: number) => {
        el.style.fontSize = `${minPx + i * 0.5}px`;
        return check.current(el);
      };
      const top = Math.max(0, Math.round((startPx - minPx) * 2));
      let lo = 0;
      let hi = top;
      if (set(hi) && hi > 0) {
        // The largest size that fits is in [lo, hi); the floor itself is the answer if even it overflows.
        if (set(lo)) {
          stuck.current?.();
          return;
        }
        while (hi - lo > 1) {
          const mid = (lo + hi) >> 1;
          if (set(mid)) hi = mid;
          else lo = mid;
        }
        set(lo);
      } else if (hi === 0 && check.current(el)) {
        stuck.current?.();
      }
    };
    // A web font that arrives late can be wider; measure again once fonts are ready.
    let cancelled = false;
    document.fonts?.ready.then(() => {
      if (!cancelled) fit();
    });
    // Observing a sized element reports it once at once, which is the first fit; without ResizeObserver fit directly.
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(fit);
    if (ro) ro.observe(el);
    else fit();
    return () => {
      cancelled = true;
      ro?.disconnect();
    };
  }, [ref, text, startPx, minPx]);
}

/** The "⋯" button and its one-item "Remove" menu; closes on outside click or Escape. */
const RemoveMenu: React.FC<{ bookId: string; title: string; onRemove: () => void; className: string }> = ({ bookId, title, onRemove, className }) => {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={ref} className={`absolute z-10 ${className}`}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        data-echo-more={bookId}
        aria-expanded={open}
        aria-label={`More for ${title}`}
        className={`w-6 h-6 rounded-full border border-hairline bg-paper text-ink text-sm leading-none flex items-center justify-center group-hover:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100 ${open ? 'opacity-100' : 'opacity-0'}`}
      >
        ⋯
      </button>
      {open && (
        <div className="absolute top-7 left-0 rounded border border-hairline bg-paper py-1 min-w-[96px]">
          <button
            type="button"
            onClick={() => {
              setOpen(false);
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

interface BookCoverProps {
  book: BookMetadata;
  /** Cover colour, its text colour (also frame, ornament and band lines) and the cover design, from `shelfStyles`. */
  bg: string;
  text: string;
  design: CoverDesign;
  /** Book size in px. */
  w: number;
  h: number;
  /** Width of the straight open button: the book's visible part on a packed shelf (the last book: its full width). */
  hitW: number;
  onOpen: () => void;
  onRemove: () => void;
}

const titleOverflows = (el: HTMLElement) => el.scrollHeight > el.clientHeight;
const AUTHOR_LINE_HEIGHT = 1.2;
/** More than HALF_LEATHER_AUTHOR_LINES lines at the element's current size. */
const authorOverflows = (el: HTMLElement) =>
  el.scrollHeight > parseFloat(el.style.fontSize) * AUTHOR_LINE_HEIGHT * HALF_LEATHER_AUTHOR_LINES + 0.5;

/** Asks before a book is removed; it lies flat over the book's place (same size, above its neighbours) until answered. */
export const RemoveConfirm: React.FC<{
  book: BookMetadata;
  w: number;
  h: number;
  deleting: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}> = ({ book, w, h, deleting, onCancel, onConfirm }) => (
  <div
    role="alertdialog"
    onKeyDown={(e) => {
      if (e.key === 'Escape' && !deleting) {
        e.stopPropagation();
        onCancel();
      }
    }}
    aria-label={`Remove ${displayTitle(book.title)}?`}
    className="rounded-[2px] border border-hairline bg-paper p-2 flex flex-col items-center justify-center gap-2 text-center font-serif text-ink"
    style={{ width: w, height: h }}
  >
    <p className="text-xs font-semibold">Remove this book?</p>
    <p className="text-[10px] text-muted leading-snug">The book file, its chapter text and its audio will be deleted.</p>
    <div className="flex gap-1.5 justify-center">
      <button
        type="button"
        onClick={onCancel}
        disabled={deleting}
        autoFocus
        className="px-2 py-1 text-[11px] border border-line rounded-sm text-ink disabled:opacity-40"
      >
        Cancel
      </button>
      <button
        type="button"
        onClick={onConfirm}
        disabled={deleting}
        className="px-2 py-1 text-[11px] rounded-sm bg-ink text-paper disabled:opacity-60"
      >
        {deleting ? 'Removing…' : 'Remove'}
      </button>
    </div>
  </div>
);

const pct = (f: number) => `${f * 100}%`;

/**
 * A standing 3D book, turned to show its spine; on a packed shelf the next book overlaps its right part.
 * The open button is a straight, invisible box over the book's visible part (`hitW` wide); the drawn book takes no clicks.
 */
export const BookCover: React.FC<BookCoverProps> = ({ book, bg, text: ink, design: styleDesign, w: W, h: H, hitW, onOpen, onRemove }) => {
  const title = displayTitle(book.title);
  const text = coverText(title, displayAuthor(book.author));
  const ornament = coverOrnament(book.book_id);
  const spine = `color-mix(in srgb, ${bg} 75%, black)`;
  // Rescue steps taken for this title and design when it still overflowed at the floor (reset when either changes).
  const rescueKey = `${styleDesign}:${text.title}`;
  const [rescued, setRescued] = useState({ key: rescueKey, n: 0 });
  const rescueN = rescued.key === rescueKey ? rescued.n : 0;
  const { design, ornament: showOrn, minPx } = applyRescue(styleDesign, text.title, rescueN);
  const stepCount = rescueSteps(styleDesign, text.title).length;
  const box = COVER_TITLE_BOXES[design];
  const padX = W * box.padX;
  const titleBox = useRef<HTMLSpanElement>(null);
  const scale = W / BASE_W;
  const DEPTH = Math.round(W * DEPTH_SHARE);
  const band = (px: number) => Math.round(px * scale);
  const startPx = Math.round(titleFontSize(text.title) * scale * 2) / 2;

  // Shrink the title until all of it fits the box. Never below 7px, unless it still overflows there: then the ornament
  // goes, a half-leather/label/band book takes the frame's box, and last the floor drops to 5.5px (one step per re-fit).
  useShrinkToFit(titleBox, `${text.title}|${rescueN}`, startPx, titleOverflows, minPx, () =>
    setRescued((r) => {
      const n = r.key === rescueKey ? r.n : 0;
      return n === rescueN && n < stepCount ? { key: rescueKey, n: n + 1 } : r;
    }));
  // Half-leather authors wrap to at most 2 lines and shrink (never below 7px) instead of ending in "…".
  const authorBox = useRef<HTMLSpanElement>(null);
  const authorPx = Math.round(9 * scale * 2) / 2;
  useShrinkToFit(authorBox, design === 'halfLeather' ? text.author : '', authorPx, authorOverflows);

  return (
    <div className="relative group" style={{ width: hitW, height: H }}>
      <button
        type="button"
        onClick={onOpen}
        data-echo-open={book.id}
        aria-label={`Open ${title}`}
        className="echo-book-hit absolute inset-0 block outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
      />
      <span
        aria-hidden="true"
        className="echo-book-stage pointer-events-none block absolute left-0 top-0 font-serif"
        style={{ width: W, height: H, perspective: 900 }}
      >
        {/* Flat contact shadow on the plank: one ellipse, no blur. Not turned with the book. */}
        <svg className="absolute left-0 -bottom-1 pointer-events-none" width={W} height="8" viewBox="0 0 112 8" preserveAspectRatio="none" focusable="false">
          <ellipse cx="58" cy="4" rx="46" ry="3.2" style={{ fill: 'color-mix(in srgb, black 22%, transparent)' }} />
        </svg>
        <span
          className="echo-book block relative"
          style={{ width: W, height: H, transformStyle: 'preserve-3d' }}
        >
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
              <i key={t} className="absolute left-0 right-0 block" style={{ top: band(t), height: 2, background: ink }} />
            ))}
            <i className="absolute left-0 right-0 block" style={{ bottom: band(14), height: 2, background: ink }} />
          </span>
          <span className="absolute inset-0 block overflow-hidden">
            <svg viewBox="0 0 74 104" className="absolute inset-0 w-full h-full" focusable="false" preserveAspectRatio="none">
              <g filter={`url(#${COVER_ROUGH_ID})`}>
                <rect x="0.6" y="0.6" width="72.8" height="102.8" rx="3" fill={bg} filter={`url(#${COVER_GRAIN_ID})`} stroke={INK} strokeWidth="1.2" />
                {design === 'halfLeather' && (
                  <g clipPath={`url(#${COVER_CLIP_ID})`}>
                    <rect x={MARBLE_X} y="0" width={74 - MARBLE_X} height="104" fill={MARBLE} filter={`url(#${COVER_GRAIN_ID})`} />
                    <path d={MARBLE_WAVES} fill="none" stroke={bg} strokeWidth="1.4" opacity="0.7" />
                    <path d={`M${MARBLE_X} 0V104`} stroke={INK} strokeWidth="1.2" />
                  </g>
                )}
                <rect x="0.6" y="0.6" width="9" height="102.8" clipPath={`url(#${COVER_CLIP_ID})`} style={{ fill: spine }} stroke={INK} strokeWidth="1" />
                {design === 'frame' && (
                  <>
                    <rect x="15" y="8" width="52" height="88" fill="none" stroke={ink} strokeWidth="1.2" />
                    <rect x="18" y="11" width="46" height="82" fill="none" stroke={ink} strokeWidth="0.5" />
                  </>
                )}
                {/* Four L-shaped corner pieces where the frame's corners would be; arms of 8 units (about 12px). */}
                {design === 'corners' && (
                  <path d="M15 16V8H23M59 8H67V16M15 88V96H23M59 96H67V88" fill="none" stroke={ink} strokeWidth="1.2" />
                )}
              </g>
            </svg>
            {/* Title, ornament and author sit in the design's title area; the browser wraps the title by words. */}
            <span
              className="absolute flex flex-col items-center text-center"
              style={{ left: pct(box.left), right: pct(box.right), top: pct(box.top), bottom: pct(box.bottom) }}
            >
              <span
                ref={titleBox}
                className="flex-1 min-h-0 w-full flex flex-col justify-start overflow-hidden"
                style={{ color: ink, fontSize: startPx, lineHeight: TITLE_LINE_HEIGHT, overflowWrap: 'break-word', hyphens: 'auto' }}
              >
                {design === 'label' ? (
                  // A paper label that grows with the title, up to the whole title area (1px border + 4px padding = padY).
                  <span
                    className="block w-fit max-w-full mx-auto my-auto"
                    style={{ background: LABEL_PAPER, color: LABEL_INK, border: `1px solid ${INK}`, padding: `${box.padY - 1}px ${padX - 1}px` }}
                  >
                    {text.title}
                  </span>
                ) : design === 'band' ? (
                  // Two lines across the cover with the title between them (1px line + 4px gap = padY).
                  <span
                    className="block w-full my-auto"
                    style={{ borderTop: `1px solid ${ink}`, borderBottom: `1px solid ${ink}`, padding: `${box.padY - 1}px ${padX}px` }}
                  >
                    {text.title}
                  </span>
                ) : (
                  <span className="block w-full my-auto">{text.title}</span>
                )}
              </span>
              {showOrn && (
                <svg width="24" height="10" viewBox="0 0 24 10" fill="none" stroke={ink} strokeWidth="0.9" className="my-1 shrink-0" focusable="false">
                  {ornament === 'rule' && <path d="M4 3.5h16M8 6.5h8" />}
                  {ornament === 'circle' && <circle cx="12" cy="5" r="4" />}
                  {ornament === 'diamond' && <path d="M12 1l4 4-4 4-4-4z" />}
                </svg>
              )}
              {design === 'halfLeather' ? (
                <span ref={authorBox} className="block w-full italic shrink-0" style={{ color: ink, fontSize: authorPx, lineHeight: AUTHOR_LINE_HEIGHT, overflowWrap: 'break-word' }}>
                  {text.author}
                </span>
              ) : (
                <span className="block w-full truncate italic shrink-0" style={{ color: ink, fontSize: authorPx, lineHeight: AUTHOR_LINE_HEIGHT }}>
                  {text.author}
                </span>
              )}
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
      {/* Top-left of the visible part, so the next book never covers it. */}
      <RemoveMenu bookId={book.id} title={title} onRemove={onRemove} className="-top-2 left-1" />
    </div>
  );
};

/** A shelf note under the ledge ("Chapter 2 of 9" or "New"), left-aligned to its book; screen readers hear which book it belongs to (`title` is the display title). */
export const BookNote: React.FC<{ title?: string; note: string }> = ({ title, note }) => (
  <p className="text-[11px] italic leading-snug text-muted font-serif text-left">
    {title && <span className="sr-only">{title}: </span>}
    {note}
  </p>
);
