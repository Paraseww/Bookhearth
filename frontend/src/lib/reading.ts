/**
 * Where the reader stopped inside a book: the marks they placed ("I stopped here", all kept and shown), the spot
 * Echo saved while listening, and the block on screen while reading (`here`, saved when scrolling stops). Where the
 * reader is now (see `latestSpot`): Continue goes there and the shelf's ring shows its share (user, 2026-12-05, like
 * Kindle). Only where the reader is now counts: no furthest point is kept (user, 2026-12-06).
 */
import { readAnnotations, type ChapterBubble, type ChapterNote, type Highlight, type HighlightTombstone } from './highlights.ts';

export const SPOTS_KEY = 'echo_reading_spot_v1';

/** Words this long at the start of a paragraph find it again when the text moved a little. */
const SNIPPET_CHARS = 40;
/** A book counts as finished from this share on. */
const FINISHED_PERCENT = 99.5;

export interface Spot {
  chapter_id: string;
  /** Block index in the chapter as the reader shows it. */
  para: number;
  snippet: string;
  /** Share of the book reached at this spot, 0 to 100. */
  percent: number;
  at: number;
  /** Second in the chapter's audio: older listening spots only (no longer saved, ignored for starting). */
  audio_s?: number;
  /** Listening spots: where the spoken word starts in the block's shown text (its text nodes, in order). */
  word?: number;
  /** Listening spots: the voice reached the chapter's end (Continue goes on to the next chapter). */
  done?: boolean;
}

export type SpotKind = 'tick' | 'audio' | 'here';
/** A mark the reader removed, and when: a removal beats an older copy of the mark saved on another device. */
export interface Tombstone {
  chapter_id: string;
  para: number;
  at: number;
}
export interface BookSpots {
  /** The reader's marks, oldest first; at most one per block. */
  marks?: Spot[];
  audio?: Spot;
  /** The block near the top of the screen while reading, saved when scrolling stops. */
  here?: Spot;
  /** When the reader chose "Read again" (ms): progress saved before it no longer counts, on any device. */
  restart?: number;
  removed?: Tombstone[];
  /** The reader's highlights, removed highlights and notes per chapter (`highlights.ts`). */
  highlights?: Highlight[];
  hl_removed?: HighlightTombstone[];
  notes?: Record<string, ChapterNote>;
  /** Notes on chapters, one bubble each, and removed ones. */
  chapter_notes?: ChapterBubble[];
  cn_removed?: HighlightTombstone[];
}
export type Spots = Record<string, BookSpots>;

function parseSpot(v: unknown): Spot | undefined {
  if (!v || typeof v !== 'object') return undefined;
  const r = v as Record<string, unknown>;
  const num = (x: unknown) => typeof x === 'number' && Number.isFinite(x);
  if (typeof r.chapter_id !== 'string' || !num(r.para) || !num(r.percent) || !num(r.at)) return undefined;
  const spot: Spot = {
    chapter_id: r.chapter_id,
    para: Math.max(0, Math.floor(r.para as number)),
    snippet: typeof r.snippet === 'string' ? r.snippet : '',
    percent: Math.min(100, Math.max(0, r.percent as number)),
    at: r.at as number,
  };
  if (num(r.audio_s) && (r.audio_s as number) >= 0) spot.audio_s = r.audio_s as number;
  if (Number.isInteger(r.word) && (r.word as number) >= 0) spot.word = r.word as number;
  if (r.done === true) spot.done = true;
  return spot;
}

/** The whole word at a place in a block's text (letters, digits, inner ' and -), stepping over an opening quote;
 * null on a space or past the end. */
