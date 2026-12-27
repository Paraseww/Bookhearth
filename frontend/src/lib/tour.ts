import type { ClipWord } from './tourClips';

/** The windows a new reader sees before the choice of an AI (user, 2026-12-27); the last of them is the reader's card. */
export const TOUR_WINDOWS = 6;
export const CARD_PAGE = TOUR_WINDOWS + 1;
export const AI_PAGE = CARD_PAGE + 1;

/** The word being said at `ms`; in a pause, the next one. -1: before the start or after the end. */
export const wordAt = (words: readonly ClipWord[], ms: number): number => (ms < 0 ? -1 : words.findIndex((w) => ms < w.to));

/** "0:07" */
export const clock = (ms: number): string => {
  const s = Math.floor(Math.max(0, ms) / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

/** The two pages that lie flat, and the leaf between them, while the book turns from one page to another. */
export const turnPages = (from: number, to: number) => ({ left: Math.min(from, to), right: Math.max(from, to), back: to < from });

/** The small number at the foot of the page. */
export const footText = (page: number, replay: boolean): string =>
  replay ? `${page} of ${TOUR_WINDOWS}` : page > CARD_PAGE ? 'Last step' : `${page} of ${CARD_PAGE}`;
