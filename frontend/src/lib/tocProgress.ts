/**
 * How much of each chapter is read, for the chapter list (user picked mockup B, 2026-12-22). Comes from where the
 * reader is in the book (the same percent the shelf ring shows): chapters before that point are read, the chapter
 * holding it is part read, the rest are not started. Front and back matter have no share.
 */

type Section = { id: string; kind?: string | null; word_count?: number | null };
const narrated = (c: Section) => c.kind == null || c.kind === 'chapter';
const words = (c: Section) => Math.max(0, c.word_count ?? 0);
const minutesOf = (c: Section) => Math.max(1, Math.round((words(c) || 1000) / 150));

/** Share read (0..1) of each narrated chapter at `percent` (0..100) of the book. */
export function chapterShares(chapters: Section[], percent: number): Record<string, number> {
  const parts = chapters.filter(narrated);
  const total = parts.reduce((n, c) => n + words(c), 0);
  const out: Record<string, number> = {};
  if (total === 0) return out;
  let at = (Math.min(100, Math.max(0, percent)) / 100) * total;
  for (const c of parts) {
    const w = words(c);
    const share = w === 0 ? (at > 0 ? 1 : 0) : Math.min(1, at / w);
    out[c.id] = share >= 0.995 ? 1 : Math.max(0, share);
    at = Math.max(0, at - w);
  }
  return out;
}

/** A chapter row's quiet note: "Read", "13 min left" or "52 min". */
export function rowNote(c: Section, share: number | undefined): string {
  const m = minutesOf(c);
  if (share === undefined || share <= 0) return `${m} min`;
  if (share >= 1) return 'Read';
  return `${Math.max(1, Math.round(m * (1 - share)))} min left`;
}

/** The list's top line: "8 of 13 chapters read · about 6 h 40 min to go". */
export function listSummary(chapters: Section[], shares: Record<string, number>): string {
  const parts = chapters.filter(narrated);
  const read = parts.filter((c) => (shares[c.id] ?? 0) >= 1).length;
  const left = parts.reduce((n, c) => n + minutesOf(c) * (1 - (shares[c.id] ?? 0)), 0);
  const head = `${read} of ${parts.length} ${parts.length === 1 ? 'chapter' : 'chapters'} read`;
  if (left < 1) return `${head} · finished`;
  const rounded = left < 60 ? Math.round(left) : Math.round(left / 10) * 10;
  const h = Math.floor(rounded / 60);
  const m = rounded % 60;
  const time = h === 0 ? `${m} min` : m === 0 ? `${h} h` : `${h} h ${m} min`;
  return `${head} · about ${time} to go`;
}
