// Pure helpers for the bookshelf: cover colours, reading position, continue line.
// No React, DOM or localStorage here: callers pass raw strings.

/**
 * The 12 cover colours (user's pick), each with its own text colour: warm gold or cream on the dark leathers, ink on the
 * light ones. Terracotta (#B5654E) and ochre (#A8742A) were darkened with their hue kept (RGB x0.83 and x0.80) so the
 * cream text reaches 4.5:1 on them (user, 2026-11-30). Frame, ornament, band and spine bands use the text colour.
 */
export const COVER_PALETTE: readonly { name: string; bg: string; text: string }[] = [
  { name: 'oxblood', bg: '#7A2634', text: '#EBCB86' },
  { name: 'teal', bg: '#2C6464', text: '#F3E6B8' },
  { name: 'sand', bg: '#D8C49A', text: '#3A2E24' },
  { name: 'mustard', bg: '#C08A22', text: '#2A1F17' },
  { name: 'navy', bg: '#2F4A6A', text: '#EBCB86' },
  { name: 'sage', bg: '#557043', text: '#FBF1D6' },
  { name: 'terracotta', bg: '#965441', text: '#F3E6B8' },
  { name: 'violet', bg: '#6A5280', text: '#F3E6B8' },
  { name: 'rose', bg: '#C98B8F', text: '#3A2E24' },
  { name: 'ochre', bg: '#865D22', text: '#F3E6B8' },
  { name: 'slate', bg: '#4F5B66', text: '#F3E6B8' },
  { name: 'forest', bg: '#2F4A3C', text: '#EBCB86' },
];

/** The paper title label of the 'label' design and the ink on it. */
export const LABEL_PAPER = '#F3E6C8';
export const LABEL_INK = '#3A2E24';

export type CoverDesign = 'frame' | 'label' | 'corners' | 'halfLeather' | 'band';
export const COVER_DESIGNS: readonly CoverDesign[] = ['frame', 'label', 'corners', 'halfLeather', 'band'];

/**
 * Longest title the half-leather design takes. Its narrow box (about 42px on the smallest book) fits about 130 chars at
 * 7px by the estimate; 100 leaves room for a real font wider than the estimate, since titles must never clip.
 */
export const HALF_LEATHER_MAX_TITLE = 100;
/** Longest author the half-leather design takes: the author wraps to at most 2 lines there, never "…". */
export const HALF_LEATHER_MAX_AUTHOR = 20;
/** Author lines the half-leather design keeps room for (other designs: 1 line, clamped). */
export const HALF_LEATHER_AUTHOR_LINES = 2;

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export type CoverStyle = { bg: string; text: string; design: CoverDesign };

/** Half-leather leaves the title a narrow box; it is used only for titles that fit there at 7px on the smallest book. */
function halfLeatherFits(title: string, author: string): boolean {
  const { w, h } = bookSize(0);
  return title.length <= HALF_LEATHER_MAX_TITLE && titleFits(title, w, h, 'halfLeather') && authorFits(author, w, h, 'halfLeather');
}

/**
 * Cover colour and design per book, in shelf order. Both come from the book id's hash; a book never shares its left
 * neighbour's colour or design (it takes the next one instead). Same order in, same styles out.
 */
