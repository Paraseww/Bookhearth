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

/** The chapter after this one that the voice reads (front and back matter skipped), or null: made in spare time. */
export function nextNarratedChapterId(chapters: { id: string; kind?: string | null }[], id: string): string | null {
  const i = chapters.findIndex((c) => c.id === id);
  if (i < 0) return null;
  return chapters.slice(i + 1).find((c) => c.kind == null || c.kind === 'chapter')?.id ?? null;
}
