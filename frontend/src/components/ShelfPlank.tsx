'use client';

import React, { useLayoutEffect, useRef, useState } from 'react';
import { WOOD, WOOD_LIGHT, WOOD_GRAIN } from '@/lib/shelf';

const INK = '#3A2E24';
/** Plank parts in px: top surface depth, front edge height, and how far the top's back edge shifts right. */
const TOP = 6;
const FRONT = 12;
const SLANT = 10;
const STROKE = 1.2;

/** A wooden plank in px: top surface as a parallelogram, a front edge, its right end, and a few grain lines. Same in every theme. */
const Plank: React.FC<{ width: number }> = ({ width: W }) => {
  const h = STROKE / 2;
  const front = W - SLANT;
  const bottom = TOP + FRONT;
  return (
    <svg aria-hidden="true" focusable="false" className="block" width={W} height={bottom + STROKE} strokeLinejoin="round">
      <polygon points={`${SLANT},${h} ${W - h},${h} ${front},${TOP} ${h},${TOP}`} fill={WOOD_LIGHT} stroke={INK} strokeWidth={STROKE} />
      <polygon points={`${front},${TOP} ${W - h},${h} ${W - h},${FRONT} ${front},${bottom}`} fill={WOOD_GRAIN} stroke={INK} strokeWidth={STROKE} />
      <rect x={h} y={TOP} width={front - h} height={FRONT} fill={WOOD} stroke={INK} strokeWidth={STROKE} />
      <g fill="none" stroke={WOOD_GRAIN} strokeWidth="0.8" strokeLinecap="round">
        <path d={`M4 ${TOP + 4} C${front * 0.2} ${TOP + 3} ${front * 0.4} ${TOP + 6} ${front * 0.6} ${TOP + 4} S${front * 0.9} ${TOP + 5} ${front - 4} ${TOP + 4}`} />
        <path d={`M${front * 0.08} ${TOP + 8.5} C${front * 0.3} ${TOP + 9.5} ${front * 0.5} ${TOP + 7.5} ${front * 0.75} ${TOP + 8.5} S${front * 0.92} ${TOP + 9} ${front - 10} ${TOP + 8.5}`} />
        <path d={`M${SLANT + front * 0.3} ${TOP / 2} C${front * 0.45} ${TOP / 2 - 1} ${front * 0.55} ${TOP / 2 + 1} ${front * 0.68} ${TOP / 2}`} />
      </g>
    </svg>
  );
};

export interface PlankSlot {
  key: string;
  /** What stands (or lies) on the plank. */
  book: React.ReactNode;
  /** Small text under the plank, below its book. */
  note: React.ReactNode;
  /** Entrance delay in ms. */
  delay: number;
}

/** A row of books on a wooden plank, their notes under it. Every plank keeps a 60px right strip free (the first holds the sprig) so all slots are the same size. */
export const ShelfPlank: React.FC<{ columns: number; sprig?: boolean; slots: PlankSlot[] }> = ({ columns, sprig, slots }) => {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);

  // The plank is drawn in real px so the slant and grain keep their size at any width.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setWidth(Math.round(el.getBoundingClientRect().width));
    measure();
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    ro?.observe(el);
    return () => ro?.disconnect();
  }, []);

  const grid = 'grid gap-x-4 sm:gap-x-6 pl-3 sm:pl-6 pr-[60px]';
  const cols = { gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` };
  return (
    <div className="mb-8">
      <div className="relative">
      {/* Books stand on the top surface, a little in front of its back edge. */}
      <div className={`relative z-[1] -mb-[3px] items-end ${grid}`} style={cols}>
        {slots.map((s) => (
          <div key={s.key} className="echo-slot" style={{ animationDelay: `${s.delay}ms` }}>
            {s.book}
          </div>
        ))}
      </div>
      {sprig && (
        <svg
          aria-hidden="true"
          focusable="false"
          className="absolute z-[1] right-3 bottom-[14px] w-12 h-10 pointer-events-none"
          viewBox="0 0 48 40"
          fill="none"
        >
          {/* Rests on the top surface in the reserved right-hand strip, so it never overlaps a slot. Stem and three leaves, ink outline, olive fill. */}
          <path d="M24 40 C24 28 26 18 34 6" stroke={INK} strokeWidth="0.9" />
          <path d="M25 30 C16 28 9 22 6 14 C15 14 23 20 25 30 Z" fill="#6E7F45" stroke={INK} strokeWidth="0.8" strokeLinejoin="round" />
          <path d="M27 22 C34 22 42 18 45 10 C37 8 29 13 27 22 Z" fill="#6E7F45" stroke={INK} strokeWidth="0.8" strokeLinejoin="round" />
          <path d="M33 9 C30 4 31 1 34 0 C38 3 37 7 33 9 Z" fill="#6E7F45" stroke={INK} strokeWidth="0.8" strokeLinejoin="round" />
        </svg>
      )}
      <div ref={ref} style={{ height: TOP + FRONT + STROKE }}>
        {width > SLANT * 2 && <Plank width={width} />}
      </div>
      </div>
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
