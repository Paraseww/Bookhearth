/**
 * Highlights and chapter notes (user, 2026-12-05: "like kindle … highlight the important parts of the book", four
 * colours, a note on a highlight, a note per chapter). They live in the book's reading data (`reading.ts` BookSpots)
 * and sync with it; the account merges them with the same rules (backend `reading_merge`).
 *
 * A highlight's place is a block index and a character offset in that block's plain text, at both ends. When the
 * chapter text changes (fixes), it is found again by its quote; when the quote is gone, it is listed but not drawn.
 */
import type { BookSpots, Spots } from './reading.ts';

export const HIGHLIGHT_COLORS = ['yellow', 'green', 'blue', 'pink'] as const;
export type HighlightColor = (typeof HIGHLIGHT_COLORS)[number];

/** Highlight fills: soft in Cream and Sepia, deep in Night, so the page text stays readable (4.5:1) on all of them. */
export const HIGHLIGHT_FILLS: Record<'light' | 'dark', Record<HighlightColor, string>> = {
  light: { yellow: '#F7E3A5', green: '#CFE3C2', blue: '#C9DDF2', pink: '#F2CFD8' },
  dark: { yellow: '#5A4A1E', green: '#2F4A2C', blue: '#24405E', pink: '#5A2E3C' },
};

export const MAX_QUOTE = 1000;
export const MAX_NOTE = 5000;
export const MAX_HIGHLIGHTS = 2000;
const MAX_HL_TOMBSTONES = 200;
const ID = /^[a-z0-9-]{8,40}$/;

export interface Place {
  para: number;
  off: number;
}
export interface Highlight {
  id: string;
  chapter_id: string;
  from: Place;
  to: Place;
  /** The highlighted words (cut at 1,000 characters). */
  text: string;
  color: HighlightColor;
  note?: string;
  at: number;
}
export interface ChapterNote {
  text: string;
  at: number;
}
export interface HighlightTombstone {
  id: string;
  at: number;
}

const num = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

function parsePlace(v: unknown): Place | undefined {
  if (!v || typeof v !== 'object') return undefined;
  const r = v as Record<string, unknown>;
  if (!num(r.para) || !num(r.off) || r.para < 0 || r.off < 0) return undefined;
  return { para: Math.floor(r.para), off: Math.floor(r.off) };
}

export function parseHighlight(v: unknown): Highlight | undefined {
  if (!v || typeof v !== 'object') return undefined;
  const r = v as Record<string, unknown>;
  if (typeof r.id !== 'string' || !ID.test(r.id) || typeof r.chapter_id !== 'string' || !r.chapter_id) return undefined;
  if (typeof r.text !== 'string' || !num(r.at) || !HIGHLIGHT_COLORS.includes(r.color as HighlightColor)) return undefined;
  const from = parsePlace(r.from);
  const to = parsePlace(r.to);
  if (!from || !to) return undefined;
  const h: Highlight = { id: r.id, chapter_id: r.chapter_id, from, to, text: r.text.slice(0, MAX_QUOTE), color: r.color as HighlightColor, at: r.at };
  if (typeof r.note === 'string' && r.note) h.note = r.note.slice(0, MAX_NOTE);
  return h;
}

export function parseHighlightTombstone(v: unknown): HighlightTombstone | undefined {
  if (!v || typeof v !== 'object') return undefined;
  const r = v as Record<string, unknown>;
  return typeof r.id === 'string' && ID.test(r.id) && num(r.at) ? { id: r.id, at: r.at } : undefined;
}

export function parseNotes(v: unknown): Record<string, ChapterNote> | undefined {
  if (!v || typeof v !== 'object' || Array.isArray(v)) return undefined;
  const out: Record<string, ChapterNote> = {};
  for (const [k, n] of Object.entries(v as Record<string, unknown>)) {
    if (!k || !n || typeof n !== 'object') continue;
    const r = n as Record<string, unknown>;
    if (typeof r.text === 'string' && num(r.at)) out[k] = { text: r.text.slice(0, MAX_NOTE), at: r.at };
  }
  return Object.keys(out).length ? out : undefined;
}

/** Reads the three fields from saved data onto an entry (bad items are dropped, missing fields stay missing). */
export function readAnnotations(r: Record<string, unknown>, entry: BookSpots): void {
  const highlights = (Array.isArray(r.highlights) ? r.highlights : []).map(parseHighlight).filter((h): h is Highlight => !!h);
  if (highlights.length) entry.highlights = highlights;
  const removed = (Array.isArray(r.hl_removed) ? r.hl_removed : [])
    .map(parseHighlightTombstone)
    .filter((t): t is HighlightTombstone => !!t);
  if (removed.length) entry.hl_removed = removed;
  const notes = parseNotes(r.notes);
  if (notes) entry.notes = notes;
}

