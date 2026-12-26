/** How long making a chapter's summary takes, told to the reader before and while it is made (user, 2026-12-26).
 * Nearly every chapter is one answer from the AI (measured: 11 to 22 s, whatever its length); only a huge one is read
 * in parts, three at a time, then summed up. */
const ONE_ANSWER_S = 20;
const PARTS_ROUND_S = 25;
const LONG_WORDS = 33000; // the backend's SUMMARY_SINGLE_PASS_CHARS (200,000 letters)
const PART_WORDS = 12500; // and SUMMARY_MAP_CHUNK_CHARS (75,000)
const AT_ONCE = 3;

const toFive = (s: number) => Math.max(5, Math.round(s / 5) * 5);
const upToFive = (s: number) => Math.max(5, Math.ceil(s / 5) * 5); // never promise less than is left

export function summarySeconds(words: number | null | undefined): number {
  if (!words || words <= LONG_WORDS) return ONE_ANSWER_S;
  const rounds = Math.ceil(Math.ceil(words / PART_WORDS) / AT_ONCE);
  return toFive(ONE_ANSWER_S + PARTS_ROUND_S * rounds);
}

function inWords(seconds: number): string {
  if (seconds < 55) return `${upToFive(seconds)} seconds`;
  const minutes = Math.round(seconds / 60);
  return minutes <= 1 ? 'a minute' : `${minutes} minutes`;
}

export const takesAbout = (seconds: number) => `Takes about ${inWords(seconds)}`;

/** The line under the button after `passed` seconds, and how full the progress line is (never quite full: only the
 * summary itself ends the wait). */
export function summaryWait(passed: number, total: number): { text: string; share: number } {
  const left = total - passed;
  const share = Math.min(0.95, passed / total);
  if (passed > total * 1.5) return { text: 'Taking a little longer than usual…', share };
  if (left < 5) return { text: 'Almost ready…', share };
  return { text: `About ${inWords(left)} left`, share };
}
