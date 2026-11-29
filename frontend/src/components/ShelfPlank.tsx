'use client';

import React from 'react';

/** Space in px between the ledge's ends and the first and last thing on it. */
export const LEDGE_PAD = 16;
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
export const ShelfPlank: React.FC<{ slots: PlankSlot[]; shift: number }> = ({ slots, shift }) => {
  const gap = (s: PlankSlot) => (s.kind === 'add' && s !== slots[0] ? ADD_GAP : 0);
  const pad = { paddingLeft: LEDGE_PAD, paddingRight: LEDGE_PAD };
  return (
    <div className="mb-8" style={{ overflowX: 'clip' }}>
      <div
        className="relative z-[1] -mb-[1px] flex items-end pt-4"
        style={{ ...pad, '--echo-shift': `${shift}px` } as React.CSSProperties}
      >
        {slots.map((s, i) => (
          <div
            key={s.key}
            className={`echo-shelf-item relative flex-none ${s.kind === 'book' ? 'echo-shelf-book' : ''} ${s.kind === 'asking' ? 'echo-shelf-asking' : ''}`}
            style={{ width: s.width, marginLeft: gap(s), '--echo-z': i + 1 } as React.CSSProperties}
          >
            <div className="echo-slot" style={{ animationDelay: `${s.delay}ms` }}>
              {s.book}
            </div>
          </div>
        ))}
      </div>
      <div
        aria-hidden="true"
        className="h-3 bg-paper border-t-[1.3px] border-t-ink border-b border-b-hairline"
      />
      <div className="mt-2 flex items-start" style={pad}>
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
