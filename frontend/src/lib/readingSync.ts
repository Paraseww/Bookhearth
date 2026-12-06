/**
 * Where the reader stopped, saved on their Echo account so it comes back on any device, after any time away.
 *
 * The browser keeps its copy (`reading.ts` spots, `shelf.ts` last chapters) and shows it at once; each book's copy
 * is sent to the account, which merges it with the saved one (newest mark per block, a newer removal beats an older
 * mark, newer listening spot and last chapter, furthest share) and answers with the merged copy.
 */
import { parseSpot, parseTombstone, type BookSpots, type Spot, type Spots, type Tombstone } from './reading.ts';
import type { LastChapters } from './shelf.ts';
import { mergeAnnotations, readAnnotations, type ChapterBubble, type ChapterNote, type Highlight, type HighlightTombstone } from './highlights.ts';

export interface BookReading {
  marks: Spot[];
  audio?: Spot;
  here?: Spot;
  best: number;
  restart?: number;
  removed: Tombstone[];
  last_chapter?: LastChapters[string];
  highlights?: Highlight[];
  hl_removed?: HighlightTombstone[];
  notes?: Record<string, ChapterNote>;
  chapter_notes?: ChapterBubble[];
  cn_removed?: HighlightTombstone[];
}

/** One book's copy as the account stores it. */
export function toServer(spots: Spots, last: LastChapters, bookId: string): BookReading {
  const entry = spots[bookId];
  const out: BookReading = { marks: entry?.marks ?? [], best: entry?.best ?? 0, removed: entry?.removed ?? [] };
  if (entry?.restart) out.restart = entry.restart;
  if (entry?.audio) out.audio = entry.audio;
  if (entry?.here) out.here = entry.here;
  if (entry?.highlights?.length) out.highlights = entry.highlights;
  if (entry?.hl_removed?.length) out.hl_removed = entry.hl_removed;
  if (entry?.notes && Object.keys(entry.notes).length) out.notes = entry.notes;
  if (entry?.chapter_notes?.length) out.chapter_notes = entry.chapter_notes;
  if (entry?.cn_removed?.length) out.cn_removed = entry.cn_removed;
  if (last[bookId]) out.last_chapter = last[bookId];
  return fitReading(out);
}

/** The account keeps at most this much per book (backend `reading_merge.MAX_BYTES`). */
export const MAX_READING_BYTES = 1024 * 1024;

/**
 * An upper bound of the account's own size measure (Python `json.dumps`: ", " and ": " separators, every
 * non-ASCII character as \uXXXX, whole numbers as 10.0): never smaller than what the account counts.
 */
export function readingSizeEstimate(value: unknown): number {
  const json = JSON.stringify(value) ?? '';
  let extra = 0;
  for (let i = 0; i < json.length; i++) {
    const c = json.charCodeAt(i);
    if (c > 127) extra += 5;
    else if (c === 58) extra += 3; // ':' gets a space, and the number after it may gain ".0"
    else if (c === 44) extra += 1; // ',' gets a space
  }
  return json.length + extra;
}

/**
 * The copy the account will keep, so it is sent already trimmed and syncing settles (the account trims anything
 * bigger, and the browser would otherwise send the trimmed part again and again). Same limits and order as the
 * account: mark, highlight and note removals, marks, the oldest highlights, the oldest note bubbles; then the oldest
 * old-style chapter notes.
 */
export function fitReading(r: BookReading): BookReading {
  const out: BookReading = { ...r, marks: [...r.marks], removed: [...r.removed] };
  if (r.highlights) out.highlights = [...r.highlights].sort((a, b) => a.at - b.at).slice(-2000);
  if (r.hl_removed) out.hl_removed = [...r.hl_removed].sort((a, b) => a.at - b.at).slice(-200);
  if (r.chapter_notes) out.chapter_notes = [...r.chapter_notes].sort((a, b) => a.at - b.at).slice(-2000);
  if (r.cn_removed) out.cn_removed = [...r.cn_removed].sort((a, b) => a.at - b.at).slice(-200);
  const notes = r.notes ? Object.entries(r.notes).sort((a, b) => a[1].at - b[1].at).slice(-1000) : null;
  if (notes) out.notes = Object.fromEntries(notes);
  let size = readingSizeEstimate(out);
  if (size <= MAX_READING_BYTES) return out;
  for (const key of ['removed', 'hl_removed', 'cn_removed', 'marks', 'highlights', 'chapter_notes'] as const) {
    const list = out[key] as unknown[] | undefined;
    while (list && list.length && size > MAX_READING_BYTES) size -= readingSizeEstimate(list.shift()) + 2;
  }
  while (notes && notes.length && size > MAX_READING_BYTES) {
    const [k, n] = notes.shift()!;
    size -= readingSizeEstimate({ [k]: n }) + 2;
  }
  if (notes) out.notes = Object.fromEntries(notes);
  for (const key of ['highlights', 'hl_removed', 'chapter_notes', 'cn_removed'] as const) if (out[key] && !out[key]!.length) delete out[key];
  if (out.notes && !Object.keys(out.notes).length) delete out.notes;
  return out;
}

function parseLast(v: unknown): LastChapters[string] | undefined {
  if (!v || typeof v !== 'object') return undefined;
  const r = v as Record<string, unknown>;
  if (typeof r.chapter_id !== 'string' || typeof r.at !== 'number') return undefined;
  return {
    chapter_id: r.chapter_id,
    n: typeof r.n === 'number' ? r.n : null,
    m: typeof r.m === 'number' ? r.m : null,
    title: typeof r.title === 'string' && r.title.trim() ? r.title : null,
    at: r.at,
  };
}

