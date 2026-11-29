// Pure helpers for the bookshelf: cover colours, reading position, continue line.
// No React, DOM or localStorage here: callers pass raw strings.

/** Warm light gold title colour (lightened from #E8D39A so tan covers reach 4.5:1). */
export const COVER_TEXT = '#F3E6B8';
/** Gold for the frame and ornament. */
export const COVER_GOLD = '#C9A253';

// Oxblood, slate blue, olive, tan, plum, walnut, bottle green.
export const COVER_COLORS: readonly string[] = [
  '#6B2E22', '#2E3E46', '#56603A', '#8A5A1E', '#4A3A5C', '#5C3B2A', '#2F4A3C',
];

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export function coverColor(bookId: string): string {
  return COVER_COLORS[hash(bookId) % COVER_COLORS.length];
}

/** Cover colours in shelf order: a book never shares its left neighbour's colour. */
export function shelfColors(bookIds: string[]): string[] {
  const out: string[] = [];
  for (const id of bookIds) {
    let i = COVER_COLORS.indexOf(coverColor(id));
    if (out.length && COVER_COLORS[i] === out[out.length - 1]) i = (i + 1) % COVER_COLORS.length;
    out.push(COVER_COLORS[i]);
  }
  return out;
}

/** Book size in px for this screen width; every book on a shelf (and the "+" spot and the remove question) has it. */
export function bookSize(viewportWidth: number): { w: number; h: number } {
  if (viewportWidth >= 1024) return { w: 148, h: 210 };
  if (viewportWidth >= 640) return { w: 132, h: 188 };
  return { w: 112, h: 160 };
}

/** Packed books overlap: each one starts this many px after the one before. */
export function bookStep(w: number): number {
  return Math.round(0.62 * w);
}

/** How far the books after a hovered one move right to make room. */
export function hoverShift(w: number): number {
  return Math.round(0.3 * w);
}

/** Ledge width packed books may use: the hover shift is kept free so a moved last item stays on the ledge. */
export function ledgeCapacity(ledgeInnerWidth: number, w: number): number {
  return Math.max(0, ledgeInnerWidth - hoverShift(w));
}

/** Packed books that fit a ledge this wide (always at least one). */
export function booksPerLedge(ledgeInnerWidth: number, w: number): number {
  return Math.max(1, Math.floor((ledgeInnerWidth - w) / bookStep(w)) + 1);
}

/** A site name like "pdfdrive.com" or "www.z-lib.org": the part after the last dot is 2-24 letters, so "3.12" and "v2.0" are not. */
const SITE_TAG = /^\s*(www\.)?[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}\s*$/i;

/** The title as readers see it: bracketed site tags like "( Pdfdrive.Com )" dropped, spaces tidied. Never empty. */
export function displayTitle(raw: string): string {
  const out = raw
    .replace(/\(([^()]*)\)|\[([^[\]]*)\]/g, (m, a?: string, b?: string) => (SITE_TAG.test(a ?? b ?? '') ? ' ' : m))
    .replace(/\s+/g, ' ')
    .replace(/ ([.,;:])/g, '$1')
    .trim();
  return out || raw;
}

/** Where the title sits on a standing cover, as fractions of the face (inside the inner gold frame). */
export const COVER_TITLE_BOX = { left: 0.26, right: 0.14, top: 0.134, bottom: 0.108 } as const;
/** Line height of the cover title. */
export const TITLE_LINE_HEIGHT = 1.15;
/** Smallest title size in px; titles never shrink below it. */
export const TITLE_MIN_PX = 7;
/** Height under the title taken by the ornament (10px + 4px margin each side) and the author line (9px x 1.2). */
export const ORNAMENT_PX = 18;
export const AUTHOR_PX = 10.8;

/** Long titles drop the ornament so all their words have room. */
export function showOrnament(title: string): boolean {
  return title.length <= 85;
}

/** The title box in px for a cover of this size. */
export function coverTitleBox(width: number, height: number, title: string): { width: number; height: number } {
  const b = COVER_TITLE_BOX;
  return {
    width: width * (1 - b.left - b.right),
    height: height * (1 - b.top - b.bottom) - (showOrnament(title) ? ORNAMENT_PX : 0) - AUTHOR_PX,
  };
}

/** True when the whole title fits the cover's title box at `px` (by the greedy word-wrap estimate). */
export function titleFits(title: string, width: number, height: number, px: number = TITLE_MIN_PX): boolean {
  const box = coverTitleBox(width, height, title);
  return estimateTitleLines(title, px, box.width) * TITLE_LINE_HEIGHT * px <= box.height;
}