export function newHighlightId(): string {
  const c = globalThis.crypto;
  const rand = c?.randomUUID ? c.randomUUID().replace(/-/g, '').slice(0, 16) : Math.random().toString(36).slice(2, 18);
  return `hl-${rand.toLowerCase().padEnd(8, '0')}`;
}

// ---- Places in a chapter's blocks ----

function starts(blocks: string[]): number[] {
  const out: number[] = [];
  let at = 0;
  for (const b of blocks) {
    out.push(at);
    at += b.length + 1; // blocks are joined with "\n"
  }
  return out;
}

function clamp(blocks: string[], p: Place): Place {
  if (p.para < 0) return { para: 0, off: 0 };
  if (p.para >= blocks.length) return { para: blocks.length - 1, off: blocks[blocks.length - 1].length };
  return { para: p.para, off: Math.min(Math.max(0, p.off), blocks[p.para].length) };
}

function toPlace(blocks: string[], abs: number): Place {
  const s = starts(blocks);
  let i = 0;
  while (i + 1 < s.length && s[i + 1] <= abs) i += 1;
  return { para: i, off: Math.min(abs - s[i], blocks[i].length) };
}

/** A selection as a highlight's place and quote: ordered, clamped to the chapter, spaces at the ends left out. */
export function selectionAnchor(blocks: string[], start: Place, end: Place): { from: Place; to: Place; text: string } | null {
  if (blocks.length === 0) return null;
  const joined = blocks.join('\n');
  const s = starts(blocks);
  let [a, b] = [clamp(blocks, start), clamp(blocks, end)];
  if (a.para > b.para || (a.para === b.para && a.off > b.off)) [a, b] = [b, a];
  let from = s[a.para] + a.off;
  let to = s[b.para] + b.off;
  while (from < to && /\s/.test(joined[from])) from += 1;
  while (to > from && /\s/.test(joined[to - 1])) to -= 1;
  if (from >= to) return null;
  return { from: toPlace(blocks, from), to: toPlace(blocks, to), text: joined.slice(from, to).slice(0, MAX_QUOTE) };
}

/** Where a highlight is drawn now: at its saved place when the words there are still the same, else at its quote. */
export function placeHighlight(blocks: string[], h: Highlight): { from: Place; to: Place } | null {
  if (blocks.length === 0 || !h.text) return null;
  const joined = blocks.join('\n');
  const s = starts(blocks);
  if (h.from.para < blocks.length && h.to.para < blocks.length) {
    const from = s[h.from.para] + h.from.off;
    const to = s[h.to.para] + h.to.off;
    if (from < to && joined.slice(from, to).slice(0, MAX_QUOTE) === h.text) return { from: h.from, to: h.to };
  }
  // The words moved (text fixed): the copy of the quote nearest to where it was, not simply the first one.
  const was = s[Math.min(h.from.para, blocks.length - 1)] + h.from.off;
  let best = -1;
  for (let i = joined.indexOf(h.text); i >= 0; i = joined.indexOf(h.text, i + 1)) {
    if (best < 0 || Math.abs(i - was) < Math.abs(best - was)) best = i;
  }
  if (best < 0) return null;
  return { from: toPlace(blocks, best), to: toPlace(blocks, best + h.text.length) };
}

/** Whether a point (a tap) lies inside the boxes of a highlight's words. */
export function pointInRects(rects: ArrayLike<{ left: number; right: number; top: number; bottom: number }>, x: number, y: number): boolean {
  for (let i = 0; i < rects.length; i++) {
    const r = rects[i];
    if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return true;
  }
  return false;
}

/** Two selection bars are the same when they cover the same words at (about) the same screen spot. */
export function sameSelectionBar(
  a: { from: Place; to: Place; text: string; x: number; y: number } | null,
  b: { from: Place; to: Place; text: string; x: number; y: number },
): boolean {
  if (!a) return false;
  const same = (p: Place, q: Place) => p.para === q.para && p.off === q.off;
  return same(a.from, b.from) && same(a.to, b.to) && Math.round(a.x) === Math.round(b.x) && Math.round(a.y) === Math.round(b.y);
}

