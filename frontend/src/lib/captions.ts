/**
 * Captions (of figures, tables, charts) come from the extraction as one block in markdown italics:
 * `*Figure 1.2 The state vector…*`. The reader shows them as captions: their own block, italic, no asterisks.
 */
const CAPTION = /^\*(?![\s*])([^\n]*[^\s*])\*$/;

/** The caption's text when the whole block is one italic line, else null. */
export function captionText(block: string): string | null {
  const m = CAPTION.exec((block ?? '').trim());
  if (!m || m[1].includes('*')) return null;
  return m[1];
}