export function wordAround(text: string, at: number): { start: number; end: number } | null {
  const isWord = (c: string | undefined) => !!c && /[\p{L}\p{N}'’\-]/u.test(c);
  if (at < 0 || at >= text.length) return null;
  // A word saved at its opening quote or bracket: step onto its first letter.
  for (let i = 0; i < 3 && at < text.length && !isWord(text[at]) && !/\s/.test(text[at]); i++) at++;
  if (!isWord(text[at])) return null;
  let start = at;
  let end = at;
  while (start > 0 && isWord(text[start - 1])) start--;
  while (end < text.length && isWord(text[end])) end++;
  return { start, end };
}

export function parseTombstone(v: unknown): Tombstone | undefined {
  if (!v || typeof v !== 'object') return undefined;
  const r = v as Record<string, unknown>;
  const num = (x: unknown) => typeof x === 'number' && Number.isFinite(x);
  if (typeof r.chapter_id !== 'string' || !num(r.para) || !num(r.at)) return undefined;
  return { chapter_id: r.chapter_id, para: Math.max(0, Math.floor(r.para as number)), at: r.at as number };
}

export { parseSpot };

export function parseSpots(raw: string | null): Spots {
  if (!raw) return {};
  try {
    const v: unknown = JSON.parse(raw);
    if (!v || typeof v !== 'object' || Array.isArray(v)) return {};
    const out: Spots = {};
    for (const [id, e] of Object.entries(v as Record<string, unknown>)) {
      if (!e || typeof e !== 'object' || Array.isArray(e)) continue;
      const r = e as Record<string, unknown>;
      const entry: BookSpots = {};
      if (typeof r.restart === 'number' && Number.isFinite(r.restart) && r.restart > 0) entry.restart = r.restart;
      // An older save kept a single `tick`.
      const marks = (Array.isArray(r.marks) ? r.marks : [r.tick]).map(parseSpot).filter((m): m is Spot => !!m);
      const audio = parseSpot(r.audio);
      if (marks.length) entry.marks = marks.sort((a, b) => a.at - b.at);
      if (audio) entry.audio = audio;
      const here = parseSpot(r.here);
      if (here) entry.here = here;
      const removed = (Array.isArray(r.removed) ? r.removed : []).map(parseTombstone).filter((t): t is Tombstone => !!t);
      if (removed.length) entry.removed = removed;
      readAnnotations(r, entry);
      out[id] = entry;
    }
    return out;
  } catch {
    return {};
  }
}

const sameBlock = (m: Spot, chapterId: string, para: number) => m.chapter_id === chapterId && m.para === para;

/** Saves the listening spot. */
export function setListenSpot(all: Spots, bookId: string, spot: Spot): Spots {
  return { ...all, [bookId]: { ...all[bookId], audio: spot } };
}

/** Saves the reading spot (the block on screen). */
export function setHereSpot(all: Spots, bookId: string, spot: Spot): Spots {
  const prev = all[bookId] ?? {};
  if (prev.here && prev.here.at > spot.at) return all; // spots carry when they happened: the newer one stays
  return { ...all, [bookId]: { ...prev, here: spot } };
}

/** Adds a mark (it becomes the newest); earlier marks stay. */
export function addMark(all: Spots, bookId: string, spot: Spot): Spots {
  const prev = all[bookId] ?? {};
  const marks = (prev.marks ?? []).filter((m) => !sameBlock(m, spot.chapter_id, spot.para));
  const next: BookSpots = { ...prev, marks: [...marks, spot] };
  const removed = (prev.removed ?? []).filter((t) => !(t.chapter_id === spot.chapter_id && t.para === spot.para));
  if (removed.length) next.removed = removed;
  else delete next.removed;
  return { ...all, [bookId]: next };
}

/** Removes the mark on this block (saved index `para` in that chapter), remembering when (see `Tombstone`). */
export function removeMark(all: Spots, bookId: string, chapterId: string, para: number, now: number = Date.now()): Spots {
  const prev = all[bookId];
  const marks = prev?.marks ?? [];
  if (!marks.some((m) => sameBlock(m, chapterId, para))) return all;
  const removed = [
    ...(prev.removed ?? []).filter((t) => !(t.chapter_id === chapterId && t.para === para)),
    { chapter_id: chapterId, para, at: now },
  ].slice(-200);
  return { ...all, [bookId]: { ...prev, marks: marks.filter((m) => !sameBlock(m, chapterId, para)), removed } };
}

export function newestMark(entry: BookSpots | undefined): Spot | undefined {
  const marks = entry?.marks ?? [];
  return marks.reduce<Spot | undefined>((a, m) => (!a || m.at >= a.at ? m : a), undefined);
}


/**
 * Where the reader stopped inside one chapter (user, 2026-12-06): the listening spot there; where scrolling stopped
 * there only when the chapter was not listened to. Manual marks are no longer used (stored ones are ignored).
 */
export function chapterSpot(entry: BookSpots | undefined, chapterId: string): { spot: Spot; kind: SpotKind } | null {
  const audio = entry?.audio?.chapter_id === chapterId ? entry.audio : undefined;
  if (audio) return { spot: audio, kind: 'audio' };
  return entry?.here?.chapter_id === chapterId ? { spot: entry.here, kind: 'here' } : null;
}

/**
 * Where the reader is now (Continue and the ring): the spot in the chapter they were last in. That is the last opened
 * chapter, unless something was done later in another one (on another device); without a last chapter, the chapter
 * of the newest spot. Null: the chapter has no spot yet (it opens at its top).
 */
export function latestSpot(
  entry: BookSpots | undefined,
  last?: { chapter_id: string; at: number },
): { spot: Spot; kind: SpotKind } | null {
  let newest: Spot | undefined;
  for (const s of [entry?.audio, entry?.here]) if (s && (!newest || s.at > newest.at)) newest = s;
  const chapterId = last && !(newest && newest.at > last.at) ? last.chapter_id : newest?.chapter_id;
  return chapterId ? chapterSpot(entry, chapterId) : null;
}

/** Where Continue goes inside the book (see `latestSpot`). */
export function resumeSpot(
  entry: BookSpots | undefined,
  last: { chapter_id: string; at: number } | undefined,
): { spot: Spot; kind: SpotKind } | null {
  return latestSpot(entry, last);
}

/** The chapter after this one in reading order (a chapter listened to the end leads there), or null. */
export function nextChapterAfter(chapters: { id: string }[], chapterId: string): string | null {
  const i = chapters.findIndex((c) => c.id === chapterId);
  return i >= 0 && i + 1 < chapters.length ? chapters[i + 1].id : null;
}

export function snippetOf(text: string): string {
  return text.replace(/\s+/g, ' ').trim().slice(0, SNIPPET_CHARS);
}

/** The block index for a saved spot: where its first words are now, else its old index (kept inside the chapter). */
export function findPara(paras: string[], spot: { para: number; snippet: string }): number | null {
  if (paras.length === 0) return null;
  const at = (i: number) => spot.snippet !== '' && snippetOf(paras[i] ?? '') === spot.snippet;
  if (at(spot.para)) return spot.para;
  if (spot.snippet) {
    // The nearest block with the same first words.
    let best = -1;
    for (let i = 0; i < paras.length; i++) if (at(i) && (best < 0 || Math.abs(i - spot.para) < Math.abs(best - spot.para))) best = i;
    if (best >= 0) return best;
  }
  return Math.min(Math.max(0, spot.para), paras.length - 1);
}

/** Share of the chapter's text up to and including block `idx`, 0 to 1. */
export function paraFraction(paras: string[], idx: number): number {
  const total = paras.reduce((n, p) => n + p.length, 0);
  if (total === 0) return 0;
  let upTo = 0;
  for (let i = 0; i <= idx && i < paras.length; i++) upTo += paras[i].length;
  return upTo / total;
}

/** The block's text from the start of the word holding character `offset` (its first words, as a snippet); ''
 * when that is the block's first word (the session then starts at the block, as before). */
export function fromWord(text: string, offset: number): string {
  let start = Math.min(Math.max(offset, 0), text.length);
  while (start > 0 && !/\s/.test(text[start - 1])) start--;
  return text.slice(0, start).trim() ? snippetOf(text.slice(start)) : '';
}

/** Where a listening session starts at block `idx`: its first words and the share of the chapter before it.
 * Block 0 sends no snippet: the voice starts at the chapter's very beginning, with the title lines the reader
 * hides for EPUB books ("II", "Tom's Early Life"), which the first shown block would otherwise skip.
 * `word` (a character offset in the block, where the voice stopped): the session starts at that very word
 * (user, 2026-12-17: "from that word we can continue reading"). */
export function listenStartAt(
  paras: string[],
  idx: number,
  word?: number,
): { from_snippet: string; from_fraction: number; from_sentence?: string } {
  const sentence = word !== undefined ? fromWord(paras[idx] ?? '', word) : '';
  const from_fraction = idx > 0 ? paraFraction(paras, idx - 1) : 0;
  if (sentence) return { from_snippet: snippetOf(paras[idx] ?? ''), from_fraction, from_sentence: sentence };
  if (idx <= 0) return { from_snippet: '', from_fraction: 0 };
  return { from_snippet: snippetOf(paras[idx] ?? ''), from_fraction };
}

/**
 * The listening spot at the spoken block (and word, when read-along knows it); `ended`: the voice reached the chapter's
 * end. Its percent is the block's share of the chapter, as for the footer.
 */
export function listeningSpot(
  chapters: Section[],
  chapterId: string,
  paras: string[],
  para: number,
  word: number | undefined,
  ended: boolean,
  now: number = Date.now(),
): Spot {
  const percent = bookPercent(chapters, chapterId, ended ? 1 : paraFraction(paras, para));
  return {
    chapter_id: chapterId,
    para,
    snippet: snippetOf(paras[para] ?? ''),
    percent,
    at: now,
    ...(ended ? { done: true } : word !== undefined ? { word } : {}),
  };
}

/** The block being read at second `t` of `duration`, by share of the text (the voice gives no word timings). */
export function audioPara(paras: string[], t: number, duration: number): number {
  if (paras.length === 0 || !(duration > 0)) return 0;
  const share = Math.min(1, Math.max(0, t / duration));
  const total = paras.reduce((n, p) => n + p.length, 0);
  let upTo = 0;
  for (let i = 0; i < paras.length; i++) {
    upTo += paras[i].length;
    if (upTo / total > share) return i;
  }
  return paras.length - 1;
}

type Section = { id: string; kind?: string | null; word_count?: number | null };
const narrated = (c: Section) => c.kind == null || c.kind === 'chapter';

/**
 * Share of the book reached, 0 to 100: words of the chapters before this one plus `fraction` of this one, over all
 * chapter words (front and back matter don't count; back matter counts as the end).
 */
export function bookPercent(chapters: Section[], chapterId: string, fraction: number): number {
  const words = (c: Section) => Math.max(0, c.word_count ?? 0);
  const total = chapters.filter(narrated).reduce((n, c) => n + words(c), 0);
  if (total === 0) return 0;
  let before = 0;
  for (const c of chapters) {
    if (c.id === chapterId) {
      const f = narrated(c) ? Math.min(1, Math.max(0, fraction)) : 0;
      return Math.round(((before + f * words(c)) / total) * 1000) / 10;
    }
    if (narrated(c)) before += words(c);
  }
  return 0;
}

/**
 * The order books stand on the shelf (user, 2026-12-06): books being read first, the latest opened leftmost; then
 * books not opened yet, in the library's order; then finished ones, the latest opened first. Colours stay with
 * each book whatever its place.
 */
export function shelfOrder(
  ids: string[],
  spots: Spots,
  last: Record<string, { chapter_id: string; at: number } | undefined>,
): string[] {
  const opened = (id: string) => last[id]?.at ?? 0;
  const byLatest = (a: string, b: string) => opened(b) - opened(a);
  // Finished is what the cover's ring shows (where the reader is now), never the furthest point once reached:
  // opening the last chapter once does not finish a book.
  const finished = (id: string) => ringProgress(spots[id], last[id]) === 'done';
  const started = (id: string) => !!spots[id] || !!last[id];
  const reading = ids.filter((id) => started(id) && !finished(id)).sort(byLatest);
  const fresh = ids.filter((id) => !started(id));
  const done = ids.filter(finished).sort(byLatest);
  return [...reading, ...fresh, ...done];
}

/** Read again: the book's place and progress are cleared (highlights, notes and summaries stay); it opens at the start. */
export function readAgain<L>(
  spots: Spots,
  last: Record<string, L>,
  bookId: string,
  now: number = Date.now(),
): { spots: Spots; lastChapters: Record<string, L> } {
  const rest: BookSpots = { ...spots[bookId] };
  delete rest.audio;
  delete rest.here;
  const lastChapters = { ...last };
  delete lastChapters[bookId];
  return { spots: { ...spots, [bookId]: { ...rest, restart: now } }, lastChapters };
}



/** A removed book: everything about how far it was read goes, so it starts as a new one when it is added again. The
 * reader's own highlights and notes stay, unless they chose to delete them too (`withNotes`). */
export function forgetProgress<L>(spots: Spots, last: Record<string, L>, bookId: string, withNotes = false): { spots: Spots; lastChapters: Record<string, L> } {
  const { [bookId]: entry, ...otherSpots } = spots;
  const lastChapters = { ...last };
  delete lastChapters[bookId];
  if (withNotes) return { spots: otherSpots, lastChapters };
  const own: BookSpots = {};
  if (entry?.highlights?.length) own.highlights = entry.highlights;
  if (entry?.hl_removed?.length) own.hl_removed = entry.hl_removed;
  if (entry?.notes && Object.keys(entry.notes).length) own.notes = entry.notes;
  if (entry?.chapter_notes?.length) own.chapter_notes = entry.chapter_notes;
  if (entry?.cn_removed?.length) own.cn_removed = entry.cn_removed;
  return { spots: Object.keys(own).length ? { ...otherSpots, [bookId]: own } : otherSpots, lastChapters };
}

/** What the shelf's progress ring shows: null for a book never opened, the whole percent where the reader is now, or 'done'. */
export function ringProgress(
  entry: BookSpots | undefined,
  last?: { chapter_id: string; at: number },
): number | 'done' | null {
  if (!entry && !last) return null;
  // Where the reader is now (the same spot Continue goes to); a book only opened has no spot yet: 0%.
  const now = (entry && latestSpot(entry, last)?.spot.percent) ?? 0;
  if (now >= FINISHED_PERCENT) return 'done';
  return Math.min(99, Math.round(now));
}

/** A book's hover text: where the reader is ("Chapter 7 of 14") and how far ("45% read" / "finished"). */
export function hintWithProgress(where: string | undefined, progress: number | 'done' | null): string | undefined {
  const share = progress === null ? undefined : progress === 'done' ? 'finished' : `${progress}% read`;
  return [where, share].filter(Boolean).join(' · ') || undefined;
}
