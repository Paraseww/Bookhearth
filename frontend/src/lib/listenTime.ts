/**
 * How long Echo's voice takes to read words. Measured on 1,245 pieces of Echo's own audio (2026-12-22): about 175
 * words a minute (most pieces 144-210; dialogue slower, narration faster). The old guess of 150 made every time
 * about 15% too long. Times follow the reader's listening speed (1.5x: two thirds of the time).
 */
export const LISTEN_WPM = 175;

type Timed = { word_count?: number | null; estimated_listening_minutes?: number | null };

/** Minutes of listening for a section at `rate` (1 = normal speed). Words when known, else the stored estimate. */
export function listenMinutes(c: Timed, rate = 1): number {
  const r = rate > 0 ? rate : 1;
  const w = c.word_count ?? 0;
  if (w > 0) return w / LISTEN_WPM / r;
  return Math.max(0, c.estimated_listening_minutes ?? 0) / r;
}
