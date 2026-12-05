/**
 * Time left in the chapter and the book, for the reader's footer (user, 2026-12-05: "time left" to motivate, like
 * Kindle, counted from where you are now). Reading time comes from the words after the spot; while the chapter's audio
 * plays, from the audio left plus the later chapters' listening time. Only real chapters count, as for the ring.
 */
import { bookPercent } from './reading.ts';

/** Average silent reading speed, words per minute. */
export const READING_WPM = 230;
const FINISHED_PERCENT = 99.5;

type Section = { id: string; kind?: string | null; word_count?: number | null; estimated_listening_minutes?: number | null };
const narrated = (c: Section) => c.kind == null || c.kind === 'chapter';
const words = (c: Section) => Math.max(0, c.word_count ?? 0);
const listenMin = (c: Section) => Math.max(0, c.estimated_listening_minutes ?? words(c) / 150);

function hoursMinutes(min: number): string {
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

export function formatChapterLeft(min: number): string {
  if (min < 1) return 'Less than a minute left in chapter';
  return `${hoursMinutes(Math.ceil(min))} left in chapter`;
}

export function formatBookLeft(min: number): string {
  if (min < 1) return 'Less than a minute left in book';
  return `about ${hoursMinutes(Math.round(min))} left in book`;
}

export type FooterAt = { fraction: number } | { seconds: number; duration: number };

/** The footer's two texts and the book's percent at this spot, or null when the book has no words to count. */
export function progressFooter(
  chapters: Section[],
  chapterId: string,
  at: FooterAt,
): { left: string; right: string; percent: number } | null {
  const idx = chapters.findIndex((c) => c.id === chapterId);
  if (idx < 0 || chapters.filter(narrated).reduce((n, c) => n + words(c), 0) === 0) return null;
  const chapter = chapters[idx];
  const later = chapters.slice(idx + 1).filter(narrated);
  const listening = 'seconds' in at && at.duration > 0;
  const fraction = listening
    ? Math.min(1, Math.max(0, at.seconds / at.duration))
    : Math.min(1, Math.max(0, 'fraction' in at ? at.fraction : 0));
  const percent = Math.round(bookPercent(chapters, chapterId, fraction));
  if (percent >= FINISHED_PERCENT) return { left: 'End of the book', right: 'Finished', percent: 100 };
  let chapterMin: number;
  let laterMin: number;
  if (listening) {
    chapterMin = Math.max(0, at.duration - at.seconds) / 60;
    laterMin = later.reduce((n, c) => n + listenMin(c), 0);
  } else {
    chapterMin = (words(chapter) * (1 - fraction)) / READING_WPM;
    laterMin = later.reduce((n, c) => n + words(c), 0) / READING_WPM;
  }
  // Front matter is not part of the book's time; the chapters after it all are.
  const bookMin = (narrated(chapter) ? chapterMin : 0) + laterMin;
  return { left: formatChapterLeft(chapterMin), right: `${percent}% · ${formatBookLeft(bookMin)}`, percent };
}
