/**
 * The small funny lines under the loading page while a chapter is being extracted. `{p}` is a page of the chapter;
 * the lines walk through its pages so they feel like real progress (they are not a progress report).
 */
export const LOADING_LINES: readonly string[] = [
  'Reading page {p}, line by line…',
  'Checking every word made it out…',
  'Squinting at the small print…',
  'Untangling a two-column page…',
  'Counting the commas on page {p}…',
  'Making sure no page sneaks away…',
  'Asking the footnotes to wait their turn…',
  'Rescuing a figure that tried to hide…',
];

export const SCANNED_LINE = 'Reading the scanned pages, this one takes a while…';

/** The `index`-th line for a chapter on pages `pages` ([first, last]; null when it has none, an EPUB). */
export function loadingLine(index: number, pages: [number, number] | null, scanned: boolean): string {
  const i = Math.max(0, Math.floor(index));
  if (scanned && i % 3 === 2) return SCANNED_LINE;
  const line = LOADING_LINES[i % LOADING_LINES.length];
  if (!pages) return line.replace('page {p}', 'the page');
  const [first, last] = pages;
  const span = Math.max(1, last - first + 1);
  return line.replace('{p}', String(first + (i % span)));
}
