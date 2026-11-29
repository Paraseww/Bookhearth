import React from 'react';

/** A row of books standing on a drawn wooden plank (strokes only). */
export const ShelfPlank: React.FC<{ columns: number; sprig?: boolean; children: React.ReactNode }> = ({ columns, sprig, children }) => (
  <div className="mb-10 relative">
    <div
      className={`grid items-end gap-x-4 sm:gap-x-6 pl-3 sm:pl-6 pr-[60px]`}
      style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
    >
      {children}
    </div>
    {sprig && (
      <svg
        aria-hidden="true"
        focusable="false"
        className="absolute right-1 bottom-[15px] w-12 h-10 pointer-events-none"
        viewBox="0 0 48 40"
        fill="none"
      >
        {/* Rests on the plank in the reserved right-hand strip (every plank's grid has pr-[60px], so all covers are the same size), so it never overlaps a cover slot. Decorative sprig: stem and three leaves, ink outline, olive fill. */}
        <path d="M24 40 C24 28 26 18 34 6" stroke="#3A2E24" strokeWidth="0.9" />
        <path d="M25 30 C16 28 9 22 6 14 C15 14 23 20 25 30 Z" fill="#6E7F45" stroke="#3A2E24" strokeWidth="0.8" strokeLinejoin="round" />
        <path d="M27 22 C34 22 42 18 45 10 C37 8 29 13 27 22 Z" fill="#6E7F45" stroke="#3A2E24" strokeWidth="0.8" strokeLinejoin="round" />
        <path d="M33 9 C30 4 31 1 34 0 C38 3 37 7 33 9 Z" fill="#6E7F45" stroke="#3A2E24" strokeWidth="0.8" strokeLinejoin="round" />
      </svg>
    )}
    <svg
      aria-hidden="true"
      focusable="false"
      className="block w-full h-4 mt-0"
      viewBox="0 0 400 16"
      preserveAspectRatio="none"
      fill="none"
      stroke="var(--line)"
      strokeWidth="1.5"
      strokeLinejoin="round"
    >
      <rect x="1" y="1" width="398" height="8" vectorEffect="non-scaling-stroke" />
      <path d="M28 9v6M372 9v6" vectorEffect="non-scaling-stroke" />
    </svg>
  </div>
);
