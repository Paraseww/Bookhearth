'use client';

import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { BookMetadata } from '@/lib/types';
import {
  coverText, titleFontSize, displayAuthor, displayTitle, bookSize, COVER_GOLD, COVER_TITLE_BOX,
  TITLE_LINE_HEIGHT, TITLE_MIN_PX, applyRescue, rescueSteps, RIBBON_LEFT, RING_SHARE, RING_TOP, ringDrop, TITLE_GAP_PX,
  LABEL_BG, LABEL_AUTHOR, LABEL_PAD_X, LABEL_PAD_Y,
} from '@/lib/shelf';
import { marbling, MARBLE_VIEW } from '@/lib/marbling';

/** Id of the shared hand-drawn-edge filter rendered once by CoverFilters. */
export const COVER_ROUGH_ID = 'echo-cover-rough';

const INK = '#3A2E24';
export const PAGE_LINES_ID = 'echo-page-lines';

/** Depth of spine and page edges as a share of the book's width. */
const DEPTH_SHARE = 0.155;
/** Title and author sizes are set for the smallest book and grow with it. */
const BASE_W = bookSize(0).w;

/** Hidden SVG defs, rendered once per page: page lines and slightly hand-drawn edges. */
export const CoverFilters: React.FC = () => (
  <svg width="0" height="0" aria-hidden="true" focusable="false" style={{ position: 'absolute' }}>
    <defs>
      <pattern id={PAGE_LINES_ID} width="18" height="3" patternUnits="userSpaceOnUse">
        <rect width="18" height="3" fill="#F3EAD3" />
        <path d="M0 2.5H18" stroke="#CDBB95" strokeWidth="0.8" />
      </pattern>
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
  /** Cover colour and its lettering colour, from `shelfStyles` (the title now sits on the cream label in ink). */
  bg: string;
  text: string;
  /** Book size in px. */
  w: number;
  h: number;
  /** Width of the straight open button: the book's visible part on a packed shelf (the last book: its full width). */
  hitW: number;
  onOpen: () => void;
  onRemove: () => void;
  /** Hover text: where the reader is ("Chapter 2 of 9"). */
  hint?: string;
  /** The progress ring: null for a book not started, else the whole percent read or 'done'. */
  progress?: number | 'done' | null;
}

