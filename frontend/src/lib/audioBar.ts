/** Labels for the listening bar (a centred player, user's pick 2026-12-21). */

const UNKNOWN = '–:––';

/** Seconds as m:ss; a dash while the audio's length or spot is not known yet. */
export function clock(sec: number): string {
  if (!Number.isFinite(sec)) return UNKNOWN;
  const s = Math.max(0, Math.floor(sec));
  return `${Math.floor(s / 60)}:${(s % 60).toString().padStart(2, '0')}`;
}

/** Time left in the audio, counting down ("−6:40"); a dash while the length is unknown. */
export function timeLeft(current: number, total: number): string {
  if (!Number.isFinite(total) || total <= 0) return UNKNOWN;
  return `−${clock(Math.max(0, total - (Number.isFinite(current) ? current : 0)))}`;
}

/** The voice button's word: who is reading. */
export function voiceChip(mode: 'narrator' | 'cinematic'): string {
  return mode === 'cinematic' ? 'Characters' : 'Narrator';
}

/** How long a title too long for the bar takes to slide to its end and show it (user, 2026-12-22: no "…"):
 * 40 px a second, at least 1.6 s, at most 12 s; 0 when it fits. */
export function slideMs(distancePx: number): number {
  if (distancePx <= 0) return 0;
  return Math.round(Math.min(12000, Math.max(1600, (distancePx / 40) * 1000)));
}
