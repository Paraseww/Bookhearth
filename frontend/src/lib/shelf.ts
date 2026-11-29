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

/** About 1 book in 6 leans on the shelf. */
export function leans(bookId: string): boolean {
  return hash(`lean:${bookId}`) % 6 === 0;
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

export function coverText(title: string, author: string): { title: string; author: string } {
  return { title: clamp(title, 60), author: clamp(author, 28) };
}

export function latestEntry(all: LastChapters, bookIds: string[]): string | null {
  let best: string | null = null;
  for (const id of bookIds) {
    const e = all[id];
    if (e && (best === null || e.at > all[best].at)) best = id;
  }
  return best;
}

/** Greedy word wrap for a cover: at most `maxLines` lines of `maxChars`; the last line gets an ellipsis if cut. */
export function wrapLines(text: string, maxChars: number, maxLines: number): string[] {
  const lines: string[] = [];
  let cur = '';
  let cut = false;
  for (let word of text.split(/\s+/).filter(Boolean)) {
    if (word.length > maxChars) word = `${word.slice(0, maxChars - 1)}…`;
    const next = cur ? `${cur} ${word}` : word;
    if (next.length <= maxChars) {
      cur = next;
    } else if (lines.length + 1 < maxLines) {
      lines.push(cur);
      cur = word;
    } else {
      cut = true;
      break;
    }
  }
  if (cur) lines.push(cur);
  if (cut) {
    const last = lines[lines.length - 1];
    lines[lines.length - 1] = last.length >= maxChars ? `${last.slice(0, maxChars - 1)}…` : `${last}…`;
  }
  return lines;
}
