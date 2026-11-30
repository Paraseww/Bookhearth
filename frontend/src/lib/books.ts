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
