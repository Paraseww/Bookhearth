'use client';

import React from 'react';

export interface PlankSlot {
  key: string;
  /** What stands on the ledge. */
  book: React.ReactNode;
  /** Small text under the ledge, below its book. */
  note: React.ReactNode;
  /** Entrance delay in ms. */
  delay: number;
}

/**
 * A row of standing books on a quiet paper ledge, their notes under it.
 * The ledge is a 12px paper strip with a 1.3px ink line on top (the books stand on it) and a 1px hairline under that line.
 * It uses the theme variables, so it follows Cream, Sepia and Night.
 */
export const ShelfPlank: React.FC<{ columns: number; slots: PlankSlot[] }> = ({ columns, slots }) => {
  const grid = 'grid gap-x-4 sm:gap-x-6 px-3 sm:px-6';
  const cols = { gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` };
  return (
    <div className="mb-8">
      <div className={`relative z-[1] -mb-[1px] items-end ${grid}`} style={cols}>
        {slots.map((s) => (
          <div key={s.key} className="echo-slot" style={{ animationDelay: `${s.delay}ms` }}>
            {s.book}
          </div>
        ))}
      </div>
      <div
        aria-hidden="true"
        className="h-3 bg-paper border-t-[1.3px] border-t-ink border-b border-b-hairline"
      />
      <div className={`mt-2 items-start ${grid}`} style={cols}>
        {slots.map((s) => (
          <div key={s.key} className="echo-slot min-w-0" style={{ animationDelay: `${s.delay}ms` }}>
            {s.note}
          </div>
        ))}
      </div>
    </div>
  );
};
