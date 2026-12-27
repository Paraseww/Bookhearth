import React, { useId } from 'react';
import { branch, palm, type Drawing, type Wallpaper } from '@/lib/wallpapers';

/** Light on the wall behind the shelf. What is drawn in `light` lets it in; `far` and `near` stand in its way, the far
 * ones with softer edges, like real shadows. */
interface Scene {
  light: React.ReactNode;
  far?: React.ReactNode;
  near?: React.ReactNode;
  /** How soft the light's own edge is, and the near shadows'. */
  edge?: number;
  sharp?: number;
  /** The part that a small picture of it shows. */
  part: string;
}

const Plant: React.FC<{ drawing: Drawing; at?: string }> = ({ drawing, at }) => (
  <g transform={at}>
    <path d={drawing.stem} fill="none" stroke="black" strokeWidth={drawing.stemWidth} strokeLinecap="round" />
    {drawing.leaves.map((leaf) => (
      <path key={leaf.at} d={leaf.d} transform={leaf.at} />
    ))}
  </g>
);

const Panes: React.FC<{ y?: number; width: number; height: number; columns: number; rows: number; gap: number }> = ({ y = 0, width, height, columns, rows, gap }) => (
  <>
    {Array.from({ length: columns * rows }, (_, i) => (
      <rect key={i} x={(i % columns) * (width + gap)} y={y + Math.floor(i / columns) * (height + gap)} width={width} height={height} rx="3" />
    ))}
  </>
);

/** How a lamp's light falls off: all of it near the lamp, then slowly nothing. Painted as it is, without a mask: a mask
 * leaves faint rings in so soft a light. */
const GLOW: readonly [number, number][] = [[0, 1], [0.1, 0.96], [0.2, 0.85], [0.3, 0.7], [0.4, 0.54], [0.5, 0.38], [0.6, 0.25], [0.7, 0.14], [0.8, 0.06], [0.9, 0.02], [1, 0]];

const SILL = 'matrix(1 .08 -.3 1 1130 40)';

const SCENES: Record<Exclude<Wallpaper, 'plain' | 'lamp' | 'evening'>, Scene> = {
  leaves: {
    light: (
      <g transform="matrix(1 .1 -.36 1 950 -120)">
        <Panes width={300} height={350} columns={3} rows={4} gap={26} />
      </g>
    ),
    far: (
      <>
        <Plant drawing={branch([1700, -60, 1330, 120, 1010, 560], 15, 1.25, 7)} />
        <Plant drawing={branch([1690, 420, 1500, 560, 1330, 900], 9, 1.15, 21)} />
      </>
    ),
    near: (
      <>
        <Plant drawing={branch([1720, -120, 1480, 60, 1290, 430], 12, 1.55, 11)} />
        <Plant drawing={branch([1330, -90, 1190, 30, 1090, 240], 7, 1.15, 5)} />
      </>
    ),
    part: '860 0 740 540',
  },
  window: {
    light: (
      <g transform={SILL}>
        <path d="M0 330A215 215 0 0 1 205 116V330Z" />
        <path d="M227 116A215 215 0 0 1 432 330H227Z" />
        <Panes y={352} width={205} height={205} columns={2} rows={2} gap={22} />
      </g>
    ),
    near: (
      <g transform={SILL}>
        <g transform="translate(330 690)">
          <path d="M-40 105L-52 25H52L40 105Z" />
          <Plant drawing={branch([0, 30, -10, -60, -60, -150], 7, 0.8, 3)} />
          <Plant drawing={branch([0, 30, 20, -80, 55, -190], 8, 0.85, 9)} />
          <Plant drawing={branch([0, 30, 40, -20, 110, -70], 5, 0.75, 15)} />
        </g>
        {/* The cat. */}
        <g transform="translate(112 786) scale(1.12)">
          <path d="M-58 14C-66-52-40-96-28-116C-46-134-48-160-42-192L-20-172C-8-178 10-178 22-172L44-192C50-160 48-134 30-116C44-94 66-52 58 14Z" />
          <path d="M50 4C92 10 104-24 88-52C82-64 92-74 100-66" fill="none" stroke="black" strokeWidth="15" strokeLinecap="round" />
        </g>
      </g>
    ),
    sharp: 3.2,
    part: '830 330 800 584',
  },
  palm: {
    light: <path d="M1010-60H1760V1100H560Z" />,
    far: (
      <>
        <Plant drawing={palm(700, 1)} at="translate(1690 60) rotate(158)" />
        <Plant drawing={palm(560, 0.95)} at="translate(1700 800) rotate(190)" />
      </>
    ),
    near: (
      <>
        <Plant drawing={palm(860, 1.15)} at="translate(1720 -110) rotate(133)" />
        <Plant drawing={palm(470, 0.8)} at="translate(1290 -150) rotate(102)" />
      </>
    ),
    part: '760 0 840 613',
  },
  blinds: {
    light: (
      <g transform="matrix(1 .16 -.3 1 960 -190)">
        {Array.from({ length: 19 }, (_, i) => (
          <rect key={i} y={i * 62} width="800" height="34" rx="2" />
        ))}
      </g>
    ),
    near: (
      <>
        <Plant drawing={branch([1660, 1080, 1560, 800, 1330, 610], 11, 1.5, 17)} />
        <Plant drawing={branch([1720, 980, 1650, 700, 1560, 470], 9, 1.3, 31)} />
      </>
    ),
    part: '800 260 800 584',
  },
};

