import React from 'react';

/** The left page; the notch at the fold is half of the pen's round hole. */
export const PAGE = 'M48.4 23C42 14 32 11 20.5 13C18 40 28 67 48.4 94V53A5.3 5.3 0 0 1 48.4 43Z';
export const ECHO = 'M12 24C8 45 17 69 34 86';
export const FAR_ECHO = 'M4 33C3 47 8 61 17 73';
export const MIRROR = 'translate(100 0) scale(-1 1)';

const Pages: React.FC = () => (
  <>
    <path d={PAGE} />
    <path d={PAGE} transform={MIRROR} />
  </>
);

/** Echo's logo (user picked A1, 2026-12-27): an open book that is also the tip of an ink pen, its shape echoing on both
 * sides. The fold of the book is the slit of the pen. The book is frosted white glass with a sharp edge and a soft
 * shadow (user, 2026-12-28; its strengths are the --glass values in tour.css); the gold is the same in every colour.
 * The window's icon, backend/echo.ico, is the same drawing in plain cream with a thin dark edge: glass would be lost
 * at that size. */
export const EchoLogo: React.FC<{ className?: string }> = ({ className }) => {
  const id = React.useId();
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" data-echo-logo>
      <defs>
        <linearGradient id={`${id}glass`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FFFFFF" style={{ stopOpacity: 'var(--glass-top)' }} />
          <stop offset="1" stopColor="#FFFFFF" style={{ stopOpacity: 'var(--glass-foot)' }} />
        </linearGradient>
        <filter id={`${id}soft`} x="-40%" y="-40%" width="180%" height="180%">
          <feGaussianBlur stdDeviation="2.2" />
        </filter>
      </defs>
      <g fill="none" stroke="#D9A04A" strokeWidth="4.6" strokeLinecap="round">
        <path d={ECHO} />
        <path d={ECHO} transform={MIRROR} />
        <g opacity=".55">
          <path d={FAR_ECHO} />
          <path d={FAR_ECHO} transform={MIRROR} />
        </g>
      </g>
      <g transform="translate(0 1.6)" filter={`url(#${id}soft)`} style={{ fill: 'var(--glass-shade)' }}>
        <Pages />
      </g>
      {/* The page's own colour first, so the shadow does not show through the glass. */}
      <g style={{ fill: 'var(--page)' }}>
        <Pages />
      </g>
      <g fill={`url(#${id}glass)`} stroke="#FFFFFF" strokeWidth="1.3" strokeLinejoin="round">
        <Pages />
      </g>
    </svg>
  );
};
