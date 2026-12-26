import { summaryWait } from './summaryWait.ts';

/** How long the narrator's voice for a summary takes to prepare. It is made on the reader's own computer, so the
 * first guess is a measured one (2026-12-26: 60 s for 252 words) and each real wait corrects it. */
export const DEFAULT_PACE = 0.24; // seconds of work per spoken word
const START_S = 8; // starting the voice, once after Echo opens
export const PACE_KEY = 'echo_voice_pace_v1';
const SLOWEST = 1;
const FROM_STORE_S = 2; // faster than this: it was made before
const ENOUGH_WORDS = 60; // fewer say little about the pace

const count = (s: string) => s.split(/\s+/).filter(Boolean).length;

/** The words the narrator says (the backend's `spoken_summary`). */
export function spokenWords(s: { quick_summary?: string | null; key_takeaways?: string[] | null }): number {
  const points = s.key_takeaways ?? [];
  return count(s.quick_summary ?? '') + (points.length ? 2 : 0) + points.reduce((n, p) => n + count(p), 0);
}

/** `first`: no voice was made yet since Echo opened. */
export const voiceSeconds = (words: number, pace: number, first: boolean) =>
  Math.max(5, Math.round((words * pace + (first ? START_S : 0)) / 5) * 5);

export function learnPace(pace: number, words: number, took: number, first: boolean): number {
  const seen = (took - (first ? START_S : 0)) / words;
  return words >= ENOUGH_WORDS && took >= FROM_STORE_S && seen > 0 && seen <= SLOWEST ? (pace + seen) / 2 : pace;
}

export function parsePace(raw: string | null): number {
  const n = Number(raw);
  return raw && n > 0 && n <= SLOWEST ? n : DEFAULT_PACE;
}

export function voiceWait(passed: number, total: number): { text: string; share: number } {
  const wait = summaryWait(passed, total);
  const left = /^About (.+) left$/.exec(wait.text);
  return left ? { ...wait, text: `The voice will be ready in about ${left[1]}` } : wait;
}
