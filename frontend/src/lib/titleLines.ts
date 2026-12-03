// An EPUB chapter's own HTML opens with its title ("I", then "The Birth of the Prince and the Pauper"), which the
// reader already shows above the text. These are the opening blocks to leave out: only when, together, they spell
// the whole title exactly (ignoring case, spaces and punctuation), so body text is never dropped.

const MAX_TITLE_BLOCKS = 4;
const MAX_TITLE_BLOCK_CHARS = 150;

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');

export function leadingTitleBlocks(blocks: string[], title: string): number {
  const full = norm(title);
  if (!full) return 0;
  // Echo names a bare-number chapter "Chapter XI"; the book itself may print only "XI".
  const targets = [full, full.replace(/^chapter/, '')].filter(Boolean);
  let accum = '';
  for (let i = 0; i < Math.min(MAX_TITLE_BLOCKS, blocks.length); i++) {
    const block = blocks[i].trim();
    if (!block || block.length > MAX_TITLE_BLOCK_CHARS) return 0;
    accum += norm(block);
    if (targets.includes(accum)) return i + 1;
    if (!targets.some((t) => t.startsWith(accum))) return 0;
  }
  return 0;
}