/** The shelf as ledges of `perLedge` books, in order. */
export function chunkShelf(ids: string[], perLedge: number): string[][] {
  const ledges: string[][] = [];
  for (let i = 0; i < ids.length; i += perLedge) ledges.push(ids.slice(i, i + perLedge));
  return ledges;
}

export type CoverOrnament = 'rule' | 'circle' | 'diamond';
const ORNAMENTS: readonly CoverOrnament[] = ['rule', 'circle', 'diamond'];

export function coverOrnament(bookId: string): CoverOrnament {
  return ORNAMENTS[hash(`ornament:${bookId}`) % ORNAMENTS.length];
}

type Entry = { id: string; kind?: string | null };

export function chapterPosition(chapters: Entry[], chapterId: string): { n: number; m: number } | null {
  let m = 0;
  let found = 0;
  for (const c of chapters) {
    if (c.kind != null && c.kind !== 'chapter') continue;
    m += 1;
    if (c.id === chapterId) found = m;
  }
  return found ? { n: found, m } : null;
}

export const LAST_CHAPTER_KEY = 'echo_last_chapter_v1';

export type LastChapters = Record<string, { chapter_id: string; n: number | null; m: number | null; at: number }>;

export function parseLastChapters(raw: string | null): LastChapters {
  if (!raw) return {};
  try {
    const v: unknown = JSON.parse(raw);
    if (!v || typeof v !== 'object' || Array.isArray(v)) return {};
    const out: LastChapters = {};
    for (const [k, e] of Object.entries(v as Record<string, unknown>)) {
      if (!e || typeof e !== 'object') continue;
      const r = e as Record<string, unknown>;
      if (typeof r.chapter_id !== 'string' || typeof r.at !== 'number') continue;
      out[k] = {
        chapter_id: r.chapter_id,
        n: typeof r.n === 'number' ? r.n : null,
        m: typeof r.m === 'number' ? r.m : null,
        at: r.at,
      };
    }
    return out;
  } catch {
    return {};
  }
}

export function recordChapter(
  all: LastChapters,
  bookId: string,
  chapters: Entry[],
  chapterId: string,
  now: number = Date.now(),
): LastChapters {
  const pos = chapterPosition(chapters, chapterId);
  const prev = all[bookId];
  return {
    ...all,
    [bookId]: {
      chapter_id: chapterId,
      n: pos ? pos.n : prev?.n ?? null,
      m: pos ? pos.m : prev?.m ?? null,
      at: now,
    },
  };
}

export function shelfNote(entry: LastChapters[string] | undefined): string {
  if (!entry) return 'New';
  const { n, m } = entry;
  if (n == null || m == null) return 'New';
  return Number.isInteger(n) && Number.isInteger(m) && n >= 1 && n <= m ? `Chapter ${n} of ${m}` : 'New';
}

export function resumeChapterId(entry: LastChapters[string] | undefined, chapters: Entry[]): string | null {
  if (entry && chapters.some((c) => c.id === entry.chapter_id)) return entry.chapter_id;
  // A gone chapter opens the first real chapter, not a cover or contents page.
  const first = chapters.find((c) => c.kind == null || c.kind === 'chapter') ?? chapters[0];
  return first ? first.id : null;
}

function clamp(s: string, max: number): string {
  return s.length > max ? `${s.slice(0, max - 1).trimEnd()}…` : s;
}

/** The full title is shown; 200 chars is only a safety cap for absurd input. */
export function coverText(title: string, author: string): { title: string; author: string } {
  return { title: title.slice(0, 200), author: clamp(author, 40) };
}

/** Cover title size in px: longer titles step down so they fit inside the gold frame. */
export function titleFontSize(title: string): number {
  const n = title.length;
  if (n <= 40) return 12;
  if (n <= 60) return 10.5;
  if (n <= 85) return 9.5;
  return 8.5;
}

/** Rough line count for a greedy word wrap at 0.54 x font size per character. Guards the layout budget; the browser measures the real fit. */
export function estimateTitleLines(title: string, fontPx: number, boxWidthPx: number): number {
  const perLine = Math.max(1, Math.floor(boxWidthPx / (0.54 * fontPx)));
  let lines = 0;
  let cur = 0;
  for (let word of title.split(/\s+/).filter(Boolean)) {
    while (word.length > perLine) {
      if (cur) { lines += 1; cur = 0; }
      lines += 1;
      word = word.slice(perLine);
    }
    if (cur === 0) cur = word.length;
    else if (cur + 1 + word.length <= perLine) cur += 1 + word.length;
    else { lines += 1; cur = word.length; }
  }
  return cur ? lines + 1 : lines;
}

export function latestEntry(all: LastChapters, bookIds: string[]): string | null {
  let best: string | null = null;
  for (const id of bookIds) {
    const e = all[id];
    if (e && (best === null || e.at > all[best].at)) best = id;
  }
  return best;
}

