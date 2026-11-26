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

// Detect subheadings in text (e.g. "THE TWELVE KINDS OF LOVE", "Understanding Your Primary Needs", "1. She Needs Caring and He Needs Trust")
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
  // Explicit step headings (e.g. "Step 1: Motivation", "Step 2: Practice")
  if (/^Step\s+\d+:\s+[A-Za-z]/i.test(trimmed)) {
    return true;
  }
  // All Uppercase Heading (e.g. "THE TWELVE KINDS OF LOVE")
  const letters = trimmed.replace(/[^a-zA-Z]/g, '');
  if (letters.length >= 4 && letters === letters.toUpperCase()) {
    return true;
  }
  // Numbered section subheading (e.g. "1. She Needs Caring and He Needs Trust")
  if (/^\d+\.\s+[A-Z]/.test(trimmed)) {
    const words = trimmed.split(/\s+/).slice(1);
    if (words.length >= 2 && words.length <= 12) {
      const capitalized = words.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
      if (capitalized.length >= words.length * 0.45) {
        return true;
      }
    }
  }
  // Title Case Heading (e.g. "The Primary Love Needs of Women and Men", "Understanding Your Primary Needs")
  const words = trimmed.split(/\s+/);
  if (words.length >= 2 && words.length <= 12) {
    const connectives = new Set(['a', 'an', 'the', 'and', 'but', 'or', 'for', 'nor', 'on', 'at', 'to', 'from', 'by', 'in', 'of', 'into', 'with', 'without']);
    const contentWords = words.filter((w) => !connectives.has(w.toLowerCase()));
    if (contentWords.length > 0) {
      const capitalized = contentWords.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
      if (capitalized.length >= contentWords.length * 0.7) {
        return true;
      }
    } else {
      const capitalized = words.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
      if (capitalized.length >= words.length * 0.55) {
        return true;
      }
    }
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
