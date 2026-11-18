/**
 * Placing extraction-problem marks in the reader.
 *
 * The backend reports each problem with an `anchor`: the exact text it covers
 * (a broken word, or the end of a sentence split in two). The reader cleans
 * the chapter text before showing it (quotes, spaces) and joins or splits
 * paragraphs its own way, so marks are placed by finding the anchor in the
 * rendered paragraph, not by paragraph numbers.
 *
 * No imports: `npm test` runs this file directly with Node.
 */

export interface Mark {
  key: string;
  anchor: string;
}

export type Segment = string | { key: string; text: string };

/** Names shown in the popover, by issue code. */
export const ISSUE_NAMES: Record<string, string> = {
  garbled: 'Broken characters',
  glued_words: 'Words run together',
  missing_space: 'Missing space',
  broken_lines: 'Sentence split in two',
  too_short: 'Missing text',
};

/** The same quote and space clean-up the reader applies to chapter text. */
export function normalizeForMatch(text: string): string {
  return text
    .replace(/[“”„‟ʺ″‶«»]/g, '"')
    .replace(/"+/g, '"')
    .replace(/[‘’‚‛ʹʼʽ′‵`´]/g, "'")
    .replace(/'+/g, "'")
    .replace(/[\xa0  ​ȱ]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function occurrences(text: string, needle: string): number {
  if (!needle) return 0;
  let count = 0;
  for (let at = text.indexOf(needle); at >= 0; at = text.indexOf(needle, at + needle.length)) count++;
  return count;
}

/**
 * Which marks belong to which paragraph. Marks arrive in reading order, so
 * each is looked for from the paragraph of the previous mark onwards (then,
 * failing that, from the start). A mark found nowhere is left out.
 */
export function assignMarks(paragraphs: string[], marks: Mark[]): Mark[][] {
  const result: Mark[][] = paragraphs.map(() => []);
  let from = 0;
  const fits = (p: number, anchor: string): boolean => {
    const used = result[p].filter((m) => normalizeForMatch(m.anchor) === anchor).length;
    return occurrences(paragraphs[p], anchor) > used;
  };
  for (const mark of marks) {
    const anchor = normalizeForMatch(mark.anchor);
    const order = [...paragraphs.keys()].slice(from).concat([...paragraphs.keys()].slice(0, from));
    const p = order.find((i) => fits(i, anchor));
    if (p === undefined) continue;
    result[p].push(mark);
    from = p;
  }
  return result;
}

/** Splits a paragraph into plain text and marked pieces. Overlapping marks are skipped. */
export function splitByAnchors(text: string, marks: Mark[]): Segment[] {
  const taken: { start: number; end: number; key: string }[] = [];
  for (const mark of marks) {
    const anchor = normalizeForMatch(mark.anchor);
    if (!anchor) continue;
    for (let at = text.indexOf(anchor); at >= 0; at = text.indexOf(anchor, at + 1)) {
      const end = at + anchor.length;
      if (!taken.some((t) => at < t.end && end > t.start)) {
        taken.push({ start: at, end, key: mark.key });
        break;
      }
    }
  }
  taken.sort((a, b) => a.start - b.start);
  const parts: Segment[] = [];
  let cursor = 0;
  for (const t of taken) {
    if (t.start > cursor) parts.push(text.slice(cursor, t.start));
    parts.push({ key: t.key, text: text.slice(t.start, t.end) });
    cursor = t.end;
  }
  if (cursor < text.length || parts.length === 0) parts.push(text.slice(cursor));
  return parts;
}
