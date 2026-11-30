// Pure helpers for the bookshelf: cover colours, reading position, continue line.
// No React, DOM or localStorage here: callers pass raw strings.

/** Gold of the cover lettering; it reads at 4.5:1 or more on every cover colour. */
export const COVER_TEXT = '#EED08A';
/** Gold of the thin rule, the fleurons, the divider and the spine bands (decorative, a little deeper than the lettering). */
export const COVER_GOLD = '#D9B45E';

/**
 * The 12 deep jewel cover colours (user's pick, 2026-11-30, from a photo of gold-tooled cloth covers). Every one takes the
 * same gold lettering. Teal, olive and slate blue are a shade deeper than the photo so the gold stays readable.
 */
export const COVER_PALETTE: readonly { name: string; bg: string; text: string }[] = [
  { name: 'oxblood', bg: '#6E1A24', text: COVER_TEXT },
  { name: 'teal', bg: '#245A57', text: COVER_TEXT },
  { name: 'navy', bg: '#1E2E5A', text: COVER_TEXT },
  { name: 'plum', bg: '#5A2A48', text: COVER_TEXT },
  { name: 'olive', bg: '#4E5A2A', text: COVER_TEXT },
  { name: 'slate blue', bg: '#3E5670', text: COVER_TEXT },
  { name: 'brown', bg: '#7A4E28', text: COVER_TEXT },
  { name: 'bottle green', bg: '#1F3B2C', text: COVER_TEXT },
  { name: 'burgundy', bg: '#5C1F2E', text: COVER_TEXT },
  { name: 'petrol', bg: '#2B4A5E', text: COVER_TEXT },
  { name: 'aubergine', bg: '#4A3A5C', text: COVER_TEXT },
  { name: 'moss', bg: '#3E5A3A', text: COVER_TEXT },
];

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export type CoverStyle = { bg: string; text: string };

/**
 * Cover colour per book, in shelf order, from the book id's hash; a book never shares its left neighbour's colour (it
 * takes the next one instead). Same order in, same colours out.
 */
