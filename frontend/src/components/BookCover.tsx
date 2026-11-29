'use client';

import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { BookMetadata } from '@/lib/types';
import {
  coverText, coverOrnament, titleFontSize, showOrnament, lyingSpine, COVER_TEXT, COVER_GOLD, COVER_TITLE_BOX,
  TITLE_LINE_HEIGHT, TITLE_MIN_PX, LYING_PAGES, SPINE_TITLE_INSET, SPINE_BORDER, STACK_OFFSETS, type BookPose,
} from '@/lib/shelf';

/** Id of the shared texture filters rendered once by CoverFilters. */
export const COVER_GRAIN_ID = 'echo-cover-grain';
export const COVER_ROUGH_ID = 'echo-cover-rough';

const INK = '#3A2E24';
export const COVER_CLIP_ID = 'echo-cover-clip';
export const PAGE_LINES_ID = 'echo-page-lines';

/** Depth of spine and page edges in CSS px. Width and height come from each book's pose. */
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

/**
 * Shrinks an element's font step by step (0.5px) until `overflows` is false or `minPx` is reached; re-fits on resize and
 * once fonts are ready. With `modes`, each mode (e.g. one line, then two lines) gets its own shrink run, in order, until one fits.
 */
function useShrinkToFit(
  ref: React.RefObject<HTMLElement | null>,
  text: string,
  startPx: number,
  overflows: (el: HTMLElement) => boolean,
  minPx = TITLE_MIN_PX,
  modes?: ((el: HTMLElement) => void)[],
) {
  const check = useRef(overflows);
  check.current = overflows;
  const steps = useRef(modes);
  steps.current = modes;
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const fit = () => {
      for (const mode of steps.current ?? [() => {}]) {
        mode(el);
        let size = startPx;
        el.style.fontSize = `${size}px`;
        while (check.current(el) && size > minPx) {
          size -= 0.5;
          el.style.fontSize = `${size}px`;
        }
        if (!check.current(el)) return;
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
  }, [ref, text, startPx, minPx]);
}

