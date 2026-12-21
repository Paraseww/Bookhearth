// Pure helpers for the bookshelf: cover colours, reading position, continue line.
// No React, DOM or localStorage here: callers pass raw strings.
import { contrastRatio } from './theme.ts';

/** White of the cover title and author; it reads at 3:1 or more (large bold text) on every cover colour. */
export const COVER_TEXT = '#FFFFFF';
/** Gold of the bands on the spine side (decorative). */
export const COVER_GOLD = '#D9B45E';

/**
 * The 24 soft cover colours of the simple flat covers (user, 2026-12-05, option A2: a photo of plain flat covers, "the
 * colors also mind relaxing"): soft hues, each just deep enough for white titles at 3:1. Every book gets its own one.
 */
export const COVER_PALETTE: readonly { name: string; bg: string; text: string }[] = ([
  ['coral', '#CC7D78'], ['salmon', '#C7816B'], ['apricot', '#C1855C'], ['peach', '#BC884D'], ['honey', '#B28D43'], ['mustard', '#A79140'], ['olive', '#949739'], ['pistachio', '#7D9D3C'], ['leaf', '#58A43E'], ['mint', '#3FA658'], ['jade', '#3EA479'], ['sea green', '#3EA389'], ['teal', '#3DA197'], ['lagoon', '#409FAA'], ['sky', '#549BBE'], ['cornflower', '#6B96C7'], ['periwinkle', '#7C91CD'], ['iris', '#8C8CD3'], ['lavender', '#9D86D1'], ['orchid', '#B37ECE'], ['mauve', '#CA72CA'], ['pink', '#CB77AC'], ['rose', '#CC7A95'], ['raspberry', '#CD7B86'],
] as const).map(([name, bg]) => ({ name, bg, text: COVER_TEXT }));

/** A stable 32-bit hash of a string (FNV-1a), used to give each book its own colour and marbling. */
export function hashId(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export type CoverStyle = { bg: string; text: string };

/** Hex of an HSL colour (h in degrees, s and l in 0..1). */
function hslHex(h: number, s: number, l: number): string {
  const k = (n: number) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n: number) => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
  return `#${[0, 8, 4].map((n) => Math.round(f(n) * 255).toString(16).padStart(2, '0')).join('').toUpperCase()}`;
}

/**
 * The k-th extra colour for shelves with more books than the palette: hues spread by the golden angle, soft like it
 * (saturation 0.45), each as light as white lettering allows at 3:1.
 */
function extraColour(k: number): string {
  const hue = (k * 137.508 + 11) % 360;
  let lo = 0.2;
  let hi = 0.9;
  for (let i = 0; i < 24; i++) {
    const mid = (lo + hi) / 2;
    if (contrastRatio(COVER_TEXT, hslHex(hue, 0.45, mid)) >= 3.1) lo = mid;
    else hi = mid;
  }
  return hslHex(hue, 0.45, lo);
}

/**
 * Cover colour per book; `bookIds` in shelf order (newest first). Every book on the shelf gets its own colour (user rule):
 * books are coloured oldest first, each taking its hash's palette colour or the next free one, and once the palette is
 * used up, extra muted colours. So a new book never changes the colours of the books already there. Same ids, same colours.
 */
