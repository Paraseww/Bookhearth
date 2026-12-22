/**
 * Time left in the chapter and the book, for the reader's footer (user, 2026-12-05: "time left" to motivate, like
 * Kindle, counted from where you are now). Reading time comes from the words after the spot; while the chapter's audio
 * plays, from the listening time left in the chapter plus the later chapters' listening time. Only real chapters count, as for the ring.
 */
import { bookPercent } from './reading.ts';

/** Average silent reading speed, words per minute. */
export const READING_WPM = 230;
const FINISHED_PERCENT = 99.5;

type Section = { id: string; kind?: string | null; word_count?: number | null; estimated_listening_minutes?: number | null };
const narrated = (c: Section) => c.kind == null || c.kind === 'chapter';
const words = (c: Section) => Math.max(0, c.word_count ?? 0);
import { listenMinutes } from './listenTime.ts';
const listenMin = (c: Section, rate = 1) => listenMinutes(c, rate);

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

/** Where the reader is in the chapter (0..1); `listening`: the voice reads it, so time left is listening time. */
export type FooterAt = { fraction: number; listening?: boolean; rate?: number };

/** The footer's two texts and the book's percent at this spot, or null when the book has no words to count. */
export function progressFooter(
  chapters: Section[],
  chapterId: string,
  at: FooterAt,
): { left: string; right: string; book: string; bookMin: number; percent: number } | null {
  const idx = chapters.findIndex((c) => c.id === chapterId);
  if (idx < 0 || chapters.filter(narrated).reduce((n, c) => n + words(c), 0) === 0) return null;
  const chapter = chapters[idx];
  const later = chapters.slice(idx + 1).filter(narrated);
  const listening = !!at.listening;
  const fraction = Math.min(1, Math.max(0, at.fraction));
  const percent = Math.round(bookPercent(chapters, chapterId, fraction));
  if (percent >= FINISHED_PERCENT) return { left: 'End of the book', right: 'Finished', book: 'Finished', bookMin: 0, percent: 100 };
  let chapterMin: number;
  let laterMin: number;
  if (listening) {
    chapterMin = listenMin(chapter, at.rate) * (1 - fraction);
    laterMin = later.reduce((n, c) => n + listenMin(c, at.rate), 0);
  } else {
    chapterMin = (words(chapter) * (1 - fraction)) / READING_WPM;
    laterMin = later.reduce((n, c) => n + words(c), 0) / READING_WPM;
  }
  // Front matter is not part of the book's time; the chapters after it all are.
  const bookMin = (narrated(chapter) ? chapterMin : 0) + laterMin;
  // `book`: the listening bar's one quiet line; the chapter's time left is at the end of its seek line (user, 2026-12-22).
  const book = bookMin < 1 ? 'Less than a minute left in book' : `${hoursMinutes(Math.round(bookMin))} left in book`;
  return { left: formatChapterLeft(chapterMin), right: `${percent}% · ${formatBookLeft(bookMin)}`, book, bookMin, percent };
}
