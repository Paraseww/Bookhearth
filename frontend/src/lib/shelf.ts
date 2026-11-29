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

/** Shelf wood: front edge, top surface, grain lines. The same in every theme. */
export const WOOD = '#B98A5A';
export const WOOD_LIGHT = '#D2AA7A';
export const WOOD_GRAIN = '#8E6339';

/** How a book sits on the shelf: size in px, turn (rotateY) and lean (rotate) in deg. */
export interface BookPose { width: number; height: number; turn: number; lean: number; lying: boolean }

/** Pose size limits in px. The smallest pose still fits a long title; larger titles grow the pose (see bookPose). */
export const POSE_MIN_W = 104;
export const POSE_MAX_W = 116;
export const POSE_MIN_H = 150;
export const POSE_MAX_H = 164;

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

/** A lying book's spine: pose width + 20 long; the standing height becomes a 20-28px thickness. */
export const LYING_EXTRA = 20;
/** Width of the cream page block at a lying book's right end, the title's inset from each spine end, and the outline. */
export const LYING_PAGES = 12;
export const SPINE_TITLE_INSET = 11;
export const SPINE_BORDER = 1.2;
/** Left offsets of the books in a stack, top to bottom. */
export const STACK_OFFSETS: readonly number[] = [0, 6, 2];

export function lyingSpine(pose: Pick<BookPose, 'width' | 'height'>): { length: number; thickness: number } {
  const span = POSE_MAX_H - POSE_MIN_H;
  return {
    length: pose.width + LYING_EXTRA,
    thickness: Math.round(20 + ((Math.min(POSE_MAX_H, Math.max(POSE_MIN_H, pose.height)) - POSE_MIN_H) * 8) / span),
  };
}

/** Room for the spine title on a spine of this length, assuming the widest stack offset. */
export function titleBoxWidth(spineLengthPx: number): number {
  const offset = Math.max(...STACK_OFFSETS);
  return spineLengthPx - offset - (LYING_PAGES - 1) - 2 * SPINE_TITLE_INSET - 2 * SPINE_BORDER;
}

/** True when the title fits one line on the spine at 8px or more (about 0.5em per character, with a margin). */
export function fitsSpine(title: string, spineLengthPx: number): boolean {
  return title.length * 0.5 * 8 <= titleBoxWidth(spineLengthPx);
}

/** Hard cap on a lying book's title; it must also fit the shortest spine. */
export const LYING_TITLE_MAX = 20;

export function bookPose(bookId: string, title: string): BookPose {
  let width = POSE_MIN_W + (hash(`width:${bookId}`) % (POSE_MAX_W - POSE_MIN_W + 1));
  // Height follows width (ratio 1.36 to 1.50) so every face stays book-shaped.
  const ratio = 1.36 + (hash(`height:${bookId}`) % 15) / 100;
  let height = Math.min(POSE_MAX_H, Math.max(POSE_MIN_H, Math.round(width * ratio)));
  // A title too long for this cover grows the book toward the largest pose until it fits at 7px.
  const w0 = width;
  const h0 = height;
  for (let t = 1; t <= 10 && !titleFits(title.slice(0, 200), width, height); t++) {
    width = Math.round(w0 + ((POSE_MAX_W - w0) * t) / 10);
    height = Math.round(h0 + ((POSE_MAX_H - h0) * t) / 10);
  }
  const turn = -34 + (hash(`turn:${bookId}`) % 17);
  const lean = hash(`lean:${bookId}`) % 6 === 0 ? -8 : 0;
  const lying =
    title.length <= LYING_TITLE_MAX &&
    fitsSpine(title, POSE_MIN_W + LYING_EXTRA) &&
    hash(`lying:${bookId}`) % 5 === 0;
  return { width, height, turn, lean, lying };
}

export type Slot = { kind: 'stand'; id: string } | { kind: 'stack'; ids: string[] };

/** One plank's books as slots: consecutive lying books share a stack (at most 3); a plank is never only one stack. */
export function arrangePlank(ids: string[], lying: boolean[]): Slot[] {
  const lies = ids.map((_, i) => lying[i] === true);
  if (lies.length && lies.every(Boolean)) lies[0] = false;
  const slots: Slot[] = [];
  ids.forEach((id, i) => {
    const last = slots[slots.length - 1];
    if (!lies[i]) slots.push({ kind: 'stand', id });
    else if (last?.kind === 'stack' && last.ids.length < 3) last.ids.push(id);
    else slots.push({ kind: 'stack', ids: [id] });
  });
  return slots;
}

/** The whole shelf as planks of at most `columns` slots, books kept in order. */
export function arrangeShelf(ids: string[], lying: boolean[], columns: number): Slot[][] {
  const planks: Slot[][] = [];
  let start = 0;
  while (start < ids.length) {
    let end = start + 1;
    while (end < ids.length && arrangePlank(ids.slice(start, end + 1), lying.slice(start, end + 1)).length <= columns) end += 1;
    planks.push(arrangePlank(ids.slice(start, end), lying.slice(start, end)));
    start = end;
  }
  return planks;
}

/** A standing book leans on its left neighbour only when that neighbour is a standing book. */
export function leanFor(slotIndex: number, prevKind: Slot['kind'] | null, lean: number): number {
  return slotIndex === 0 || prevKind !== 'stand' ? 0 : lean;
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

/** Books per plank: 4 from 1024px, 3 from 640px, 2 below. */
export function columnsFor(width: number): number {
  if (width >= 1024) return 4;
  if (width >= 640) return 3;
  return 2;
}

export function latestEntry(all: LastChapters, bookIds: string[]): string | null {
  let best: string | null = null;
  for (const id of bookIds) {
    const e = all[id];
    if (e && (best === null || e.at > all[best].at)) best = id;
  }
  return best;
}

