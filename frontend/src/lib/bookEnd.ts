/**
 * "The End" after the book's last real chapter (user picked mockup A, 2026-12-22): back matter after it (notes, index,
 * about the author) is not the story, so it doesn't count. The words fade in only the first time a book is finished.
 */

type Section = { id: string; kind?: string | null; word_count?: number | null; estimated_listening_minutes?: number | null };
const narrated = (c: Section) => c.kind == null || c.kind === 'chapter';
import { listenMinutes } from './listenTime.ts';
const listenMin = (c: Section) => listenMinutes(c);

export const END_SEEN_KEY = 'echo_book_end_seen_v1';

/** "about 6 h of listening" for a whole book: hours to the nearest 10 minutes. */
export function listeningLength(min: number): string {
  if (min < 1) return 'less than a minute of listening';
  if (min < 60) return `about ${Math.round(min)} min of listening`;
  const rounded = Math.round(min / 10) * 10;
  const h = Math.floor(rounded / 60);
  const m = rounded % 60;
  return `about ${m === 0 ? `${h} h` : `${h} h ${m} min`} of listening`;
}

/** What the end shows when `chapterId` is the book's last real chapter; null for any other section. */
export function bookEnding(chapters: Section[], chapterId: string): { chapters: number; listening: string } | null {
  const real = chapters.filter(narrated);
  if (real.length === 0 || real[real.length - 1].id !== chapterId) return null;
  return { chapters: real.length, listening: listeningLength(real.reduce((n, c) => n + listenMin(c), 0)) };
}

function seenList(raw: string | null): string[] {
  try {
    const list = JSON.parse(raw ?? '[]');
    return Array.isArray(list) ? list.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

export function seenEnding(raw: string | null, bookId: string): boolean {
  return seenList(raw).includes(bookId);
}

export function markEndingSeen(raw: string | null, bookId: string): string {
  const list = seenList(raw);
  return JSON.stringify(list.includes(bookId) ? list : [...list, bookId]);
}

/** A removed book: its ending counts as not seen yet. */
export function forgetEnding(raw: string | null, bookId: string): string {
  return JSON.stringify(seenList(raw).filter((id) => id !== bookId));
}

export const LAST_CHAPTER_SEEN_KEY = 'echo_last_chapter_seen_v1';

/**
 * Whether opening `chapterId` deserves the last chapter's small surprise (user picked mockup A, 2026-12-26): it is the
 * book's last real chapter, barely started, and most chapters before it were really read, so "You've come all this
 * way" is true. A chapter counts as read from half on: a page's saved spot is its top line, so it rarely reaches 1.
 */
export function earnedLastChapter(chapters: Section[], chapterId: string, shares: Record<string, number>): boolean {
  const real = chapters.filter(narrated);
  if (real.length < 3 || real[real.length - 1].id !== chapterId || (shares[chapterId] ?? 0) >= 0.5) return false;
  const before = real.slice(0, -1);
  return before.filter((c) => (shares[c.id] ?? 0) >= 0.5).length / before.length >= 0.6;
}
