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
    parts.push(`Echo reads PDF and EPUB files, so ${r.rejected === 1 ? '1 file was' : `${r.rejected} files were`} left out.`);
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

/** The note under the shelf's "+" spot: the only button for adding a book, so it also tells readers they can drop one. */
export function addSpotNote(bookCount: number, busy: boolean): string {
  if (busy) return '';
  // Kept on one line when the note wraps ("Add a book ·" / "or drop it anywhere").
  return `${bookCount === 0 ? 'Add your first book' : 'Add a book'} · or\u00a0drop\u00a0it\u00a0anywhere`;
}