export function shelfStyles(bookIds: string[]): CoverStyle[] {
  const out: CoverStyle[] = [];
  for (const id of bookIds) {
    const prev = out[out.length - 1];
    let c = hash(id) % COVER_PALETTE.length;
    if (prev && COVER_PALETTE[c].bg === prev.bg) c = (c + 1) % COVER_PALETTE.length;
    out.push({ bg: COVER_PALETTE[c].bg, text: COVER_PALETTE[c].text });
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

/** A site name like "pdfdrive.com" or "www.z-lib.org": a known site ending after the last dot (so "3.12", "v2.0", "Node.js", "ASP.NET" are not), or a leading "www.". */
const SITE_TAG = /^\s*(?:www\.[a-z0-9-]+(?:\.[a-z0-9-]+)*|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|info|me|co|ru|in|us|uk|biz|cc|to|club|xyz|site|online))\s*$/i;

/** An all-capitals ending is a product name (".NET"), not a site. */
const isSiteTag = (t: string) => SITE_TAG.test(t) && !/\.[A-Z]{2,}\s*$/.test(t);

/** The author as readers see it: the backend's "Unknown" placeholder (or nothing) reads "Author unknown". */
export function displayAuthor(raw: string | null | undefined): string {
  const a = (raw ?? '').trim();
  return a && a !== 'Unknown' ? a : 'Author unknown';
}

/** True while some book still waits for Claude to read its cover for the author. */
export function authorPending(books: { author?: string | null; details_checked?: boolean | null }[]): boolean {
  return books.some((b) => !b.details_checked && displayAuthor(b.author) === 'Author unknown');
}

/** The title as readers see it: bracketed site tags like "( Pdfdrive.Com )" dropped, spaces tidied. Never empty. */
export function displayTitle(raw: string): string {
  const out = raw
    .replace(/\(([^()]*)\)|\[([^[\]]*)\]/g, (m, a?: string, b?: string) => (isSiteTag(a ?? b ?? '') ? ' ' : m))
    .replace(/\s+/g, ' ')
    .replace(/ ([.,;:])/g, '$1')
    .trim();
  return out || raw;
}

/**
 * Where the title area sits on a standing cover, as fractions of the face: inside the thin gold rule, right of the
 * darker spine strip (the face's left 13%).
 */
export const COVER_TITLE_BOX = { left: 0.24, right: 0.1, top: 0.1, bottom: 0.09 } as const;
/** Line height of the cover title. */
export const TITLE_LINE_HEIGHT = 1.15;
/** Smallest title size in px; titles never shrink below it. */
export const TITLE_MIN_PX = 7;
/** Height of one fleuron (above the title or below the author): 10px plus 2px margin. */
export const FLEURON_PX = 12;
/** Height of the divider between title and author: 6px plus 4px margin each side. */
export const DIVIDER_PX = 14;
/** Height of the author line on the smallest book (9px x 1.2); it scales with the book's width. */
export const AUTHOR_PX = 10.8;

/** Long titles drop the two fleurons so all their words have room. */
export function showOrnament(title: string): boolean {
  return title.length <= 85;
}

/** The box the title's text gets, in px, for a cover of this size. */
export function coverTitleBox(width: number, height: number, title: string): { width: number; height: number } {
  const b = COVER_TITLE_BOX;
  return {
    width: width * (1 - b.left - b.right),
    // The author line grows with the book (the cover scales its 9px size by width / smallest width); the fleurons and divider do not.
    height: height * (1 - b.top - b.bottom) - (showOrnament(title) ? 2 * FLEURON_PX : 0) - DIVIDER_PX
      - AUTHOR_PX * (width / bookSize(0).w),
  };
}

/** True when the whole title fits the title box at `px` (by the greedy word-wrap estimate). */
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

/** Cover title size in px: longer titles step down so they fit the design's title area (the cover scales it up with the book). */
export function titleFontSize(title: string): number {
  const n = title.length;
  if (n <= 40) return 12;
  if (n <= 60) return 10.5;
  if (n <= 85) return 9.5;
  return 8.5;
}

/** Width of a character in em for the estimate: capitals (Lora ~0.68em) are wider than lowercase and digits (~0.54em). */
function charEm(c: string): number {
  return c !== c.toLowerCase() && c === c.toUpperCase() ? 0.7 : 0.54;
}
const wordEm = (w: string) => Array.from(w).reduce((sum, c) => sum + charEm(c), 0);

/** Rough line count for a greedy word wrap at 0.54em per character (0.70em per capital). Guards the layout budget; the browser measures the real fit. */
export function estimateTitleLines(title: string, fontPx: number, boxWidthPx: number): number {
  const limit = Math.max(0.7, boxWidthPx / fontPx);
  const space = 0.54;
  let lines = 0;
  let cur = 0;
  for (const word of title.split(/\s+/).filter(Boolean)) {
    let w = wordEm(word);
    if (w > limit) {
      // A word wider than a line breaks at the line's end.
      if (cur) { lines += 1; cur = 0; }
      let chunk = 0;
      for (const c of Array.from(word)) {
        const e = charEm(c);
        if (chunk > 0 && chunk + e > limit) { lines += 1; chunk = 0; }
        chunk += e;
      }
      w = chunk;
    }
    if (cur === 0) cur = w;
    else if (cur + space + w <= limit) cur += space + w;
    else { lines += 1; cur = w; }
  }
  return cur ? lines + 1 : lines;
}

/** Smallest title size in px of the last resort, when the title still overflows at TITLE_MIN_PX. */
export const TITLE_RESCUE_MIN_PX = 5.5;
export type RescueStep = 'ornament' | 'tiny';

/** What a cover tries, in order, when its title still overflows at the 7px floor: drop the fleurons (if shown), then allow sizes down to TITLE_RESCUE_MIN_PX. */
export function rescueSteps(title: string): RescueStep[] {
  return showOrnament(title) ? ['ornament', 'tiny'] : ['tiny'];
}

/** Whether the fleurons show, and the smallest title size, after a cover's first `n` rescue steps. */
export function applyRescue(title: string, n: number): { ornament: boolean; minPx: number } {
  const applied = rescueSteps(title).slice(0, n);
  return {
    ornament: showOrnament(title) && !applied.includes('ornament'),
    minPx: applied.includes('tiny') ? TITLE_RESCUE_MIN_PX : TITLE_MIN_PX,
  };
}

export function latestEntry(all: LastChapters, bookIds: string[]): string | null {
  let best: string | null = null;
  for (const id of bookIds) {
    const e = all[id];
    if (e && (best === null || e.at > all[best].at)) best = id;
  }
  return best;
}

