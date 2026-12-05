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

/**
 * Whether the reader still has to load this chapter's text: it has none yet, or it is an EPUB chapter whose own
 * HTML was not asked for (the book listing carries every chapter's text, with `html_blocks: null`). After asking,
 * the reader keeps a list: an empty one means the chapter has no HTML.
 */
export function needsChapterText(
  chapter: { enhanced_layout_text?: string | null; html_blocks?: string[] | null } | null | undefined,
  book: { format?: string | null } | null | undefined,
): boolean {
  if (!chapter) return false;
  if (!chapter.enhanced_layout_text) return true;
  return book?.format === 'epub' && !Array.isArray(chapter.html_blocks);
}

/** Where a contents link goes: its chapter, and the block of that chapter to scroll to (null: the top). */
export function linkTarget<T extends { index: number }>(
  chapterValue: string | null,
  blockValue: string | null,
  chapters: T[],
): { chapter: T; block: number | null } | null {
  const chapter = linkedChapter(chapterValue, chapters);
  if (!chapter) return null;
  return { chapter, block: blockValue && /^\d+$/.test(blockValue) ? Number(blockValue) : null };
}

/**
 * The `dangerouslySetInnerHTML` value for a block: the same object for the same HTML. React rewrites a block's
 * HTML whenever it gets a new object, even an equal one, and a rewrite drops the reader's text selection (and the
 * highlights drawn on it) on every redraw (found 2026-12-05: highlighting an EPUB paragraph failed).
 */
export function htmlProp(cache: Map<string, { __html: string }>, html: string): { __html: string } {
  let prop = cache.get(html);
  if (!prop) {
    if (cache.size > 5000) cache.clear();
    prop = { __html: html };
    cache.set(html, prop);
  }
  return prop;
}
