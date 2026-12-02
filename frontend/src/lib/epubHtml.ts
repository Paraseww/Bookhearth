/**
 * EPUB chapters come with their own HTML, cleaned on the server (services/epub_markdown.clean_html: safe tags
 * only, no book CSS). The reader shows each block as it is; marks, the listening spot and read-along use the
 * block's plain text, made here.
 */
const NAMED: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' };

function decode(text: string): string {
  return text.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (whole, code: string) => {
    if (code[0] === '#') {
      const n = code[1] === 'x' || code[1] === 'X' ? parseInt(code.slice(2), 16) : parseInt(code.slice(1), 10);
      return Number.isFinite(n) && n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : whole;
    }
    return NAMED[code.toLowerCase()] ?? whole;
  });
}

/** The words of an HTML block: tags removed (each counts as a space), entities read, whitespace collapsed. */
export function blockText(html: string): string {
  return decode(html.replace(/<[^>]*>/g, ' ')).replace(/\s+/g, ' ').replace(/\s+([,.;:!?)])/g, '$1').trim();
}

/** The chapter a contents link opens: its `data-echo-chapter` value is the chapter's place in the list (1-based). */
export function linkedChapter<T extends { index: number }>(value: string | null, chapters: T[]): T | null {
  if (!value || !/^\d+$/.test(value)) return null;
  const n = Number(value);
  return chapters.find((c) => c.index === n) ?? null;
}