const LampLight: React.FC<{ id: string }> = ({ id }) => (
  <>
    <radialGradient id={id}>
      {GLOW.map(([at, share]) => (
        <stop key={at} offset={at} style={{ stopColor: `color-mix(in srgb, var(--lamp-near) ${Math.max(0, 100 - at * 160)}%, var(--lamp-far))`, stopOpacity: share }} />
      ))}
    </radialGradient>
    <circle cx="1330" cy="330" r="820" fill={`url(#${id})`} />
  </>
);
const LAMP_PART = '700 0 900 660';

const Wall: React.FC = () => <rect width="1600" height="1000" style={{ fill: 'var(--wall-dim)', opacity: 'var(--wall-dim-op)' }} />;

const Soft: React.FC<{ id: string; by: number }> = ({ id, by }) => (
  <filter id={id} x="-20%" y="-20%" width="140%" height="140%">
    <feGaussianBlur stdDeviation={by} />
  </filter>
);

interface WallpaperPictureProps {
  wallpaper: Wallpaper;
  /** Only its most telling part, for a small picture. */
  small?: boolean;
  className: string;
}

/** Morning sun in Cream, golden afternoon in Sepia, moonlight in Night (--sun-*, --wall-* in globals.css). */
export const WallpaperPicture: React.FC<WallpaperPictureProps> = ({ wallpaper, small = false, className }) => {
  const id = useId();
  if (wallpaper === 'plain') return null;
  // Only a glow, sized by the window itself, so its corner is always the window's corner.
  if (wallpaper === 'evening') return <div className={className} style={{ background: 'var(--evening)' }} aria-hidden="true" data-wallpaper={wallpaper} />;
  const svg = { className, preserveAspectRatio: 'xMaxYMin slice', 'aria-hidden': true, 'data-wallpaper': wallpaper } as const;
  if (wallpaper === 'lamp') {
    return (
      <svg {...svg} viewBox={small ? LAMP_PART : '0 0 1600 1000'}>
        <Wall />
        <g style={{ opacity: 'var(--sun-op)' }}>
          <LampLight id={`${id}lamp`} />
        </g>
      </svg>
    );
  }
  const { light, far, near, edge = 6, sharp = 4.2, part } = SCENES[wallpaper];
  return (
    <svg {...svg} viewBox={small ? part : '0 0 1600 1000'}>
      <defs>
        <linearGradient id={`${id}sun`} x1="1" y1="0" x2="0" y2="1">
          <stop offset="0" style={{ stopColor: 'var(--sun-near)' }} />
          <stop offset=".62" style={{ stopColor: 'var(--sun-far)', stopOpacity: 0.86 }} />
          <stop offset="1" style={{ stopColor: 'var(--sun-far)', stopOpacity: 0.3 }} />
        </linearGradient>
        <Soft id={`${id}edge`} by={edge} />
        <Soft id={`${id}far`} by={11} />
        <Soft id={`${id}near`} by={sharp} />
        <mask id={`${id}light`} maskUnits="userSpaceOnUse" x="0" y="0" width="1600" height="1000">
          <rect width="1600" height="1000" fill="black" />
          <g fill="white" filter={`url(#${id}edge)`}>
            {light}
          </g>
          {far && (
            <g filter={`url(#${id}far)`} opacity=".55">
              {far}
            </g>
          )}
          {near && (
            <g filter={`url(#${id}near)`} opacity=".8">
              {near}
            </g>
          )}
        </mask>
      </defs>
      <Wall />
      <g style={{ opacity: 'var(--sun-op)' }}>
        <rect width="1600" height="1000" fill={`url(#${id}sun)`} mask={`url(#${id}light)`} />
      </g>
    </svg>
  );
};

/** The shelf's background (user, 2026-12-27: light like real sun, and a choice of wallpapers). It stays put in the window
 * while the shelf scrolls, sits behind everything (the shelf comes later in the page) and catches no clicks. */
export const WindowLight: React.FC<{ wallpaper: Wallpaper }> = ({ wallpaper }) => (
  <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden [will-change:transform]">
    <WallpaperPicture wallpaper={wallpaper} className="h-full w-full" />
  </div>
);