/** The account's merged copies put in place of the browser's (books the account does not know are kept). */
export function fromServer(
  books: Record<string, BookReading>,
  spots: Spots,
  last: LastChapters,
): { spots: Spots; lastChapters: LastChapters } {
  const nextSpots: Spots = { ...spots };
  const nextLast: LastChapters = { ...last };
  for (const [id, data] of Object.entries(books ?? {})) {
    if (!data || typeof data !== 'object') continue;
    const marks = (Array.isArray(data.marks) ? data.marks : []).map(parseSpot).filter((m): m is Spot => !!m);
    const removed = (Array.isArray(data.removed) ? data.removed : []).map(parseTombstone).filter((t): t is Tombstone => !!t);
    const entry: BookSpots = { best: typeof data.best === 'number' ? data.best : 0 };
    if (typeof data.restart === 'number' && Number.isFinite(data.restart) && data.restart > 0) entry.restart = data.restart;
    if (marks.length) entry.marks = marks.sort((a, b) => a.at - b.at);
    if (removed.length) entry.removed = removed;
    const audio = parseSpot(data.audio);
    if (audio) entry.audio = audio;
    const here = parseSpot(data.here);
    if (here) entry.here = here;
    readAnnotations(data as unknown as Record<string, unknown>, entry);
    nextSpots[id] = entry;
    const lc = parseLast(data.last_chapter);
    if (lc) nextLast[id] = lc;
  }
  return { spots: nextSpots, lastChapters: nextLast };
}

/**
 * Sends each book's latest copy, one request per book at a time: a change made while one is on its way waits and
 * only the newest waiting copy is sent. A failed send (offline, signed out) is kept and tried again on the next
 * change or `flush`. Never throws.
 */
export class SyncQueue {
  private busy = new Set<string>();
  private waiting = new Map<string, BookReading>();

  private readonly send: (bookId: string, data: BookReading) => Promise<BookReading>;
  private readonly onMerged: (bookId: string, data: BookReading) => void;

  constructor(
    send: (bookId: string, data: BookReading) => Promise<BookReading>,
    onMerged: (bookId: string, data: BookReading) => void,
  ) {
    this.send = send;
    this.onMerged = onMerged;
  }

  push(bookId: string, data: BookReading): void {
    this.waiting.set(bookId, data);
    this.next(bookId);
  }

  flush(): void {
    for (const id of [...this.waiting.keys()]) this.next(id);
  }

  private next(bookId: string): void {
    if (this.busy.has(bookId)) return;
    const data = this.waiting.get(bookId);
    if (!data) return;
    this.waiting.delete(bookId);
    this.busy.add(bookId);
    this.send(bookId, data).then(
      (merged) => {
        this.busy.delete(bookId);
        try {
          this.onMerged(bookId, merged);
        } catch {
          // a display problem never stops saving
        }
        this.next(bookId);
      },
      () => {
        this.busy.delete(bookId);
        if (!this.waiting.has(bookId)) this.waiting.set(bookId, data); // keep it for the next try
      },
    );
  }
}

const newer = <T extends { at: number }>(a: T | undefined, b: T | undefined): T | undefined =>
  !a ? b : !b ? a : b.at > a.at ? b : a;

/**
 * Two copies of one book's reading place as one, with the same rules as the account (backend
 * `reading_merge.merge`): every mark kept (newest copy per block) unless a newer removal of it exists, the newer
 * listening spot, reading spot and last chapter, the furthest share. Used when the account's answer arrives, so a change made
 * while it was on its way is kept (and sent again) instead of being overwritten.
 */
export function mergeReading(a: BookReading, b: BookReading): BookReading {
  const key = (x: { chapter_id: string; para: number }) => `${x.chapter_id}\u0000${x.para}`;
  const removed = new Map<string, Tombstone>();
  for (const t of [...(a.removed ?? []), ...(b.removed ?? [])]) removed.set(key(t), newer(removed.get(key(t)), t)!);
  const marks = new Map<string, Spot>();
  for (const s of [...(a.marks ?? []), ...(b.marks ?? [])]) marks.set(key(s), newer(marks.get(key(s)), s)!);
  const kept = [...marks.values()]
    .filter((s) => {
      const t = removed.get(key(s));
      return !t || s.at > t.at;
    })
    .sort((x, y) => x.at - y.at);
  // Read again (restart): the furthest share counts only from the copies that know the newest restart, and places
  // saved before it are dropped, so an older copy (another device) never brings the old progress back.
  const restart = Math.max(a.restart ?? 0, b.restart ?? 0);
  const best = (x: BookReading) => ((x.restart ?? 0) === restart ? (x.best ?? 0) : 0);
  const fresh = <T extends { at: number }>(x: T | undefined) => (x && x.at >= restart ? x : undefined);
  const out: BookReading = {
    marks: kept,
    best: Math.max(best(a), best(b)),
    removed: [...removed.values()].sort((x, y) => x.at - y.at).slice(-200),
  };
  if (restart) out.restart = restart;
  const audio = newer(fresh(a.audio), fresh(b.audio));
  if (audio) out.audio = audio;
  const here = newer(fresh(a.here), fresh(b.here));
  if (here) out.here = here;
  const last = newer(fresh(a.last_chapter), fresh(b.last_chapter));
  if (last) out.last_chapter = last;
  const ann = mergeAnnotations(a, b);
  if (ann.highlights.length) out.highlights = ann.highlights;
  if (ann.hl_removed.length) out.hl_removed = ann.hl_removed;
  if (Object.keys(ann.notes).length) out.notes = ann.notes;
  if (ann.chapter_notes.length) out.chapter_notes = ann.chapter_notes;
  if (ann.cn_removed.length) out.cn_removed = ann.cn_removed;
  return out;
}
