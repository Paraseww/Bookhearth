'use client';

import React, { useEffect, useRef, useState } from 'react';
import { THEME_LABELS, type ReaderTheme } from '@/lib/theme';
import { turnPages } from '@/lib/tour';
import '@/app/tour.css';

const TURN_MS = 800;
/** A turning leaf needs two pages side by side, and a reader who does not mind movement. */
const NO_TURN = '(prefers-reduced-motion: reduce), (max-width: 819px)';

export interface ColourChoice {
  theme: ReaderTheme;
  onPick: (theme: ReaderTheme) => void;
}

const TourColours: React.FC<ColourChoice> = ({ theme, onPick }) => (
  <div role="group" aria-label="Colours" className="tour-colours">
    {(['cream', 'sepia', 'dark'] as const).map((t) => (
      <button key={t} type="button" aria-pressed={theme === t} onClick={() => onPick(t)}>
        {THEME_LABELS[t]}
      </button>
    ))}
  </div>
);

interface StorybookProps {
  page: number;
  left: (page: number) => React.ReactNode;
  right: (page: number) => React.ReactNode;
  foot: (page: number) => string;
  colours: ColourChoice;
  /** The arrow keys turn the pages; undefined where there is nowhere to go. */
  onBack?: () => void;
  onNext?: () => void;
}

/** An open book whose pages turn: the tour, the reader's card and the choice of an AI (user, 2026-12-27). It fills the
 * whole window. */
export const Storybook: React.FC<StorybookProps> = ({ page, left, right, foot, colours, onBack, onNext }) => {
  const [lying, setLying] = useState(page);
  const book = useRef<HTMLDivElement>(null);
  const turning = lying !== page;

  useEffect(() => {
    if (lying === page) return;
    const done = () => {
      setLying(page);
    };
    if (window.matchMedia(NO_TURN).matches) return done();
    const timer = window.setTimeout(done, TURN_MS);
    return () => window.clearTimeout(timer);
  }, [lying, page]);

  // After a turn the keyboard goes on from the new page's own button. Not at the start: nothing was pressed yet.
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    book.current?.querySelector<HTMLElement>('[data-tour-main]')?.focus({ preventScroll: true });
    book.current?.scrollTo?.(0, 0);
  }, [lying]);

  const keys = useRef<(e: KeyboardEvent) => void>(() => {});
  useEffect(() => {
    keys.current = (e) => {
      const go = e.key === 'ArrowRight' ? onNext : e.key === 'ArrowLeft' ? onBack : undefined;
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return;
      e.stopPropagation(); // a book open behind the tour must not turn its pages too
      if (!turning) go?.();
    };
  });
  useEffect(() => {
    const on = (e: KeyboardEvent) => keys.current(e);
    window.addEventListener('keydown', on, true);
    return () => window.removeEventListener('keydown', on, true);
  }, []);

  const half = (side: 'left' | 'right', n: number) => (
    <section key={`${side}-${n}-${turning}`} className={`tour-half tour-${side} ${turning && n === lying ? 'tour-old' : ''}`}>
      <div className="tour-in">
        <div className="tour-content">{(side === 'left' ? left : right)(n)}</div>
      </div>
      {side === 'right' && <span className="tour-foot">{foot(n)}</span>}
    </section>
  );

  const at = turnPages(lying, page);
  return (
    <main className="tour">
      <TourColours {...colours} />
      <div ref={book} className="tour-book" inert={turning}>
        {half('left', at.left)}
        {half('right', at.right)}
        {turning && (
          <div className={`tour-leaf ${at.back ? 'tour-leaf-back' : ''}`} aria-hidden="true">
            {half('right', at.left)}
            {half('left', at.right)}
          </div>
        )}
      </div>
    </main>
  );
};
