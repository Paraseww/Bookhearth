// A book's parts, listed the way the book's own contents page lists them: the contents and the chapters
// (with Introduction, Prologue, Epilogue...) in the main list; title page, copyright, notes, index and the
// like under one quiet line, so readers still know they are there.

type Part = { id: string; kind?: string | null; title?: string | null };

const CONTENTS_TITLES = new Set(['contents', 'tableofcontents']);

const key = (s: string | null | undefined) => (s ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');

export function isMainPart(part: { kind?: string | null; title?: string | null }): boolean {
  if (part.kind == null || part.kind === 'chapter') return true;
  return part.kind === 'front' && CONTENTS_TITLES.has(key(part.title));
}

/** Main parts (the contents first, then the chapters in book order) and the other parts, in book order. */
export function splitParts<T extends { kind?: string | null; title?: string | null }>(
  chapters: T[],
): { main: T[]; others: T[] } {
  const contents: T[] = [];
  const main: T[] = [];
  const others: T[] = [];
  for (const c of chapters) {
    if (c.kind === 'front' && isMainPart(c)) contents.push(c); // readers look at the contents first
    else (isMainPart(c) ? main : others).push(c);
  }
  return { main: [...contents, ...main], others };
}

export function othersLine(others: { title?: string | null }[]): string {
  if (others.length === 0) return '';
  return `Also in this book: ${others.map((c) => c.title ?? '').join(' · ')}`;
}

export function startsOpen(others: Part[], activeId: string | null, query: string): boolean {
  if (activeId && others.some((c) => c.id === activeId)) return true;
  const q = query.trim().toLowerCase();
  return q !== '' && others.some((c) => (c.title ?? '').toLowerCase().includes(q));
}
