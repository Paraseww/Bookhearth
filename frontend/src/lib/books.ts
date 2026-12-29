/** Book formats Echo reads. EPUB "pages" are section numbers and are never shown. */
export const BOOK_ACCEPT = '.pdf,.epub,application/pdf,application/epub+zip';

export function showsPages(book?: { format?: string | null } | null): boolean {
  return book?.format !== 'epub';
}

/** Only PDF text has paragraphs severed by page breaks; an EPUB's paragraphs (verse, epigraphs) are exact. */
export function fusesPageBreaks(book?: { format?: string | null } | null): boolean {
  return book?.format !== 'epub';
}

export function isBookFile(name: string): boolean {
  const n = name.toLowerCase();
  return n.endsWith('.pdf') || n.endsWith('.epub');
}

/** The dropped files Echo can read (PDF, EPUB), in order, and how many others there were. */
export function bookFiles<T extends { name: string }>(files: ArrayLike<T>): { books: T[]; rejected: number } {
  const all = Array.from(files);
  const books = all.filter((f) => isBookFile(f.name));
  return { books, rejected: all.length - books.length };
}

/** What to tell the reader after dropped books were read: every failure by name, then the files Echo can't read.
 * Null when there is nothing to say. */
export function dropMessage(r: { added: number; failures: string[]; rejected: number }): string | null {
  const parts: string[] = [];
  if (r.failures.length > 0) {
    parts.push(`${r.added} of ${r.added + r.failures.length} books added.`, ...r.failures.map((f) => (/[.!?]$/.test(f) ? f : `${f}.`)));
  }
  if (r.rejected > 0) {
    parts.push(`Bookhearth reads PDF and EPUB files, so ${r.rejected === 1 ? '1 file was' : `${r.rejected} files were`} left out.`);
  }
  return parts.length > 0 ? parts.join(' ') : null;
}

/** True when a drag carries files (not text or a link dragged from the page). */
export function hasDraggedFiles(types: ArrayLike<string> | null | undefined): boolean {
  return !!types && Array.from(types).includes('Files');
}

/** The chapter after this one that the voice reads (front and back matter skipped), or null: made in spare time. */
export function nextNarratedChapterId(chapters: { id: string; kind?: string | null }[], id: string): string | null {
  const i = chapters.findIndex((c) => c.id === id);
  if (i < 0) return null;
  return chapters.slice(i + 1).find((c) => c.kind == null || c.kind === 'chapter')?.id ?? null;
}

/**
 * The words on the shelf's add spot, drawn as a ghost book (user's pick B, 2026-12-20): a title where a cover's title
 * goes, a tip in two lines where its author goes, and the button's spoken label.
 */
export function addSpotWords(bookCount: number): { title: string; tip: [string, string]; label: string } {
  const first = bookCount === 0;
  return {
    title: first ? 'Your first book' : 'Your next book',
    tip: ['Click to add', 'or drop a PDF / EPUB'],
    label: `${first ? 'Add your first book' : 'Add a book'}, or drop a PDF or EPUB here`,
  };
}
