import React from 'react';

const PAGE = 'M48.4 23C42 14 32 11 20.5 13C18 40 28 67 48.4 94Z';
const ECHO = 'M12 24C8 45 17 69 34 86';
const FAR_ECHO = 'M4 33C3 47 8 61 17 73';
const MIRROR = 'translate(100 0) scale(-1 1)';

/** Echo's logo (user picked A1, 2026-12-27): an open book that is also the tip of an ink pen, its shape echoing on both
 * sides. The fold of the book is the slit of the pen. In the ink and accent around it;
 * the tour shows it on a page that is always Night's (globals.css). The window's icon, backend/echo.ico, is the same
 * drawing with no background and a thin dark edge, so it also shows on a light taskbar. */
export const EchoLogo: React.FC<{ className?: string }> = ({ className }) => {
  const id = React.useId();
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" data-echo-logo>
      <mask id={id}>
        <rect width="100" height="100" fill="white" />
        <circle cx="50" cy="48" r="5" fill="black" />
      </mask>
      <g mask={`url(#${id})`} fill="currentColor">
        <path d={PAGE} />
        <path d={PAGE} transform={MIRROR} />
      </g>
      <g fill="none" stroke="var(--accent)" strokeWidth="4.6" strokeLinecap="round">
        <path d={ECHO} />
        <path d={ECHO} transform={MIRROR} />
        <g opacity=".55">
          <path d={FAR_ECHO} />
          <path d={FAR_ECHO} transform={MIRROR} />
        </g>
      </g>
    </svg>
  );
};
