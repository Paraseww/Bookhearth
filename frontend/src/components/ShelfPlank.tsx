'use client';

import React from 'react';
import { rowLength } from '@/lib/shelf';

/** Room in px left of the ledge where a hovered first book (and its "⋯" button) may show. */
const HOVER_ROOM = 40;
/** Space in px between the last book and the "+" spot, which is never overlapped. */
export const ADD_GAP = 14;

export interface PlankSlot {
  key: string;
  /** What stands on the ledge. */
  book: React.ReactNode;
  /** Small text under the ledge, below its book. */
  note: React.ReactNode;
  /** Entrance delay in ms. */
  delay: number;
  /** Footprint width in px: a packed book's step, or the full width for the last book and the "+" spot. */
  width: number;
  /** A book lifts and turns on hover; the "+" spot just moves aside. */
  kind: 'book' | 'asking' | 'add';
}

/**
 * A row of packed books on a quiet paper ledge, their notes under it.
 * Each book's footprint is `width` wide and its drawing spills right under the next book, which paints on top
 * (z-index grows left to right). The ledge is a 12px paper strip with a 1.3px ink line on top (the books stand on it)
 * and a 1px hairline under that line. It uses the theme variables, so it follows Cream, Sepia and Night.
 */
export const ShelfPlank: React.FC<{ slots: PlankSlot[]; shift: number; inset: number; full: boolean }> = ({ slots, shift, inset, full }) => {
  const gap = (s: PlankSlot) => (s.kind === 'add' && s !== slots[0] ? ADD_GAP : 0);
  // A turned book's spine shows `inset` px inside its box: the first one is pulled left by that much, so its spine
  // starts where the ledge starts. The flat "+" spot needs no pull.
  const pull = (s: PlankSlot) => (s === slots[0] && s.kind !== 'add' ? -inset : gap(s));
  // A full ledge runs the whole width; one that is not full ends where its last item ends and grows as books arrive
  // (while a book is hovered it stretches with the books sliding aside, see .echo-ledge in globals.css).
  const length = full ? null : rowLength(slots.map((s) => ({ width: s.width, book: s.kind !== 'add' })), inset, ADD_GAP);
  return (
    // Clipped on the sides; the clip starts HOVER_ROOM px left of the ledge (negative margin, same padding) so the
    // first book can turn out past the ledge's start on hover, and reaches `shift` px past its right end, where the
    // books after a hovered one slide. A full row's last book ends at the ledge's end (user, 2026-12-21).
    <div
      className="echo-plank mb-8"
      style={{
        overflowX: 'clip', marginLeft: -HOVER_ROOM, paddingLeft: HOVER_ROOM, marginRight: -(shift + 2), paddingRight: shift + 2,
        '--echo-shift': `${shift}px`,
        ...(length === null ? {} : { '--echo-row': `${length}px` }),
      } as React.CSSProperties}
    >
      <div
        className="relative z-[1] -mb-[1px] flex items-end pt-4"
      >
        {slots.map((s, i) => (
          <div
            key={s.key}
            className={`echo-shelf-item relative flex-none ${s.kind === 'book' ? 'echo-shelf-book' : ''} ${s.kind === 'asking' ? 'echo-shelf-asking' : ''}`}
            style={{ width: s.width, marginLeft: pull(s), '--echo-z': i + 1 } as React.CSSProperties}
          >
            <div className="echo-slot" style={{ animationDelay: `${s.delay}ms` }}>
              {s.book}
            </div>
          </div>
        ))}
      </div>
      <div
        aria-hidden="true"
        className={`h-3 bg-paper border-t-[1.3px] border-t-ink border-b border-b-hairline ${length === null ? '' : 'echo-ledge'}`}
      />
      <div className="mt-2 flex items-start">
        {slots.map((s) => (
          <div
            key={s.key}
            className="echo-slot flex-none pr-1.5"
            style={{ width: s.width, marginLeft: gap(s), animationDelay: `${s.delay}ms` }}
          >
            {s.note}
          </div>
        ))}
      </div>
    </div>
  );
};
