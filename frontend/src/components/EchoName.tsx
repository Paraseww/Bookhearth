'use client';

import React, { useRef, useState } from 'react';
import { ECHO, FAR_ECHO, MIRROR, PAGE } from './EchoLogo';

/** Long enough for the animation to end before pointing starts it again. */
const REST_MS = 2600;

/** Both halves: the drawing and its mirror image. A path moves inside its half, so both open away from the fold. */
const Halves: React.FC<{ d: string }> = ({ d }) => (
  <>
    <path d={d} />
    <g transform={MIRROR}>
      <path d={d} />
    </g>
  </>
);

/** Echo's name on the shelf with a small plain logo (user picked it, 2026-12-28): the book opens and sounds, once when
 * the shelf opens and again when it is pointed at. Then it is still, so nothing moves while a book is chosen. */
export const EchoName: React.FC = () => {
  const [play, setPlay] = useState(0);
  const last = useRef(0);
  return (
    <h1
      className="flex items-center gap-2 font-serif text-xl font-semibold"
      onPointerEnter={(e) => {
        if (e.timeStamp - last.current < REST_MS) return;
        last.current = e.timeStamp;
        setPlay((n) => n + 1);
      }}
    >
      <svg key={play} viewBox="-2 6 104 92" className="echo-name-logo h-7 w-8 shrink-0 overflow-visible" aria-hidden="true">
        <g fill="none" stroke="#D9A04A" strokeWidth="5.2" strokeLinecap="round">
          <g className="echo-name-far">
            <Halves d={FAR_ECHO} />
          </g>
          <g className="echo-name-near">
            <Halves d={ECHO} />
          </g>
        </g>
        <g className="echo-name-book" fill="currentColor">
          <Halves d={PAGE} />
        </g>
      </svg>
      <span>
        Echo <em className="font-normal text-muted">audiobooks</em>
      </span>
    </h1>
  );
};