export function shelfStyles(bookIds: string[], titles: string[], authors: string[] = []): CoverStyle[] {
  const out: CoverStyle[] = [];
  bookIds.forEach((id, i) => {
    const prev = out[out.length - 1];
    let c = hash(id) % COVER_PALETTE.length;
    if (prev && COVER_PALETTE[c].bg === prev.bg) c = (c + 1) % COVER_PALETTE.length;
    let d = hash(`design:${id}`) % COVER_DESIGNS.length;
    const title = titles[i] ?? '';
    const author = authors[i] ?? '';
    while (COVER_DESIGNS[d] === prev?.design || (COVER_DESIGNS[d] === 'halfLeather' && !halfLeatherFits(title, author))) {
      d = (d + 1) % COVER_DESIGNS.length;
    }
    out.push({ bg: COVER_PALETTE[c].bg, text: COVER_PALETTE[c].text, design: COVER_DESIGNS[d] });
  });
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
 * Where the title area sits on a standing cover, per design, as fractions of the face. The face's left 13% is the
 * darker spine strip. `padX` (fraction of the width) and `padY` (px) are taken inside the area by the label's border
 * and padding or by the band's lines and their gap.
 */
export const COVER_TITLE_BOXES: Record<CoverDesign, {
  left: number; right: number; top: number; bottom: number; padX: number; padY: number;
}> = {
  // Inside the inner frame.
  frame: { left: 0.26, right: 0.14, top: 0.134, bottom: 0.108, padX: 0, padY: 0 },
  // Same place as the frame; the corner pieces sit where the frame's corners would be.
  corners: { left: 0.26, right: 0.14, top: 0.134, bottom: 0.108, padX: 0, padY: 0 },
  // The label may grow to this whole area; 1px border + 4px padding each side (padY 5, padX 3.6% of the width).
  label: { left: 0.2, right: 0.08, top: 0.09, bottom: 0.08, padX: 0.036, padY: 5 },
  // The band's lines run from the spine strip to the cover's edge; the title is inset from both ends.
  band: { left: 0.13, right: 0, top: 0.09, bottom: 0.08, padX: 0.07, padY: 5 },
  // On the leather part only: the marbled paper takes the right 42%.
  halfLeather: { left: 0.17, right: 0.45, top: 0.09, bottom: 0.08, padX: 0, padY: 0 },
};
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

/** Designs that draw the small ornament under the title. */
export function hasOrnament(design: CoverDesign, title: string): boolean {
  return (design === 'frame' || design === 'corners') && showOrnament(title);
}

/** The box the title's text gets, in px, for a cover of this size and design. */
export function coverTitleBox(width: number, height: number, title: string, design: CoverDesign): { width: number; height: number } {
  const b = COVER_TITLE_BOXES[design];
  return {
    width: width * (1 - b.left - b.right - 2 * b.padX),
    height: height * (1 - b.top - b.bottom) - 2 * b.padY - (hasOrnament(design, title) ? ORNAMENT_PX : 0)
      - AUTHOR_PX * (design === 'halfLeather' ? HALF_LEATHER_AUTHOR_LINES : 1),
  };
}

/** True when the half-leather author fits its 2 lines at `px` (other designs keep one clamped line, always true). */
export function authorFits(author: string, width: number, height: number, design: CoverDesign, px: number = TITLE_MIN_PX): boolean {
  if (design !== 'halfLeather') return true;
  const boxWidth = coverTitleBox(width, height, '', design).width;
  return author.length <= HALF_LEATHER_MAX_AUTHOR && estimateTitleLines(author, px, boxWidth) <= HALF_LEATHER_AUTHOR_LINES;
}

/** True when the whole title fits the design's title box at `px` (by the greedy word-wrap estimate). */
export function titleFits(title: string, width: number, height: number, design: CoverDesign, px: number = TITLE_MIN_PX): boolean {
  const box = coverTitleBox(width, height, title, design);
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
export type RescueStep = 'ornament' | 'frame' | 'tiny';

/** Designs whose title box is smaller than the frame's, so a title that overflows there is shown on the frame design. */
const FRAME_FALLBACK: readonly CoverDesign[] = ['halfLeather', 'label', 'band'];

/**
 * What a cover tries, in order, when its title still overflows at the 7px floor: drop the ornament (if shown), show the
 * frame design's box (half-leather, label, band), then allow sizes down to TITLE_RESCUE_MIN_PX.
 */
export function rescueSteps(design: CoverDesign, title: string): RescueStep[] {
  const steps: RescueStep[] = [];
  let d = design;
  if (hasOrnament(d, title)) steps.push('ornament');
  if (FRAME_FALLBACK.includes(d)) {
    steps.push('frame');
    d = 'frame';
    // The frame draws an ornament for short titles; it goes first if it does not fit.
    if (hasOrnament(d, title)) steps.push('ornament');
  }
  steps.push('tiny');
  return steps;
}

/** The design, ornament and smallest size a cover uses after its first `n` rescue steps. */
export function applyRescue(design: CoverDesign, title: string, n: number): { design: CoverDesign; ornament: boolean; minPx: number } {
  const applied = rescueSteps(design, title).slice(0, n);
  const d = applied.includes('frame') ? 'frame' : design;
  return {
    design: d,
    ornament: hasOrnament(d, title) && !applied.includes('ornament'),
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

