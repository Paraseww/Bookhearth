/** The listening speeds of both players: the chapter's and the summary's. */
export const SPEEDS = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0];

export function nextSpeed(now: number): number {
  return SPEEDS[(SPEEDS.indexOf(now) + 1) % SPEEDS.length];
}
