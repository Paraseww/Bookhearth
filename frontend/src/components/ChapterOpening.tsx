'use client';

import React, { useEffect, useRef, useState } from 'react';

/** Evenly mixed values in 0..1, the same every time. */
const mix = (i: number, salt: number) => {
  const x = Math.sin(i * 12.9898 + salt * 78.233) * 43758.5453;
  return x - Math.floor(x);
};
const SPARKS = Array.from({ length: 34 }, (_, i) => {
  const x = mix(i, 1) * 240 - 120;
  return {
    '--s': `${x * 0.35}px`,
    '--x': `${x}px`,
    '--y': `${-35 - mix(i, 2) * 70}px`,
    '--t': `${1.5 + mix(i, 3) * 1.1}s`,
    '--w': `${0.7 + mix(i, 4) * 2.2}s`,
  } as React.CSSProperties;
});
/** How long the title must be in view first: a page still scrolling to its place does not start it. */
const SETTLE_MS = 400;

interface ChapterOpeningProps {
  /** The book's last chapter, reached for the first time: the diamond lights up (user picked mockup A, 2026-12-26). */
  surprise: boolean;
  onPlayed?: () => void;
  /** The line under the diamond (pages and listening time). */
  children: React.ReactNode;
}

/**
 * The small diamond between two short lines under a chapter's title, like a printed book's chapter opening, and the
 * line under it. For the surprise a message takes that line's place for a few seconds; nothing on the page moves.
 */
export const ChapterOpening: React.FC<ChapterOpeningProps> = ({ surprise, onPlayed, children }) => {
  const [playing, setPlaying] = useState(false);
  const rowRef = useRef<HTMLDivElement | null>(null);
  const played = useRef(onPlayed);
  useEffect(() => {
    played.current = onPlayed;
  }, [onPlayed]);

  useEffect(() => {
    const row = rowRef.current;
    if (!surprise || !row) return;
    let timer = 0;
    const seen = new IntersectionObserver(([entry]) => {
      window.clearTimeout(timer);
      if (!entry.isIntersecting) return;
      timer = window.setTimeout(() => {
        setPlaying(true);
        played.current?.();
      }, SETTLE_MS);
    });
    seen.observe(row);
    return () => {
      window.clearTimeout(timer);
      seen.disconnect();
    };
  }, [surprise]);

  return (
    <div ref={rowRef} className={playing ? 'echo-last-chapter' : undefined}>
      <div aria-hidden="true" className="relative mx-auto mb-2 h-3 w-[90px]">
        {playing && <i className="echo-last-glow" />}
        <svg className="relative block overflow-visible" width="90" height="12" viewBox="0 0 90 12">
          <path className="echo-last-line" d="M0 6h36" stroke="var(--hairline)" strokeWidth="1" />
          <path className="echo-last-line" d="M54 6h36" stroke="var(--hairline)" strokeWidth="1" />
          <path className="echo-last-diamond" d="M45 1l5 5-5 5-5-5z" fill="var(--accent)" />
        </svg>
        {playing && SPARKS.map((style, i) => <i key={i} className="echo-last-spark" style={style} />)}
      </div>
      <div className="relative">
        <div className="echo-last-meta">{children}</div>
        {playing && (
          <p
            role="status"
            className="echo-last-message absolute inset-x-0 top-0 font-serif text-[15px] italic leading-snug text-accent sm:text-[17px]"
            onAnimationEnd={() => setPlaying(false)}
          >
            The last chapter. You&rsquo;ve come all this way.
          </p>
        )}
      </div>
    </div>
  );
};
