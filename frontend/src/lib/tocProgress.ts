/**
 * How much of each chapter is read, for the chapter list (user picked mockup B, 2026-12-22). Comes from where the
 * reader is in the book (the same percent the shelf ring shows): chapters before that point are read, the chapter
 * holding it is part read, the rest are not started. Front and back matter have no share.
 */

import { listenMinutes } from './listenTime.ts';

type Section = { id: string; kind?: string | null; word_count?: number | null };
const narrated = (c: Section) => c.kind == null || c.kind === 'chapter';
const words = (c: Section) => Math.max(0, c.word_count ?? 0);
const minutesOf = (c: Section, rate = 1) => Math.max(1, Math.round(listenMinutes({ word_count: words(c) || 1000 }, rate)));

/** Share read (0..1) of each narrated chapter at `percent` (0..100) of the book. */
export function chapterShares(chapters: Section[], percent: number): Record<string, number> {
  const parts = chapters.filter(narrated);
  const total = parts.reduce((n, c) => n + words(c), 0);
  const out: Record<string, number> = {};
  if (total === 0) return out;
  let at = (Math.min(100, Math.max(0, percent)) / 100) * total;
  for (const c of parts) {
    const w = words(c);
    const share = w === 0 ? (at > 0 ? 1 : 0) : Math.min(1, at / w);
    out[c.id] = share >= 0.995 ? 1 : Math.max(0, share);
    at = Math.max(0, at - w);
  }
  return out;
}

/** A chapter row's quiet note: "Read", "13 min left" or "52 min". */
export function rowNote(c: Section, share: number | undefined, rate = 1): string {
  const m = minutesOf(c, rate);
  if (share === undefined || share <= 0) return `${m} min`;
  if (share >= 1) return 'Read';
  return `${Math.max(1, Math.round(m * (1 - share)))} min left`;
}

/** The list's top line: "8 of 13 chapters read · about 2 h 8 min to the end". `leftMin`, when given, is the time from
 * where the reader is to the end of the book, the same number the listening bar shows (user picked this over a total of
 * every unheard chapter, which felt discouraging, 2026-12-22). `marked`: some chapters were marked as read by hand, so
 * their time is not to go any more, and a book marked to its end is not called finished. */
export function listSummary(chapters: Section[], shares: Record<string, number>, rate = 1, leftMin?: number | null, marked = false): string {
  const parts = chapters.filter(narrated);
  const read = parts.filter((c) => (shares[c.id] ?? 0) >= 1).length;
  const unread = parts.reduce((n, c) => n + listenMinutes({ word_count: words(c) || 1000 }, rate) * (1 - (shares[c.id] ?? 0)), 0);
  const left = marked ? Math.min(leftMin ?? unread, unread) : (leftMin ?? unread);
  const head = `${read} of ${parts.length} ${parts.length === 1 ? 'chapter' : 'chapters'} read`;
  if (left < 1) return marked ? head : `${head} · finished`;
  const rounded = Math.round(left);
  const h = Math.floor(rounded / 60);
  const m = rounded % 60;
  const time = h === 0 ? `${m} min` : m === 0 ? `${h} h` : `${h} h ${m} min`;
  return `${head} · about ${time} to the end`;
}

/**
 * What each chapter has really been read or listened to (user, 2026-12-22: skipping ahead must not mark the
 * skipped chapters read). Kept per device: book id -> chapter id -> the furthest share reached and when.
 */
export const CHAPTER_READ_KEY = 'echo_chapter_read_v1';
export type ChapterRead = Record<string, Record<string, ReadRecord>>;
/** `ticked`: when the reader marked the chapter as read by hand (a paper copy; user, 2026-12-28). It never touches
 * `share`, the reader's place or the finished books, so a tick earns no achievement. */
type ReadRecord = { share: number; at: number; ticked?: number };

export function parseChapterRead(raw: string | null): ChapterRead {
  try {
    const v = JSON.parse(raw ?? '{}');
    if (!v || typeof v !== 'object' || Array.isArray(v)) return {};
    const out: ChapterRead = {};
    for (const [book, chs] of Object.entries(v as Record<string, unknown>)) {
      if (!chs || typeof chs !== 'object') continue;
      const kept: Record<string, ReadRecord> = {};
      for (const [ch, r] of Object.entries(chs as Record<string, unknown>)) {
        const rec = r as { share?: unknown; at?: unknown; ticked?: unknown };
        if (typeof rec?.share !== 'number' || typeof rec?.at !== 'number' || !(rec.share >= 0)) continue;
        kept[ch] = { share: Math.min(1, rec.share), at: rec.at, ...(typeof rec.ticked === 'number' ? { ticked: rec.ticked } : {}) };
      }
      out[book] = kept;
    }
    return out;
  } catch {
    return {};
  }
}

