/** The chapter opening, like a printed novel (user's pick, 2026-12-21). */

const ONES = ['Zero', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve',
  'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen'];
const TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety'];

/** "Two", "Fifty-Seven"; digits from 100 on. */
export function numberWord(n: number): string {
  if (!Number.isInteger(n) || n < 0 || n > 99) return String(n);
  if (n < 20) return ONES[n];
  return TENS[Math.floor(n / 10)] + (n % 10 ? `-${ONES[n % 10]}` : '');
}

function romanValue(s: string): number | null {
  const v: Record<string, number> = { i: 1, v: 5, x: 10, l: 50, c: 100, d: 500, m: 1000 };
  let total = 0;
  const t = s.toLowerCase();
  for (let i = 0; i < t.length; i++) {
    const a = v[t[i]], b = v[t[i + 1]] ?? 0;
    if (!a) return null;
    total += a < b ? -a : a;
  }
  return total;
}

/**
 * Drops a number in front of the title when it repeats the chapter number and punctuation follows it
 * ("II: Tom's Early Life" in chapter 2 → "Tom's Early Life"). Anything else is left alone ("1984", "I Am Legend").
 */
export function dropChapterNumber(title: string, n: number): string {
  const m = /^([ivxlcdm]+|\d+)\s*[:.\-–—]\s*(\S.*)$/i.exec(title.trim());
  if (!m) return title;
  const value = /^\d+$/.test(m[1]) ? Number(m[1]) : romanValue(m[1]);
  return value === n ? m[2].trim() : title;
}

/** The title says nothing but the chapter's number: "CHAPTER III.", "Chapter 3", "Chapter Three", "III.". */
export function isOnlyNumber(title: string, n: number): boolean {
  const m = /^(chapter\s+)?([\w-]+)\s*[.:]?$/i.exec(title.trim());
  if (!m) return false;
  if (m[1] && m[2].toLowerCase() === numberWord(n).toLowerCase()) return true;
  return (/^\d+$/.test(m[2]) ? Number(m[2]) : romanValue(m[2])) === n;
}

/** The name printed under "Chapter Three": the title without its number, or "Chapter 3" when it has no name. */
export function openingName(title: string, n: number): string {
  const raw = title.trim();
  if (isOnlyNumber(raw, n)) return `Chapter ${n}`;
  const name = raw.replace(/^chapter\s+[a-z0-9-]+\s*[.:\-–—]?\s*/i, '');
  return /[\p{L}\p{N}]/u.test(name) ? dropChapterNumber(name, n) : `Chapter ${n}`;
}

/** Index of the first item that passes, or -1. */
export function firstIndex<T>(items: readonly T[], pass: (item: T) => boolean): number {
  return items.findIndex(pass);
}

/** A paragraph this long or longer runs to at least two lines, so a drop cap can sit in it. */
export const DROP_CAP_MIN_CHARS = 120;

/**
 * Where the chapter's opening marks go: `drop` is the paragraph that starts with a drop cap, `lead` a short first line
 * before it set in small capitals ("LET US SKIP A NUMBER OF YEARS."), -1 for none. A short opening line never gets the
 * drop cap; the next prose paragraph does, when it is long enough.
 */
export function openingIndexes<T>(
  items: readonly T[],
  isProse: (item: T) => boolean,
  textOf: (item: T) => string,
): { lead: number; drop: number } {
  const first = items.findIndex(isProse);
  // A chapter that opens with a number (a page number or heading glued to the text: "5 Introduction A week…") gets
  // no opening marks: a big "5" is not a drop cap (user, 2026-12-21).
  if (first < 0 || !startsWithLetter(textOf(items[first]))) return { lead: -1, drop: -1 };
  if (textOf(items[first]).trim().length >= DROP_CAP_MIN_CHARS) return { lead: -1, drop: first };
  const nextOffset = items.slice(first + 1).findIndex(isProse);
  const next = nextOffset < 0 ? -1 : first + 1 + nextOffset;
  const drop =
    next >= 0 && startsWithLetter(textOf(items[next])) && textOf(items[next]).trim().length >= DROP_CAP_MIN_CHARS ? next : -1;
  return { lead: first, drop };
}

/** Starts with a letter, perhaps after an opening quote or bracket. */
export function startsWithLetter(text: string): boolean {
  return /^["“‘'(\[]?\p{L}/u.test(text.trim());
}

/** The chapter's own name for the top bar (user picked mockup A, 2026-12-22): "Chapter 8: Discovering…" and
 * "VIII. Discovering…" become "Discovering…"; a title that is only a label ("Chapter 8") stays as it is. */
export function barChapterName(title: string): string {
  const m = /^(?:chapter|part|book)?\s*([ivxlcdm]+|\d+)\s*[:.\-–—]\s*(\S.*)$/i.exec(title.trim());
  return m ? m[2].trim() : title.trim();
}
