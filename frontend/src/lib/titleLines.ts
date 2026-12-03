// An EPUB chapter's own HTML opens with its title ("I", then "The Birth of the Prince and the Pauper"), which the
// reader already shows above the text. These are the opening blocks to leave out: only when, together, they spell
// the whole title exactly (ignoring case, spaces and punctuation), so body text is never dropped. A chapter number
// printed on its own line just before such a title ("I", "12", "Chapter 3") goes with it.

const MAX_TITLE_BLOCKS = 4;
const MAX_TITLE_BLOCK_CHARS = 150;
const NUMBER_LINE = /^(?:(?:chapter|part|book)\s+)?(?:\d{1,3}|[ivxlcdm]{1,7})\.?$/i;

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');

function spelled(blocks: string[], targets: string[]): number {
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

export function leadingTitleBlocks(blocks: string[], title: string): number {
  const full = norm(title);
  if (!full) return 0;
  // Echo names a bare-number chapter "Chapter XI" (the book may print only "XI"); "Contents" heads "Table of Contents".
  const targets = [full, full.replace(/^chapter/, ''), full.replace(/^tableof/, '')].filter(Boolean);
  const whole = spelled(blocks, targets);
  if (whole) return whole;
  if (blocks.length > 1 && NUMBER_LINE.test(blocks[0].trim())) {
    const rest = spelled(blocks.slice(1), targets);
    if (rest) return rest + 1;
  }
  return 0;
}