/** The "⋯" button and its one-item "Remove" menu; closes on outside click or Escape. */
const RemoveMenu: React.FC<{ title: string; onRemove: () => void; className: string }> = ({ title, onRemove, className }) => {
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
        aria-expanded={open}
        aria-label={`More for ${title}`}
        className={`w-6 h-6 rounded-full border border-hairline bg-paper text-ink text-sm leading-none flex items-center justify-center group-hover:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100 ${open ? 'opacity-100' : 'opacity-0'}`}
      >
        ⋯
      </button>
      {open && (
        <div className="absolute top-7 right-0 rounded border border-hairline bg-paper py-1 min-w-[96px]">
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
  color: string;
  pose: BookPose;
  /** Effective lean in deg (0 unless it rests on a standing neighbour). */
  lean: number;
  onOpen: () => void;
  onRemove: () => void;
}

const titleOverflows = (el: HTMLElement) => el.scrollHeight > el.clientHeight;

/** Asks before a book is removed; a compact one sits in a stack row so the other books stay visible. */
export const RemoveConfirm: React.FC<{
  book: BookMetadata;
  deleting: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  compact?: boolean;
}> = ({ book, deleting, onCancel, onConfirm, compact }) => {
  const buttons = (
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
  );
  if (compact) {
    return (
      <div
        role="alertdialog"
        aria-label={`Remove ${book.title}?`}
        className="w-full rounded-[2px] border border-hairline bg-paper p-1.5 flex flex-col gap-1 text-center font-serif text-ink"
      >
        <p className="text-[10px] leading-snug">
          Remove <em>{book.title}</em>? Its PDF, text and audio will be deleted.
        </p>
        {buttons}
      </div>
    );
  }
  return (
    <div
      role="alertdialog"
      aria-label={`Remove ${book.title}?`}
      className="mx-auto w-[106px] h-[152px] rounded-[2px] border border-hairline bg-paper p-2 flex flex-col items-center justify-center gap-2 text-center font-serif text-ink"
    >
      <p className="text-xs font-semibold">Remove this book?</p>
      <p className="text-[10px] text-muted leading-snug">The PDF, its chapter text and its audio will be deleted.</p>
      {buttons}
    </div>
  );
};

const pct = (f: number) => `${f * 100}%`;

/**
 * A standing 3D book: turned to show its spine, at its own size, maybe leaning on its left neighbour.
 * The open button is a straight, invisible box at the book's footprint; the drawn (maybe leaning) book takes no clicks,
 * so a lean never covers the neighbour's "⋯".
 */
export const BookCover: React.FC<BookCoverProps> = ({ book, color, pose, lean, onOpen, onRemove }) => {
  const text = coverText(book.title, book.author || 'Author unknown');
  const ornament = coverOrnament(book.book_id);
  const spine = `color-mix(in srgb, ${color} 70%, #000)`;
  const titleBox = useRef<HTMLSpanElement>(null);
  const { width: W, height: H } = pose;

  // Shrink the title until all of it fits the box (never below 7px).
  useShrinkToFit(titleBox, text.title, titleFontSize(text.title), titleOverflows);

  return (
    <div className="relative group mx-auto" style={{ width: W, height: H }}>
      <button
        type="button"
        onClick={onOpen}
        aria-label={`Open ${book.title}`}
        className="echo-book-hit absolute inset-0 block outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
      />
      <span
        aria-hidden="true"
        className="echo-book-lean pointer-events-none block relative font-serif"
        style={{ width: W, height: H, perspective: 900, '--lean': `${lean}deg` } as React.CSSProperties}
      >
        {/* Flat contact shadow on the plank: one ellipse, no blur. Not turned with the book. */}
        <svg className="absolute left-0 -bottom-1 pointer-events-none" width={W} height="8" viewBox="0 0 112 8" preserveAspectRatio="none" focusable="false">
          <ellipse cx="58" cy="4" rx="46" ry="3.2" style={{ fill: 'color-mix(in srgb, var(--ink) 18%, transparent)' }} />
        </svg>
        <span
          className="echo-book block relative"
          style={{ width: W, height: H, transformStyle: 'preserve-3d', '--turn': `${pose.turn}deg` } as React.CSSProperties}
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
              style={{ left: pct(COVER_TITLE_BOX.left), right: pct(COVER_TITLE_BOX.right), top: pct(COVER_TITLE_BOX.top), bottom: pct(COVER_TITLE_BOX.bottom) }}
            >
              <span
                ref={titleBox}
                className="flex-1 min-h-0 w-full flex flex-col justify-start overflow-hidden"
                style={{ color: COVER_TEXT, fontSize: titleFontSize(text.title), lineHeight: TITLE_LINE_HEIGHT, overflowWrap: 'break-word', hyphens: 'auto' }}
              >
                <span className="block w-full my-auto">{text.title}</span>
              </span>
              {showOrnament(text.title) && (
                <svg width="24" height="10" viewBox="0 0 24 10" fill="none" stroke={COVER_GOLD} strokeWidth="0.9" className="my-1 shrink-0" focusable="false">
                  {ornament === 'rule' && <path d="M4 3.5h16M8 6.5h8" />}
                  {ornament === 'circle' && <circle cx="12" cy="5" r="4" />}
                  {ornament === 'diamond' && <path d="M12 1l4 4-4 4-4-4z" />}
                </svg>
              )}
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
      <RemoveMenu title={book.title} onRemove={onRemove} className="-top-2 -right-2" />
    </div>
  );
};

const spineOverflows = (el: HTMLElement) => el.scrollWidth > el.clientWidth || el.scrollHeight > el.clientHeight;
/** Spine titles try one line first; only a spine squeezed by a narrow screen falls back to two lines. */
const SPINE_MODES = [
  (el: HTMLElement) => { el.style.whiteSpace = 'nowrap'; },
  (el: HTMLElement) => { el.style.whiteSpace = 'normal'; },
];

interface LyingBookProps {
  book: BookMetadata;
  color: string;
  pose: BookPose;
  offset: number;
  onOpen: () => void;
  onRemove: () => void;
}

/** One book lying flat: its spine faces us, title along it, gold bands near the ends, page edges at the right. */
const LyingBook: React.FC<LyingBookProps> = ({ book, color, pose, offset, onOpen, onRemove }) => {
  const { length, thickness: thick } = lyingSpine(pose);
  const start = Math.min(10.5, Math.floor(thick * 0.45 * 2) / 2);
  const titleBox = useRef<HTMLSpanElement>(null);
  useShrinkToFit(titleBox, book.title, start, spineOverflows, TITLE_MIN_PX, SPINE_MODES);

  return (
    <div className="relative group" style={{ width: length, maxWidth: `calc(100% - ${offset}px)`, marginLeft: offset }}>
      <button
        type="button"
        onClick={onOpen}
        aria-label={`Open ${book.title}`}
        className="echo-lie-btn block relative w-full font-serif outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        style={{ height: thick }}
      >
        <span aria-hidden="true" className="absolute inset-0 block">
          <span
            className="absolute top-0 bottom-0 left-0 block box-border overflow-hidden rounded-[2px]"
            style={{ right: LYING_PAGES - 1, border: `${SPINE_BORDER}px solid ${INK}` }}
          >
            <svg width="100%" height="100%" className="absolute inset-0 block" focusable="false">
              <rect width="100%" height="100%" fill={color} filter={`url(#${COVER_GRAIN_ID})`} />
            </svg>
            <i className="absolute top-0 bottom-0 block" style={{ left: 7, width: 2, background: COVER_GOLD }} />
            <i className="absolute top-0 bottom-0 block" style={{ right: 7, width: 2, background: COVER_GOLD }} />
            <span
              ref={titleBox}
              className="absolute top-0 bottom-0 flex items-center justify-center text-center overflow-hidden"
              style={{
                left: SPINE_TITLE_INSET,
                right: SPINE_TITLE_INSET,
                color: COVER_TEXT,
                fontSize: start,
                lineHeight: 1,
                whiteSpace: 'nowrap',
                overflowWrap: 'break-word',
              }}
            >
              {book.title}
            </span>
          </span>
          <span className="absolute right-0 block box-border" style={{ top: 2, bottom: 2, width: LYING_PAGES, border: `1px solid ${INK}` }}>
            <svg width="100%" height="100%" focusable="false" className="block">
              <rect width="100%" height="100%" fill={`url(#${PAGE_LINES_ID})`} />
            </svg>
          </span>
        </span>
      </button>
      <RemoveMenu title={book.title} onRemove={onRemove} className="top-1/2 -translate-y-1/2 -right-3" />
    </div>
  );
};

export interface StackEntry {
  book: BookMetadata;
  note: string;
  color: string;
  pose: BookPose;
}

/** Up to three books lying on top of each other; each one opens and removes on its own, and asks in its own row. */
export const LyingStack: React.FC<{
  entries: StackEntry[];
  onOpen: (book: BookMetadata) => void;
  onRemove: (book: BookMetadata) => void;
  /** The book whose "Remove?" question shows, and the one being removed. */
  confirmId: string | null;
  deletingId: string | null;
  onCancelRemove: () => void;
  onConfirmRemove: (book: BookMetadata) => void;
}> = ({ entries, onOpen, onRemove, confirmId, deletingId, onCancelRemove, onConfirmRemove }) => (
  <div className="mx-auto w-max max-w-full">
    <div className="flex flex-col gap-0.5">
      {entries.map((e, i) =>
        e.book.id === confirmId || e.book.id === deletingId ? (
          <div key={e.book.id} style={{ width: lyingSpine(e.pose).length, maxWidth: '100%' }}>
            <RemoveConfirm
              compact
              book={e.book}
              deleting={e.book.id === deletingId}
              onCancel={onCancelRemove}
              onConfirm={() => onConfirmRemove(e.book)}
            />
          </div>
        ) : (
          <LyingBook
            key={e.book.id}
            book={e.book}
            color={e.color}
            pose={e.pose}
            offset={STACK_OFFSETS[i % STACK_OFFSETS.length]}
            onOpen={() => onOpen(e.book)}
            onRemove={() => onRemove(e.book)}
          />
        ),
      )}
    </div>
  </div>
);

/** A shelf note under the plank ("Chapter 2 of 9" or "New"); screen readers hear which book it belongs to. */
export const BookNote: React.FC<{ title?: string; note: string }> = ({ title, note }) => (
  <p className="text-[11px] text-muted font-serif text-center">
    {title && <span className="sr-only">{title}: </span>}
    {note}
  </p>
);

/** The notes of a stack, one line per book, each marked with its cover colour. */
export const StackNotes: React.FC<{ entries: StackEntry[] }> = ({ entries }) => (
  <ul className="space-y-0.5 text-[11px] text-muted font-serif">
    {entries.map((e) => (
      <li key={e.book.id} className="flex items-center justify-center gap-1.5">
        <span aria-hidden="true" className="inline-block w-2 h-2 border border-ink shrink-0" style={{ background: e.color }} />
        <span className="sr-only">{e.book.title}: </span>
        {e.note}
      </li>
    ))}
  </ul>
);
