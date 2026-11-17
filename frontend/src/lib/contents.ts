/**
 * Contents blocks rebuilt by the backend (services/contents_layout.py):
 *
 *   <!-- echo:contents -->
 *   - Part One {{group}}
 *   - Chapter 1: Beginnings {{page:3}}
 *   <!-- /echo:contents -->
 *
 * The reader swaps each block for a one-word token before its paragraph clean-up
 * (which would otherwise split and merge the lines) and draws the block as a grid.
 */
export interface ContentsEntry {
  title: string;
  page: string | null; // null: a group heading such as "Part One"
}

const BLOCK_RE = /<!--\s*echo:contents\s*-->([\s\S]*?)<!--\s*\/echo:contents\s*-->/g;
const ENTRY_RE = /^- (.*?) \{\{(?:page:([^}]*)|group)\}\}$/;
const TOKEN_RE = /^@@ECHOCONTENTS(\d+)@@$/;

export function contentsToken(index: number): string {
  return `@@ECHOCONTENTS${index}@@`;
}

/** Index of the contents block a paragraph stands for, or null. */
export function contentsTokenIndex(paragraph: string): number | null {
  const m = TOKEN_RE.exec(paragraph.trim());
  return m ? Number(m[1]) : null;
}

/** Replaces each contents block with its own paragraph token and returns the parsed entries. */
export function extractContentsBlocks(text: string): { text: string; blocks: ContentsEntry[][] } {
  const blocks: ContentsEntry[][] = [];
  const replaced = text.replace(BLOCK_RE, (_whole, body: string) => {
    const entries: ContentsEntry[] = [];
    for (const raw of body.split('\n')) {
      const m = ENTRY_RE.exec(raw.trim());
      if (m) entries.push({ title: m[1], page: m[2] ?? null });
    }
    blocks.push(entries);
    return `\n\n${contentsToken(blocks.length - 1)}\n\n`;
  });
  return { text: replaced, blocks };
}
