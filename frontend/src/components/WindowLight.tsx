'use client';

import React from 'react';

/** Leaf shapes of the shadow (x, y, turn, size), in the leaves' own drawing space. */
const LEAVES: [number, number, number, number][] = [
  [300, 30, 20, 1.2], [350, 60, -30, 1], [320, 110, 40, 1.3], [390, 20, 70, 0.9], [420, 90, -10, 1.1], [360, 150, 15, 1],
  [440, 160, 60, 1.2], [280, 180, -40, 0.9], [400, 220, 30, 1.1], [460, 40, -60, 1], [330, 240, 50, 1],
  // Further along the branch, towards the window's right edge (so the art runs off the window, not off a box).
  [560, -30, -20, 1.1], [620, -62, 30, 1], [596, 12, -50, 1.2], [660, -18, 40, 0.9], [510, -48, 10, 1], [700, -50, -30, 1.1],
  [680, 20, 70, 1],
];
const SOFT_ID = 'echo-leaf-soft';

/**
 * The shelf's background (user, 2026-12-21): light from an unseen window falling across the shelf in a slanted band,
 * with the soft shadows of a leafy branch in it. Morning sun in Cream, golden afternoon in Sepia, moonlight in Night
 * (colours: --window-light, --window-light-op, --leaf, --leaf-op in globals.css). It stays put in the window while the
 * shelf scrolls, sits behind everything (the shelf comes later in the page) and catches no clicks.
 */
export const WindowLight: React.FC = () => (
  <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
    <div className="relative mx-auto h-full max-w-5xl">
      {/* The band of light, slanting down to the left from the top right. */}
      <svg className="absolute top-0 h-full" style={{ right: -40, width: 640 }} viewBox="0 0 640 100" preserveAspectRatio="none">
        <polygon points="240,0 640,0 640,100 100,100" style={{ fill: 'var(--window-light)', opacity: 'var(--window-light-op)' }} />
      </svg>
      {/* The rest of the band, from there to the window's right edge (user, 2026-12-21). */}
      <div className="absolute top-0 bottom-0" style={{ left: 'calc(100% + 40px)', right: 'calc(50% - 50vw)', background: 'var(--window-light)', opacity: 'var(--window-light-op)' }} />
      {/* The leaf shadows, soft-edged, in the top right of the light. The branch reaches past the top and the right edge
          of the window, which crops it there (overflow-hidden above), never at the drawing's own edge. */}
      <svg className="absolute" style={{ left: 'calc(100% - 580px)', top: -150 }} width="940" height="770" viewBox="200 -90 500 410">
        <defs>
          <filter id={SOFT_ID} x="-10%" y="-10%" width="120%" height="120%">
            <feGaussianBlur stdDeviation="3.5" />
          </filter>
        </defs>
        <g filter={`url(#${SOFT_ID})`} transform="skewX(-12)" style={{ fill: 'var(--leaf)', stroke: 'var(--leaf)', opacity: 'var(--leaf-op)' }}>
          {LEAVES.map(([x, y, r, s]) => (
            <path key={`${x}-${y}`} transform={`translate(${x} ${y}) rotate(${r}) scale(${s})`} d="M0 0c10-14 30-16 44-6c-12 14-32 16-44 6z" />
          ))}
          <path d="M760 -110C680 -70 590 -40 520 0C460 60 420 120 380 260M470 60l-60 30M440 130l-70-10M410 200l-50 20M600 -40l-20-40M660 -64l40 50" fill="none" strokeWidth="5" />
        </g>
      </svg>
    </div>
  </div>
);
