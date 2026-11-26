/** Heading detection for the reader, and the gluing of a title that wrapped onto two lines. */

const MARK = /^#{1,6}\s+/;

/** True for a paragraph marked as a heading (`## ...`). */
export const isMarkedHeading = (para: string): boolean => MARK.test(para.trim());

/** The heading's text as shown: every `#` mark removed, also one left inside by an earlier glue. */
export const headingText = (para: string): string =>
  para
    .replace(/(^|\s)#{1,6}(?=\s)/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

// Subheadings: lines marked as headings (`## ...`) and lines in capitals ("THE TWELVE KINDS OF LOVE")
export const isSubheading = (para: string): boolean => {
  const trimmed = para.trim();
  // Explicit markdown headings (# Heading, ## Subheading) come first: the text was marked as a
  // heading on purpose, whatever its length or last character ("## 1. Be direct.").
  if (MARK.test(trimmed)) {
    return trimmed.replace(MARK, '').trim().length > 0;
  }
  if (trimmed.length < 3 || trimmed.length > 130) return false;
  if (trimmed.startsWith('|') || trimmed.startsWith('[') || trimmed.startsWith('"') || trimmed.startsWith("'")) {
    return false;
  }
  // Terminal punctuation check
  if (trimmed.endsWith('.') || trimmed.endsWith(',') || trimmed.endsWith(';') || trimmed.endsWith(':')) {
    return false;
  }
  // Letter closings/sign-offs (e.g. "Love, Samantha", "With love, Lesley")
  if (/^(?:Love|With love|Sincerely|Yours truly),\s+[A-Z]/i.test(trimmed)) {
    return false;
  }
  // All Uppercase Heading (e.g. "THE TWELVE KINDS OF LOVE"). Lines are not guessed to be headings
  // from capitalised words or numbers ("1. Caring", "Dear Date"): the extraction marks real headings
  // (`## ...`) from the PDF's fonts and sizes.
  const letters = trimmed.replace(/[^a-zA-Z]/g, '');
  if (letters.length >= 4 && letters === letters.toUpperCase()) {
    return true;
  }
  return false;
};

const lettersOf = (s: string) => s.replace(/[^a-zA-Z]/g, '');

/**
 * A title that wrapped onto two lines, glued back into one (``null`` when the two stay apart).
 * Two headings that are both marked (`## ...`) are never glued: they were kept apart on purpose,
 * and gluing them left a `##` in the middle of the line ("Say ## Don't Say"). The second line's
 * marks are dropped when it joins the first.
 */
export const fuseHeadingPair = (prev: string, para: string): string | null => {
  if (isMarkedHeading(prev) && isMarkedHeading(para)) return null;
  const isPrevSub = isSubheading(prev);
  const isCurrSub = isSubheading(para);
  const body = para.trim().replace(MARK, '');
  const endsWithTerminal = /[.?!:—–…]$|[.?!]["']$/.test(prev);
  const hyphenMatch = /(\b[a-zA-Z]+)-$/.exec(prev);

  // Multi-line all-uppercase subheadings fusion (e.g. "TEN COMMON COMPLAINTS THAT ARE EASILY" + "MISINTERPRETED")
  const isPrevAllUpper =
    isPrevSub && lettersOf(prev).length >= 4 && lettersOf(prev) === lettersOf(prev).toUpperCase() && !/^\d+\./.test(prev.trim());
  const isCurrAllUpper =
    !/[.?!:;]$/.test(para.trim()) &&
    lettersOf(para).length >= 3 &&
    lettersOf(para) === lettersOf(para).toUpperCase() &&
    !/^\d+\./.test(para.trim());

  // Also fuse wrapped title-case subheadings across adjacent lines
  const isPrevTitle =
    isPrevSub && lettersOf(prev) !== lettersOf(prev).toUpperCase() && !/^\d+\./.test(prev.trim()) && !endsWithTerminal;
  const isCurrTitle =
    isCurrSub && lettersOf(para) !== lettersOf(para).toUpperCase() && !/^\d+\./.test(para.trim()) && !/[.?!:;]$/.test(para.trim());

  if ((isPrevAllUpper && isCurrAllUpper && !endsWithTerminal) || (isPrevTitle && isCurrTitle && prev.length + para.length < 110)) {
    return hyphenMatch ? `${prev.slice(0, -1)}${body}` : `${prev} ${body}`;
  }
  return null;
};
