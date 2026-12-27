import React from 'react';
import type { Speaker } from '@/lib/tourClips';

/** Who speaks in the tour's little scene, drawn for it: never one of the avatars that readers choose for themselves
 * (user, 2026-12-27). */
const DRAWINGS: Record<Speaker, React.ReactNode> = {
  narrator: (
    <>
      <circle cx="32" cy="32" r="32" fill="#D9C7A6"/>
      <circle cx="32" cy="11" r="7.5" fill="#5B3A2E"/>
      <path d="M12 64c1-12 9-17 20-17s19 5 20 17z" fill="#8C3B45"/>
      <path d="M27.5 43h9v7a4.5 4.5 0 0 1-9 0z" fill="#D9A583"/>
      <path d="M18 33c-2-24 30-24 28 0l-2 5H20z" fill="#5B3A2E"/>
      <ellipse cx="32" cy="33" rx="11.5" ry="13.5" fill="#EBBF9F"/>
      <path d="M20.5 30c2-13 21-13 23 0-5-1-8-4-10-8-3 5-7 7-13 8z" fill="#5B3A2E"/>
      <g fill="none" stroke="#2B2320" strokeWidth="1.5">
      <circle cx="27" cy="34" r="4.3"/>
      <circle cx="37" cy="34" r="4.3"/>
      <path d="M31.3 34h1.4"/>
      </g>
      <circle cx="27" cy="34.3" r="1.4" fill="#2B2320"/>
      <circle cx="37" cy="34.3" r="1.4" fill="#2B2320"/>
      <path d="M28.5 41q3.5 2.8 7 0" fill="none" stroke="#9A4436" strokeWidth="1.6" strokeLinecap="round"/>
      <path d="M19 57l13 3 13-3v7H19z" fill="#FBF6E9"/>
      <path d="M32 60v4" stroke="#8A7458"/>
    </>
  ),
  alice: (
    <>
      <circle cx="32" cy="32" r="32" fill="#B9CCDD"/>
      <path d="M14 58V31a18 18 0 0 1 36 0v27z" fill="#E2B758"/>
      <path d="M20 64a12 12 0 0 1 24 0z" fill="#5C8DB8"/>
      <path d="M28 44h8v8a4 4 0 0 1-8 0z" fill="#EFCDB1"/>
      <ellipse cx="32" cy="35" rx="11.5" ry="13" fill="#F7DCC5"/>
      <path d="M20 33c1-11 23-11 24 0-6-1-10-3-12-6-2 3-6 5-12 6z" fill="#E2B758"/>
      <path d="M15.5 24a18 18 0 0 1 33 0" fill="none" stroke="#2B2320" strokeWidth="3.5"/>
      <circle cx="27.5" cy="37" r="1.7" fill="#2B2320"/>
      <circle cx="36.5" cy="37" r="1.7" fill="#2B2320"/>
      <path d="M29 42.5q3 2.4 6 0" fill="none" stroke="#A8553F" strokeWidth="1.5" strokeLinecap="round"/>
    </>
  ),
  cat: (
    <>
      <circle cx="32" cy="32" r="32" fill="#3F5D57"/>
      <path d="M12 9l12 9H40l12-9 2 25c0 14-10 22-22 22S10 48 10 34z" fill="#D98E4A"/>
      <path d="M15 15l6 5-6 5zM49 15l-6 5 6 5z" fill="#8F4A2B"/>
      <path d="M29 18h6l-1.5 9h-3zM23 18l3 7M41 18l-3 7" fill="#8F4A2B" stroke="#8F4A2B" strokeWidth="2.2" strokeLinecap="round"/>
      <path d="M10.5 32l6 1.5M11 39l5 .5M53.5 32l-6 1.5M53 39l-5 .5" stroke="#8F4A2B" strokeWidth="2.2" strokeLinecap="round"/>
      <ellipse cx="24" cy="30" rx="5" ry="4.6" fill="#F5E9A8"/>
      <ellipse cx="40" cy="30" rx="5" ry="4.6" fill="#F5E9A8"/>
      <ellipse cx="25" cy="30" rx="1.4" ry="3.8" fill="#201A17"/>
      <ellipse cx="39" cy="30" rx="1.4" ry="3.8" fill="#201A17"/>
      <path d="M30 35.5h4l-2 2.3z" fill="#7A3528"/>
      <path d="M15.5 38c5 4.5 28 4.5 33 0-1 11-8 14.5-16.5 14.5S16.5 49 15.5 38z" fill="#FFFDF5" stroke="#5A2A1F" strokeWidth="1.4" strokeLinejoin="round"/>
      <path d="M21 41v8M26.5 41.8v10M32 42v10.3M37.5 41.8v10M43 41v8M17 45.5q15 4 30 0" fill="none" stroke="#5A2A1F" strokeWidth=".9"/>
    </>
  ),
};

export const TourPortrait: React.FC<{ who: Speaker }> = ({ who }) => (
  <svg viewBox="0 0 64 64" aria-hidden="true">
    {DRAWINGS[who]}
  </svg>
);
