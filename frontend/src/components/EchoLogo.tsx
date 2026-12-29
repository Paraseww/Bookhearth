import React from 'react';

/** The left page. The two pages together have the shape of a flame. */
const PAGE = 'M48.3 94C27 84 19 67 23 50C25.5 39 34 32 33.5 16C43 24 48.3 34 48.3 47Z';
const FIRE = 'M50 50C52 60 60 64 60 74A10 10 0 0 1 40 74C40 66 47 61 50 50Z';
const SOUND = 'M13 38C8 54 13 71 25 84';
const FAR_SOUND = 'M4.5 46C2 58 5 69 11 78';
const MIRROR = 'translate(100 0) scale(-1 1)';

/** The logo (user picked "Pages that glow", 2026-12-29): an open book whose pages rise like a flame, a small fire at its
 * fold, and the sound on both sides. The window's icon, backend/bookhearth.ico, is the same drawing in warmer pages (no outline), and
 * with one sound line at the smallest sizes. */
export const EchoLogo: React.FC<{ className?: string }> = ({ className }) => {
  const id = React.useId();
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" data-echo-logo>
      <defs>
        <linearGradient id={`${id}page`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FFFEFA" />
          <stop offset="1" stopColor="#EDCB8C" />
        </linearGradient>
        <linearGradient id={`${id}fire`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#F2BE62" />
          <stop offset=".55" stopColor="#E58F3E" />
          <stop offset="1" stopColor="#C9582B" />
        </linearGradient>
        <filter id={`${id}soft`} x="-30%" y="-30%" width="160%" height="170%">
          <feDropShadow dx="0" dy="1.6" stdDeviation="1.5" floodColor="#5A3410" floodOpacity=".5" />
        </filter>
      </defs>
      <g fill="none" stroke="#D9A04A" strokeWidth="4.4" strokeLinecap="round">
        <path d={SOUND} />
        <path d={SOUND} transform={MIRROR} />
        <g opacity=".5">
          <path d={FAR_SOUND} />
          <path d={FAR_SOUND} transform={MIRROR} />
        </g>
      </g>
      <g filter={`url(#${id}soft)`} fill={`url(#${id}page)`}>
        <path d={PAGE} />
        <path d={PAGE} transform={MIRROR} />
      </g>
      <path d={FIRE} fill={`url(#${id}fire)`} />
    </svg>
  );
};
