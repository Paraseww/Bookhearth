import React from 'react';

/** A row of books standing on a drawn wooden plank (strokes only). */
export const ShelfPlank: React.FC<{ columns: number; children: React.ReactNode }> = ({ columns, children }) => (
  <div className="mb-10">
    <div
      className="grid items-end gap-x-4 sm:gap-x-6 px-3 sm:px-6"
      style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
    >
      {children}
    </div>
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