/** This chapter's highlights in reading order, each with where it is drawn (null: the words are gone, listed last). */
export function chapterHighlights(
  all: Highlight[] | undefined,
  chapterId: string,
  blocks: string[],
): { h: Highlight; at: { from: Place; to: Place } | null }[] {
  const out = (all ?? []).filter((h) => h.chapter_id === chapterId).map((h) => ({ h, at: placeHighlight(blocks, h) }));
  const key = (x: (typeof out)[number]) => (x.at ? x.at.from.para * 1e7 + x.at.from.off : Number.MAX_SAFE_INTEGER);
  return out.sort((x, y) => key(x) - key(y) || x.h.at - y.h.at);
}

// ---- Changes ----

const entryOf = (all: Spots, bookId: string): BookSpots => all[bookId] ?? { best: 0 };

export function addHighlight(all: Spots, bookId: string, h: Highlight): Spots {
  const prev = entryOf(all, bookId);
  const highlights = [...(prev.highlights ?? []).filter((x) => x.id !== h.id), h].slice(-MAX_HIGHLIGHTS);
  return { ...all, [bookId]: { ...prev, highlights } };
}

/** A new colour and/or note (an empty note removes it); the highlight becomes the newest copy. */
export function updateHighlight(
  all: Spots,
  bookId: string,
  id: string,
  change: { color?: HighlightColor; note?: string },
  now: number = Date.now(),
): Spots {
  const prev = entryOf(all, bookId);
  const highlights = (prev.highlights ?? []).map((h) => {
    if (h.id !== id) return h;
    const next: Highlight = { ...h, at: now };
    if (change.color) next.color = change.color;
    if (change.note !== undefined) {
      const note = change.note.slice(0, MAX_NOTE);
      if (note.trim()) next.note = note;
      else delete next.note;
    }
    return next;
  });
  return { ...all, [bookId]: { ...prev, highlights } };
}

export function removeHighlight(all: Spots, bookId: string, id: string, now: number = Date.now()): Spots {
  const prev = entryOf(all, bookId);
  const hl_removed = [...(prev.hl_removed ?? []).filter((t) => t.id !== id), { id, at: now }].slice(-MAX_HL_TOMBSTONES);
  return { ...all, [bookId]: { ...prev, highlights: (prev.highlights ?? []).filter((h) => h.id !== id), hl_removed } };
}

export function setChapterNote(all: Spots, bookId: string, chapterId: string, text: string, now: number = Date.now()): Spots {
  const prev = entryOf(all, bookId);
  return { ...all, [bookId]: { ...prev, notes: { ...(prev.notes ?? {}), [chapterId]: { text: text.slice(0, MAX_NOTE), at: now } } } };
}

// ---- Merging two copies (same rules as the account) ----

const newer = <T extends { at: number }>(a: T | undefined, b: T): T => (a && a.at >= b.at ? a : b);

export function mergeAnnotations(
  a: { highlights?: Highlight[]; hl_removed?: HighlightTombstone[]; notes?: Record<string, ChapterNote> },
  b: { highlights?: Highlight[]; hl_removed?: HighlightTombstone[]; notes?: Record<string, ChapterNote> },
): { highlights: Highlight[]; hl_removed: HighlightTombstone[]; notes: Record<string, ChapterNote> } {
  const removed = new Map<string, HighlightTombstone>();
  for (const t of [...(a.hl_removed ?? []), ...(b.hl_removed ?? [])]) removed.set(t.id, newer(removed.get(t.id), t));
  const highlights = new Map<string, Highlight>();
  for (const h of [...(a.highlights ?? []), ...(b.highlights ?? [])]) highlights.set(h.id, newer(highlights.get(h.id), h));
  const kept = [...highlights.values()]
    .filter((h) => {
      const t = removed.get(h.id);
      return !t || h.at > t.at;
    })
    .sort((x, y) => x.at - y.at)
    .slice(-MAX_HIGHLIGHTS);
  const notes: Record<string, ChapterNote> = { ...(a.notes ?? {}) };
  for (const [k, n] of Object.entries(b.notes ?? {})) notes[k] = newer(notes[k], n);
  return {
    highlights: kept,
    hl_removed: [...removed.values()].sort((x, y) => x.at - y.at).slice(-MAX_HL_TOMBSTONES),
    notes,
  };
}

/** In a highlight's note box, Enter saves (user, 2026-12-05); Shift+Enter makes a new line; not while composing. */
export function savesNote(e: { key: string; shiftKey: boolean; isComposing: boolean }): boolean {
  return e.key === 'Enter' && !e.shiftKey && !e.isComposing;
}
