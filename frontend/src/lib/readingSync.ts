/**
 * Where the reader stopped, saved on their Echo account so it comes back on any device, after any time away.
 *
 * The browser keeps its copy (`reading.ts` spots, `shelf.ts` last chapters) and shows it at once; each book's copy
 * is sent to the account, which merges it with the saved one (newest mark per block, a newer removal beats an older
 * mark, newer listening spot and last chapter, furthest share) and answers with the merged copy.
 */
import { parseSpot, parseTombstone, type BookSpots, type Spot, type Spots, type Tombstone } from './reading.ts';
import type { LastChapters } from './shelf.ts';
import { mergeAnnotations, readAnnotations, type ChapterNote, type Highlight, type HighlightTombstone } from './highlights.ts';

export interface BookReading {
  marks: Spot[];
  audio?: Spot;
  here?: Spot;
  best: number;
  removed: Tombstone[];
  last_chapter?: LastChapters[string];
  highlights?: Highlight[];
  hl_removed?: HighlightTombstone[];
  notes?: Record<string, ChapterNote>;
}

/** One book's copy as the account stores it. */
export function toServer(spots: Spots, last: LastChapters, bookId: string): BookReading {
  const entry = spots[bookId];
  const out: BookReading = { marks: entry?.marks ?? [], best: entry?.best ?? 0, removed: entry?.removed ?? [] };
  if (entry?.audio) out.audio = entry.audio;
  if (entry?.here) out.here = entry.here;
  if (entry?.highlights?.length) out.highlights = entry.highlights;
  if (entry?.hl_removed?.length) out.hl_removed = entry.hl_removed;
  if (entry?.notes && Object.keys(entry.notes).length) out.notes = entry.notes;
  if (last[bookId]) out.last_chapter = last[bookId];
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
  const out: BookReading = {
    marks: kept,
    best: Math.max(a.best ?? 0, b.best ?? 0),
    removed: [...removed.values()].sort((x, y) => x.at - y.at).slice(-200),
  };
  const audio = newer(a.audio, b.audio);
  if (audio) out.audio = audio;
  const here = newer(a.here, b.here);
  if (here) out.here = here;
  const last = newer(a.last_chapter, b.last_chapter);
  if (last) out.last_chapter = last;
  const ann = mergeAnnotations(a, b);
  if (ann.highlights.length) out.highlights = ann.highlights;
  if (ann.hl_removed.length) out.hl_removed = ann.hl_removed;
  if (Object.keys(ann.notes).length) out.notes = ann.notes;
  return out;
}