/** Where in its own chapter (0..1) a spot at `percent` of the book is; null for front or back matter. */
export function shareInChapter(chapters: Section[], chapterId: string, percent: number): number | null {
  const parts = chapters.filter(narrated);
  const total = parts.reduce((n, c) => n + words(c), 0);
  let before = 0;
  for (const c of parts) {
    if (c.id === chapterId) {
      const w = words(c);
      if (total === 0 || w === 0) return null;
      const s = ((Math.min(100, Math.max(0, percent)) / 100) * total - before) / w;
      return s >= 0.995 ? 1 : Math.min(1, Math.max(0, s));
    }
    before += words(c);
  }
  return null;
}

/** Keeps the furthest share reached in the chapter; the same object back when nothing changed. */
export function recordRead(all: ChapterRead, bookId: string, chapterId: string, share: number, at: number): ChapterRead {
  const now = all[bookId]?.[chapterId];
  if (now && now.share >= share) return all;
  return { ...all, [bookId]: { ...(all[bookId] ?? {}), [chapterId]: { ...now, share, at } } };
}

/** Marks chapters as read by hand, or takes the marks away; what was really read stays as it is. */
export function tickChapters(all: ChapterRead, bookId: string, chapterIds: string[], on: boolean, now: number = Date.now()): ChapterRead {
  const mine = { ...(all[bookId] ?? {}) };
  for (const id of chapterIds) {
    const { share, at } = mine[id] ?? { share: 0, at: 0 };
    mine[id] = on ? { share, at, ticked: now } : { share, at };
  }
  return { ...all, [bookId]: mine };
}

/** A removed book: its chapters are unread again, those marked by hand too. */
export function forgetChapters(all: ChapterRead, bookId: string): ChapterRead {
  const rest = { ...all };
  delete rest[bookId];
  return rest;
}

/** The chapters marked by hand and not (yet) read to the end in Echo. */
export function tickedChapters(all: ChapterRead, bookId: string, chapters: Section[], restart?: number): Set<string> {
  const mine = all[bookId] ?? {};
  const read = (r: ReadRecord) => r.share >= 1 && !(restart && r.at <= restart);
  return new Set(
    chapters
      .filter(narrated)
      .map((c) => c.id)
      .filter((id) => mine[id]?.ticked && !(restart && mine[id].ticked! <= restart) && !read(mine[id])),
  );
}

/** The chapters before this one that are not read: offered together when it is marked. */
export function unreadBefore(chapters: Section[], chapterId: string, shares: Record<string, number>): string[] {
  const parts = chapters.filter(narrated);
  return parts.slice(0, Math.max(0, parts.findIndex((c) => c.id === chapterId))).map((c) => c.id).filter((id) => (shares[id] ?? 0) < 1);
}

/** Each chapter's read share for the list, a marked one counts as read; anything from before "Read again" (`restart`)
 * no longer counts. */
export function readShares(all: ChapterRead, bookId: string, chapters: Section[], restart?: number): Record<string, number> {
  const mine = all[bookId] ?? {};
  const out: Record<string, number> = {};
  for (const c of chapters.filter(narrated)) {
    const r = mine[c.id];
    out[c.id] = r && !(restart && r.at <= restart) ? r.share : 0;
  }
  for (const id of tickedChapters(all, bookId, chapters, restart)) out[id] = 1;
  return out;
}

/**
 * Whether a chapter matches the chapter list's search (user asked to check it, 2026-12-22). Looks at the name and at
 * the "CHAPTER 8" label the list shows, so typing the number you see finds it even when the book names it "Chapter I".
 * A number alone finds that chapter, not every title holding the digit ("1" is not chapters 10-13).
 */
export function chapterMatches(c: { title: string; chapter_number?: number | null }, query: string): boolean {
  const q = query.trim().toLowerCase().replace(/\s+/g, ' ');
  if (!q) return true;
  const title = c.title.toLowerCase();
  const label = c.chapter_number != null ? `chapter ${c.chapter_number}` : '';
  if (/^\d+$/.test(q)) return String(c.chapter_number ?? '') === q || new RegExp(`(^|\\D)${q}(\\D|$)`).test(title);
  const asLabel = q.match(/^chapter (\d+)$/);
  if (asLabel) return label === q || new RegExp(`chapter ${asLabel[1]}(\\D|$)`).test(title);
  return title.includes(q) || (!!label && label.includes(q));
}
