import type { ReaderTheme } from './theme.ts';

/** What the shelf can have behind it (user picked these, 2026-12-27). Night starts with a
 * lamp; by day that looks like a pale stain, so Cream and Sepia start with an evening sun that matches it. */
export const WALLPAPERS = [
  { id: 'lamp', name: 'Reading lamp', only: 'night' },
  { id: 'evening', name: 'Evening sun', only: 'day' },
  { id: 'leaves', name: 'Leaves' },
  { id: 'window', name: 'Window sill' },
  { id: 'palm', name: 'Palm' },
  { id: 'blinds', name: 'Blinds' },
  { id: 'plain', name: 'Plain' },
] as const;

export type Wallpaper = (typeof WALLPAPERS)[number]['id'];

/** The reader's choice for the light colours and for Night, kept apart. */
export interface WallpaperPicks {
  day: Wallpaper;
  night: Wallpaper;
}

export const FIRST_WALLPAPERS: WallpaperPicks = { day: 'evening', night: 'lamp' };

export const timeOf = (theme: ReaderTheme): keyof WallpaperPicks => (theme === 'dark' ? 'night' : 'day');

/** The wallpapers to choose from in these colours. */
export const wallpapersFor = (time: keyof WallpaperPicks) => WALLPAPERS.filter((w) => !('only' in w) || w.only === time);

/** Saved picks, with the first ones in place of anything missing or not on offer. */
export function parseWallpapers(value: unknown): WallpaperPicks {
  const saved = (value && typeof value === 'object' ? value : {}) as Record<string, unknown>;
  const pick = (time: keyof WallpaperPicks) => wallpapersFor(time).find((w) => w.id === saved[time])?.id ?? FIRST_WALLPAPERS[time];
  return { day: pick('day'), night: pick('night') };
}

/** One leaf of a drawing: a shape, where it stands, how it is turned and how large it is. */
export interface Leaf {
  d: string;
  at: string;
}
export interface Drawing {
  stem: string;
  stemWidth: number;
  leaves: Leaf[];
}

const LEAF = 'M0 0C16-25 56-31 96-2C60 20 20 22 0 0Z';
const short = (n: number) => Math.round(n * 100) / 100;

/** The same "random" numbers every time, so a branch always looks the same. */
function steady(seed: number): () => number {
  let s = seed;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}

/** A branch along a curve (its start, its bend, its tip), with leaves on both sides and one at the tip. */
export function branch([x0, y0, x1, y1, x2, y2]: readonly number[], count: number, size: number, seed: number): Drawing {
  const next = steady(seed);
  const leaves = Array.from({ length: count }, (_, i): Leaf => {
    const t = (i + 1) / count;
    const q = 1 - t;
    const x = q * q * x0 + 2 * q * t * x1 + t * t * x2;
    const y = q * q * y0 + 2 * q * t * y1 + t * t * y2;
    const along = (Math.atan2(2 * q * (y1 - y0) + 2 * t * (y2 - y1), 2 * q * (x1 - x0) + 2 * t * (x2 - x1)) * 180) / Math.PI;
    const side = i === count - 1 ? 0 : i % 2 ? -1 : 1;
    const turn = along + side * (38 + next() * 26);
    return { d: LEAF, at: `translate(${short(x)} ${short(y)}) rotate(${short(turn)}) scale(${short(size * (0.8 + next() * 0.45))} ${short(size * (0.75 + next() * 0.5))})` };
  });
  return { stem: `M${x0} ${y0}Q${x1} ${y1} ${x2} ${y2}`, stemWidth: size * 7, leaves };
}

const PALM_FINGERS = 26;
const PALM_BEND = 0.34;

/** A palm leaf: long narrow fingers on both sides of a bent spine. It is drawn from 0,0 to the right. */
export function palm(length: number, size: number): Drawing {
  const leaves: Leaf[] = [];
  for (let i = 0; i < PALM_FINGERS; i++) {
    const t = i / (PALM_FINGERS - 1);
    const along = (Math.atan(2 * t * PALM_BEND) * 180) / Math.PI;
    const l = (60 + 190 * Math.sin(Math.PI * Math.min(1, t * 0.82 + 0.16))) * size;
    for (const side of [-1, 1]) {
      leaves.push({
        d: `M0 0C${short(l * 0.3)} ${short(-9 * size)} ${short(l * 0.75)} ${short(-7 * size)} ${short(l)} ${short(side * l * 0.12)}C${short(l * 0.7)} ${short(8 * size)} ${short(l * 0.3)} ${short(8 * size)} 0 0Z`,
        at: `translate(${short(t * length)} ${short(t * t * length * PALM_BEND)}) rotate(${short(along + side * (66 - t * 46))})`,
      });
    }
  }
  return { stem: `M0 0Q${length / 2} 0 ${length} ${short(length * PALM_BEND)}`, stemWidth: 8 * size, leaves };
}
