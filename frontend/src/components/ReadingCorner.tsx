'use client';

import React from 'react';

const line = { fill: 'none', stroke: 'var(--corner-line)', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;

/**
 * The shelf's background (user picked "C, a little reading corner", 2026-12-21; replaces the doodles): one quiet scene
 * in big, faint line art. A floor lamp stands just right of the shelf, its shade over the shelf's right end, and a soft
 * cone of light falls across the books to the floor; a potted plant sits at the bottom left. It stays put in the window
 * while the shelf scrolls, sits behind everything (the shelf comes later in the page), and is hidden on phones.
 * Colours come from the theme (--corner-line, --corner-light, --corner-light-op in globals.css).
 */
export const ReadingCorner: React.FC = () => (
  <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 hidden sm:block">
    <div className="relative mx-auto h-full max-w-5xl">
      {/* The lamp: a 300px-wide strip on the column's right edge; the pole stands 10px inside it, the shade hangs below the
          header over the shelf's right end (clear of the header and the book count). */}
      <div className="absolute top-0 bottom-0 right-0" style={{ width: 300 }}>
        <svg className="absolute left-0 right-0 bottom-0" style={{ top: 166, width: '100%', height: 'calc(100% - 166px)' }} viewBox="0 0 300 100" preserveAspectRatio="none">
          <polygon points="58,0 154,0 290,100 0,100" style={{ fill: 'var(--corner-light)', opacity: 'var(--corner-light-op)' }} />
        </svg>
        <svg className="absolute left-0 top-0" width="300" height="180" viewBox="0 0 300 180">
          <path d="M290 180V128c0-12-8-18-20-18H106v20" style={line} />
          <path d="M76 130h60l18 36h-96z" style={line} />
        </svg>
        <span className="absolute block" style={{ left: 289, top: 179, bottom: 28, width: 2, background: 'var(--corner-line)' }} />
        <span className="absolute block rounded-full" style={{ left: 250, width: 80, bottom: 27, height: 2, background: 'var(--corner-line)' }} />
      </div>
      {/* The plant: bottom left, half in the page margin. */}
      <svg className="absolute bottom-0" style={{ left: -50 }} width="120" height="165" viewBox="0 0 80 110">
        <g style={line} strokeWidth={1.4}>
          <path d="M14 110l6-46h40l6 46" />
          <path d="M40 64c-6-30-24-40-34-44M40 64c0-34 10-50 24-58M40 64c8-22 24-28 36-28M40 64c-14-16-30-18-40-14" />
        </g>
      </svg>
    </div>
  </div>
);
