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

/** Index of the first item that passes, or -1. */
export function firstIndex<T>(items: readonly T[], pass: (item: T) => boolean): number {
  return items.findIndex(pass);
}