export function shelfStyles(bookIds: string[]): CoverStyle[] {
  const used = new Set<string>();
  const out: CoverStyle[] = new Array(bookIds.length);
  let extra = 0;
  for (let i = bookIds.length - 1; i >= 0; i--) {
    let bg: string | null = null;
    const start = hashId(bookIds[i]) % COVER_PALETTE.length;
    for (let j = 0; j < COVER_PALETTE.length && bg === null; j++) {
      const c = COVER_PALETTE[(start + j) % COVER_PALETTE.length].bg;
      if (!used.has(c)) bg = c;
    }
    while (bg === null) {
      const c = extraColour(extra++);
      if (!used.has(c)) bg = c;
    }
    used.add(bg);
    out[i] = { bg, text: COVER_TEXT };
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

/**
 * How far right of its box a standing (turned) book's page edges show. Measured: 142.2px at 148 wide, 126.4 at 132,
 * 106.9 at 112.
 */
export function turnReach(w: number): number {
  return Math.round(w * 0.958);
}

/**
 * How many books a ledge `ledgeWidth` px wide holds (packed `bookStep` apart, always at least one), and the step that
 * spreads a full row so its last book's page edges end exactly at the ledge's right end (user, 2026-12-21). The first
 * book is pulled left by `turnInset`, so its spine starts at the ledge's left end.
 */
/**
 * How long a ledge that is not full is: it ends where its last item ends, so the shelf grows as books arrive (user,
 * 2026-12-21). Each item takes its slot width; a first book is pulled left by `inset`; the "+" (not a book) after
 * something else keeps `addGap` px of space before it.
 */
export function rowLength(items: { width: number; book: boolean }[], inset: number, addGap: number): number {
  return items.reduce((sum, it, i) => sum + it.width + (i === 0 ? (it.book ? -inset : 0) : it.book ? 0 : addGap), 0);
}

export function ledgeRow(ledgeWidth: number, w: number): { perLedge: number; fullStep: number } {
  const span = ledgeWidth + turnInset(w) - turnReach(w);
  const perLedge = Math.max(1, Math.floor(span / bookStep(w)) + 1);
  return { perLedge, fullStep: perLedge > 1 ? span / (perLedge - 1) : bookStep(w) };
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

/** Where the title sits on a flat cover, as fractions of the face: top-left, clear of the two spine lines. */
export const COVER_TITLE_BOX = { left: 0.16, right: 0.08, top: 0.08, bottom: 0.075 } as const;
/** Line height of the cover title. */
export const TITLE_LINE_HEIGHT = 1.05;
/** Smallest title size in px; titles never shrink below it. */
export const TITLE_MIN_PX = 7;
/** Least space between the title and the author line (or the progress ring) below it. */
export const TITLE_GAP_PX = 8;
/** Height of the author line on the smallest book (9px x 1.2); it scales with the book's width. */
export const AUTHOR_PX = 10.8;

/** The progress ring on a started book: its diameter as a share of the book's width. */
export const RING_SHARE = 0.3;
/** Space between the title and the ring, and between the ring and the author line. */
export const RING_GAP_PX = 6;

/**
 * Where the progress ring sits on a cover of this size, in px from the face's top-left: bottom-left, just above the
 * author line, in the part of the book the next one on a packed shelf never covers.
 */
export function ringBox(width: number, height: number): { left: number; top: number; size: number } {
  const size = Math.round(width * RING_SHARE);
  const authorTop = height * (1 - COVER_TITLE_BOX.bottom) - AUTHOR_PX * (width / bookSize(0).w);
  return { left: Math.round(width * COVER_TITLE_BOX.left), top: Math.round(authorTop - RING_GAP_PX - size), size };
}

/** The room the title gets, in px: down to the author line, or on a started book down to the ring. */
export function coverTitleBox(width: number, height: number, ring = false): { width: number; height: number } {
  const b = COVER_TITLE_BOX;
  const top = height * b.top;
  const bottom = ring
    ? ringBox(width, height).top - RING_GAP_PX
    // The author line grows with the book (the cover scales its 9px size by width / smallest width); the gap does not.
    : height * (1 - b.bottom) - AUTHOR_PX * (width / bookSize(0).w) - TITLE_GAP_PX;
  return { width: width * (1 - b.left - b.right), height: bottom - top };
}

/** True when the whole title, as written, fits the title box at `px` (by the greedy word-wrap estimate). */
export function titleFits(title: string, width: number, height: number, px: number = TITLE_MIN_PX, ring = false): boolean {
  const box = coverTitleBox(width, height, ring);
  return estimateTitleLines(title, px, box.width) * TITLE_LINE_HEIGHT * px <= box.height;
}

/** The shelf as ledges of `perLedge` books, in order. */
export function chunkShelf(ids: string[], perLedge: number): string[][] {
  const ledges: string[][] = [];
  for (let i = 0; i < ids.length; i += perLedge) ledges.push(ids.slice(i, i + perLedge));
  return ledges;
}

type Entry = { id: string; kind?: string | null; chapter_number?: number | null; title?: string | null };

/**
 * Where a chapter sits, as "chapter n of m". When the book numbers its chapters, n is the book's own number and m the
 * highest one (a Preface or Introduction before Chapter 1 is not counted). Unnumbered sections in such a book, and
 * front or back matter, give null. A book with no numbers at all counts its chapter sections in order.
 */
export function chapterPosition(chapters: Entry[], chapterId: string): { n: number; m: number } | null {
  const narrated = chapters.filter((c) => c.kind == null || c.kind === 'chapter');
  const numbers = narrated.map((c) => c.chapter_number).filter((x): x is number => typeof x === 'number' && x >= 1);
  if (numbers.length) {
    const c = narrated.find((x) => x.id === chapterId);
    return c && typeof c.chapter_number === 'number' && c.chapter_number >= 1 ? { n: c.chapter_number, m: Math.max(...numbers) } : null;
  }
  const i = narrated.findIndex((c) => c.id === chapterId);
  return i >= 0 ? { n: i + 1, m: narrated.length } : null;
}

export const LAST_CHAPTER_KEY = 'echo_last_chapter_v1';

/** Per book: the last opened section, its chapter n of m, or (for an unnumbered section such as a Preface) its title. */
export type LastChapters = Record<string, { chapter_id: string; n: number | null; m: number | null; title: string | null; at: number }>;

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
        title: typeof r.title === 'string' && r.title.trim() ? r.title : null,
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
  const section = chapters.find((c) => c.id === chapterId);
  const narrated = section != null && (section.kind == null || section.kind === 'chapter');
  // A numbered chapter saves its number; an unnumbered narrated section (Preface) its title; front/back matter keeps the last.
  const keep = !pos && !narrated;
  return {
    ...all,
    [bookId]: {
      chapter_id: chapterId,
      n: pos ? pos.n : keep ? prev?.n ?? null : null,
      m: pos ? pos.m : keep ? prev?.m ?? null : null,
      title: pos ? null : keep ? prev?.title ?? null : section?.title?.trim() || null,
      at: now,
    },
  };
}

export function shelfNote(entry: LastChapters[string] | undefined): string {
  if (!entry) return 'New';
  const { n, m } = entry;
  if (n != null && m != null && Number.isInteger(n) && Number.isInteger(m) && n >= 1 && n <= m) return `Chapter ${n} of ${m}`;
  return entry.title ?? 'New';
}

/** The continue line's place in the book: "Chapter 11", a section name such as "Preface", or nothing. */
export function continueLabel(entry: LastChapters[string] | undefined): string {
  const note = shelfNote(entry);
  if (note === 'New') return '';
  return note.startsWith('Chapter ') && entry?.n != null && entry.title == null ? `Chapter ${entry.n}` : note;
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
  if (n <= 20) return 17;
  if (n <= 40) return 14;
  if (n <= 60) return 12;
  if (n <= 85) return 10.5;
  return 9;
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
/** Smallest title size of all: only for the longest titles on the smallest started books (e.g. 200 capitals). */
export const TITLE_LAST_MIN_PX = 4.5;
export type RescueStep = 'tiny' | 'tinier' | 'break';

/**
 * What a cover tries, in order, when its title still overflows at the 7px floor: allow 5.5px, then 4.5px, and only then
 * let a word too wide for the label break.
 */
export function rescueSteps(): RescueStep[] {
  return ['tiny', 'tinier', 'break'];
}

/** The smallest title size, and whether words may break, after a cover's first `n` rescue steps. */
export function applyRescue(n: number): { minPx: number; breakWords: boolean } {
  const taken = rescueSteps().slice(0, n);
  const minPx = taken.includes('tinier') ? TITLE_LAST_MIN_PX : taken.includes('tiny') ? TITLE_RESCUE_MIN_PX : TITLE_MIN_PX;
  return { minPx, breakWords: taken.includes('break') };
}

export function latestEntry(all: LastChapters, bookIds: string[]): string | null {
  let best: string | null = null;
  for (const id of bookIds) {
    const e = all[id];
    if (e && (best === null || e.at > all[best].at)) best = id;
  }
  return best;
}


/**
 * How far right of its box a standing book's spine shows: books are turned (rotateY(-38deg) under perspective 900),
 * which pulls their left edge in. Measured: 11.2px at 148 wide, 9.9 at 132, 8.1 at 112. The shelf pulls its first
 * book left by this much, so the spine lines up with the shelf's start (user, 2026-12-20).
 */
export function turnInset(bookWidth: number): number {
  return Math.round(bookWidth * 0.075);
}
