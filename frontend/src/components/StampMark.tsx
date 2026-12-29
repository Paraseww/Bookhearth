import React, { useId } from 'react';
import type { Stamp, StampDrawing } from '@/lib/achievements';

const DRAWINGS: Record<StampDrawing, React.ReactNode> = {
  owl: (
    <>
      <path d="M-9-10l4 4h10l4-4v12a9 10 0 0 1-18 0z" />
      <circle cx="-4" cy="-1" r="2.8" />
      <circle cx="4" cy="-1" r="2.8" />
      <path d="M-1.5 4L0 6l1.5-2" />
    </>
  ),
  pen: <path d="M-10 10l2-7L6-11l5 5L-3 8zM3-8l5 5M-10 10l5-1" />,
  road: <path d="M-13 9L-4-7l5 8 3-5 9 13zM-6-3l2 2 2-2" />,
  compass: (
    <>
      <circle r="11" />
      <path d="M5-5L2 2-5 5-2-2z" />
    </>
  ),
};

/** A round ink stamp, like the ones in an old library book: in its colour and a little tilted when earned, a dotted
 * outline until then. The words beside it say what it is. */
export const StampMark: React.FC<{ stamp: Stamp; earned: boolean; className?: string }> = ({ stamp, earned, className = 'h-[88px] w-[88px]' }) => {
  const id = useId();
  const ringText = 'font-serif text-[9px] font-semibold tracking-[2px]';
  return (
    <svg
      viewBox="-50 -50 100 100"
      aria-hidden="true"
      data-stamp={stamp.id}
      className={`${className} ${earned ? '' : 'opacity-60'}`}
      style={{ color: earned ? `var(--stamp-${stamp.group})` : 'var(--line)' }}
    >
      <g transform={earned ? 'rotate(-8)' : undefined}>
        <circle r="46" fill="none" stroke="currentColor" strokeWidth="2.2" strokeDasharray={earned ? undefined : '4 4'} />
        {earned && <circle r="30" fill="none" stroke="currentColor" />}
        <defs>
          <path id={`${id}t`} d="M-35 0A35 35 0 0 1 35 0" />
          <path id={`${id}b`} d="M-41 0A41 41 0 0 0 41 0" />
        </defs>
        <text fill="currentColor" textAnchor="middle" className={ringText}>
          <textPath href={`#${id}t`} startOffset="50%">
            {stamp.ring}
          </textPath>
        </text>
        <text fill="currentColor" textAnchor="middle" className={ringText}>
          <textPath href={`#${id}b`} startOffset="50%">
            BOOKHEARTH
          </textPath>
        </text>
        {typeof stamp.mark === 'number' ? (
          <text y={stamp.mark > 99 ? 9 : 11} fontSize={stamp.mark > 99 ? 26 : 34} fill="currentColor" textAnchor="middle" className="font-serif font-semibold">
            {stamp.mark}
          </text>
        ) : (
          <g fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" strokeLinecap="round" transform="scale(1.35)">
            {DRAWINGS[stamp.mark]}
          </g>
        )}
      </g>
    </svg>
  );
};
