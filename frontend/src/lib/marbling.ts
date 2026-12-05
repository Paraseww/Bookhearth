import { hashId } from './shelf.ts';

/**
 * Soft marbled-paper lines for a cover (user's pick C1, 2026-12-05): 6-8 flowing waves in three tones of the book's own
 * colour. Everything comes from the book id, so a book always looks the same and no two books flow alike.
 */
export type MarbleFlow = 'across' | 'down' | 'diagonal';
export interface MarbleLine {
  d: string;
  color: string;
  opacity: number;
}

/** The coordinate box the paths are drawn in (stretched over the cover face). */
export const MARBLE_VIEW = { w: 100, h: 140 } as const;
const CREAM = '#F3E9D2';
const OPACITIES = [0.5, 0.35, 0.3] as const;

function mix(hex: string, target: number, t: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => Math.round(c + (target - c) * t));
  return `#${ch.map((c) => c.toString(16).padStart(2, '0')).join('').toUpperCase()}`;
}

/** The three marble tones: a lighter tint of the cover, cream, and a darker shade. */
export function marbleTones(bg: string): [string, string, string] {
  return [mix(bg, 255, 0.45), CREAM, mix(bg, 0, 0.45)];
}

const FLOWS: MarbleFlow[] = ['across', 'down', 'diagonal'];

export function marbleFlow(bookId: string): MarbleFlow {
  return FLOWS[hashId(`flow:${bookId}`) % FLOWS.length];
}

/** Small seeded random numbers in [0, 1) (mulberry32). */
function seeded(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const f = (v: number) => (Math.round(v * 10) / 10).toString();

export function marbling(bookId: string, bg: string): MarbleLine[] {
  const seed = hashId(`marble:${bookId}`);
  const rnd = seeded(seed);
  const n = 6 + (seed % 3);
  const flow = marbleFlow(bookId);
  const tones = marbleTones(bg);
  const lines: MarbleLine[] = [];
  for (let k = 0; k < n; k++) {
    const amp = 7 + rnd() * 13;
    const jitter = (rnd() - 0.5) * 0.4;
    let d: string;
    if (flow === 'across') {
      const y = ((k + 0.5 + jitter) * MARBLE_VIEW.h) / n;
      d = `M-10 ${f(y)}C25 ${f(y - amp)} 55 ${f(y + amp)} 85 ${f(y)}S110 ${f(y + amp / 2)} 115 ${f(y)}`;
    } else if (flow === 'down') {
      const x = ((k + 0.5 + jitter) * MARBLE_VIEW.w) / n;
      d = `M${f(x)} -10C${f(x - amp)} 40 ${f(x + amp)} 70 ${f(x)} 100S${f(x - amp / 2)} 150 ${f(x)} 150`;
    } else {
      const y = 30 + ((k + 0.5 + jitter) * 130) / n;
      d = `M-10 ${f(y)}Q25 ${f(y - amp)} 50 ${f(y - 20)}T110 ${f(y - 40)}`;
    }
    lines.push({ d, color: tones[k % 3], opacity: OPACITIES[k % 3] });
  }
  return lines;
}