/** Too big when the title runs past the label's height, or when a word is wider than the label (words never break while there is room to shrink). */
const titleOverflows = (el: HTMLElement) => el.scrollHeight > el.clientHeight || el.scrollWidth > el.clientWidth;
const AUTHOR_LINE_HEIGHT = 1.2;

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
export const BookCover: React.FC<BookCoverProps> = ({ book, bg, w: W, h: H, hitW, onOpen, onRemove, hint, progress = null }) => {
  const title = displayTitle(book.title);
  const text = coverText(title, displayAuthor(book.author));
  const spine = `color-mix(in srgb, ${bg} 75%, black)`;
  // Rescue steps taken for this title when it still overflowed at the floor (reset when the title changes).
  const [rescued, setRescued] = useState({ key: text.title, n: 0 });
  const rescueN = rescued.key === text.title ? rescued.n : 0;
  const { minPx, breakWords } = applyRescue(rescueN);
  const stepCount = rescueSteps().length;
  const box = COVER_TITLE_BOX;
  const titleBox = useRef<HTMLSpanElement>(null);
  const scale = W / BASE_W;
  const DEPTH = Math.round(W * DEPTH_SHARE);
  const band = (px: number) => Math.round(px * scale);
  const startPx = Math.round(titleFontSize(text.title) * scale * 2) / 2;
  const authorPx = Math.round(9 * scale * 2) / 2;
  const lines = useMemo(() => marbling(book.id, bg), [book.id, bg]);

  // Shrink the title until all of it fits the label with whole words. Never below 7px, unless it still overflows there:
  // then the floor drops to 5.5px, then 4.5px, and only then may a too-wide word break (one re-fit per step).
  useShrinkToFit(titleBox, `${text.title}|${rescueN}`, startPx, titleOverflows, minPx, () =>
    setRescued((r) => {
      const n = r.key === text.title ? r.n : 0;
      return n === rescueN && n < stepCount ? { key: text.title, n: n + 1 } : r;
    }));

  return (
    <div className="relative group" style={{ width: hitW, height: H }}>
      <button
        type="button"
        onClick={onOpen}
        data-echo-open={book.id}
        aria-label={`Open ${title}${progress === null ? '' : progress === 'done' ? ', finished' : `, ${progress}% read`}`}
        title={hint ? `${title} · ${hint}` : title}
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
              <i key={t} className="absolute left-0 right-0 block" style={{ top: band(t), height: 2, background: COVER_GOLD }} />
            ))}
            <i className="absolute left-0 right-0 block" style={{ bottom: band(14), height: 2, background: COVER_GOLD }} />
          </span>
          <span className="absolute inset-0 block overflow-hidden">
            <svg viewBox="0 0 74 104" className="absolute inset-0 w-full h-full" focusable="false" preserveAspectRatio="none">
              <g filter={`url(#${COVER_ROUGH_ID})`}>
                <rect x="0.6" y="0.6" width="72.8" height="102.8" rx="3" fill={bg} stroke={INK} strokeWidth="1.2" />
              </g>
            </svg>
            {/* Soft marbled paper in the book's own tones (user's pick C1); strokes keep their width however the face stretches. */}
            <svg viewBox={`0 0 ${MARBLE_VIEW.w} ${MARBLE_VIEW.h}`} preserveAspectRatio="none" className="absolute inset-0 w-full h-full" focusable="false">
              {lines.map((l, i) => (
                <path key={i} d={l.d} fill="none" stroke={l.color} strokeOpacity={l.opacity} strokeWidth={2.4 * scale} strokeLinecap="round" vectorEffect="non-scaling-stroke" />
              ))}
            </svg>
            {/* The cream label in the middle; on a started book its region starts under the progress ring. */}
            <span
              className="absolute flex flex-col justify-center"
              style={{
                left: pct(box.left),
                right: pct(box.right),
                top: progress === null ? pct(box.top) : `calc(${pct(box.top)} + ${ringDrop(W, H)}px)`,
                bottom: pct(box.bottom),
              }}
            >
              <span
                className="flex flex-col text-left box-border"
                style={{
                  maxHeight: '100%',
                  background: LABEL_BG,
                  border: `1px solid ${INK}`,
                  padding: `${LABEL_PAD_Y * W - 1}px ${LABEL_PAD_X * W - 1}px`,
                }}
              >
                <span
                  ref={titleBox}
                  className="min-h-0 w-full overflow-hidden font-cover font-light"
                  style={{ flex: '0 1 auto', color: INK, fontSize: startPx, lineHeight: TITLE_LINE_HEIGHT, overflowWrap: breakWords ? 'break-word' : 'normal' }}
                >
                  <span className="block w-full">{text.title}</span>
                </span>
                <span
                  className="block w-full truncate shrink-0 font-cover font-light italic"
                  style={{ marginTop: TITLE_GAP_PX, color: LABEL_AUTHOR, fontSize: authorPx, lineHeight: AUTHOR_LINE_HEIGHT, letterSpacing: '0.02em' }}
                >
                  {text.author}
                </span>
              </span>
            </span>
            {progress !== null && <ProgressRing w={W} h={H} bg={bg} progress={progress} />}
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

/**
 * How far the reader is, on the cover's top-left (the part the next book never covers): a ring that fills in cream as
 * they read, the number big and bold in cream on the cover's colour inside it; a finished book shows a tick.
 */
const ProgressRing: React.FC<{ w: number; h: number; bg: string; progress: number | 'done' }> = ({ w, h, bg, progress }) => {
  const size = Math.round(w * RING_SHARE);
  const stroke = Math.max(3, Math.round(size * 0.09));
  const r = (size - stroke) / 2;
  const around = 2 * Math.PI * r;
  const share = progress === 'done' ? 1 : progress / 100;
  const cream = '#F1E6CC';
  return (
    <svg
      className="absolute"
      style={{ left: Math.round(w * RIBBON_LEFT), top: Math.round(h * RING_TOP) }}
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      focusable="false"
    >
      <circle cx={size / 2} cy={size / 2} r={r} fill={bg} stroke={cream} strokeOpacity="0.28" strokeWidth={stroke} />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke={cream}
        strokeWidth={stroke}
        strokeLinecap="round"
        strokeDasharray={`${around * share} ${around}`}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
      />
      <text
        x="50%"
        y="50%"
        dominantBaseline="central"
        textAnchor="middle"
        fill="#FFF8E8"
        style={{ font: `700 ${Math.round(size * (progress === 'done' ? 0.42 : 0.32))}px Georgia, serif` }}
      >
        {progress === 'done' ? '✓' : progress}
        {progress !== 'done' && (
          <tspan style={{ fontSize: Math.round(size * 0.19) }}>%</tspan>
        )}
      </text>
    </svg>
  );
};

/** A shelf note under the ledge ("45% read" or "New"), left-aligned to its book; screen readers hear which book it belongs to (`title` is the display title). */
export const BookNote: React.FC<{ title?: string; note: string }> = ({ title, note }) => (
  <p className="text-[11px] italic leading-snug text-muted font-serif text-left">
    {title && <span className="sr-only">{title}: </span>}
    {note}
  </p>
);
