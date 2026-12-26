import { alignWords, fillForward, normWord, sentenceIds, tokenize, wordAt, type Word } from './readalong.ts';

/** Read-along on the page itself, shared by the chapter and the summary: which text node each spoken word is in. */
export type PageWord = { node: Text; start: number; end: number; block: number };
export type ReadAlongIndex = { tokens: PageWord[]; map: number[]; sentence: number[]; first: number[]; last: number[] };

/** The browser's text highlights (CSS Custom Highlight API), or null where it isn't supported. */
export function highlights(): { set(name: string, h: unknown): void; delete(name: string): void } | null {
  const reg = (globalThis.CSS as unknown as { highlights?: { set(n: string, h: unknown): void; delete(n: string): boolean } })?.highlights;
  return reg && typeof (globalThis as { Highlight?: unknown }).Highlight === 'function' ? reg : null;
}
export const HighlightCtor = () => (globalThis as unknown as { Highlight: new (...r: Range[]) => unknown }).Highlight;

/** Lines the spoken words up with the words in `blocks`; `offs`: where each page word starts in its block's text. */
export function buildReadAlong(blocks: { el: HTMLElement; block: number }[], words: Word[]): { index: ReadAlongIndex; offs: number[] } {
  const tokens: PageWord[] = [];
  const raws: string[] = [];
  const offs: number[] = [];
  for (const { el, block } of blocks) {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let before = 0;
    for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
      for (const t of tokenize(n.data)) {
        tokens.push({ node: n, start: t.start, end: t.end, block });
        raws.push(t.raw);
        offs.push(before + t.start);
      }
      before += n.data.length;
    }
  }
  const map = fillForward(alignWords(words.map((w) => normWord(w[2])), raws.map(normWord)));
  const sentence = sentenceIds(raws, tokens.map((t) => t.block));
  const first: number[] = [];
  const last: number[] = [];
  sentence.forEach((id, i) => {
    if (first[id] === undefined) first[id] = i;
    last[id] = i;
  });
  return { index: { tokens, map, sentence, first, last }, offs };
}

/** The page word spoken at `ms`, or -1. */
export function pageWordAt(index: ReadAlongIndex, words: Word[], ms: number): number {
  const w = wordAt(words, ms);
  return w >= 0 ? (index.map[w] ?? -1) : -1;
}

export function wordRange(index: ReadAlongIndex, page: number): Range {
  const tok = index.tokens[page];
  const range = new Range();
  range.setStart(tok.node, tok.start);
  range.setEnd(tok.node, tok.end);
  return range;
}

/** The whole sentence the page word belongs to. */
export function sentenceRangeOf(index: ReadAlongIndex, page: number): Range {
  const sid = index.sentence[page];
  const a = index.tokens[index.first[sid]];
  const b = index.tokens[index.last[sid]];
  const range = new Range();
  range.setStart(a.node, a.start);
  range.setEnd(b.node, b.end);
  return range;
}

/** The sentence under a point of the screen, inside `el`; null beside or between the lines. `first`: its first word
 * among the words of `el`; `at`: where that word starts in the text of `el`. */
export function sentenceAtPoint(el: HTMLElement, x: number, y: number): { range: Range; first: number; at: number } | null {
  const caret = document.caretRangeFromPoint?.(x, y);
  if (!caret || !(caret.startContainer instanceof Text) || !el.contains(caret.startContainer)) return null;
  const { index, offs } = buildReadAlong([{ el, block: 0 }], []);
  const here = index.tokens.findIndex((t) => t.node === caret.startContainer && t.end >= caret.startOffset);
  if (here < 0) return null;
  const range = sentenceRangeOf(index, here);
  if (![...range.getClientRects()].some((r) => x >= r.left - 2 && x <= r.right + 2 && y >= r.top - 3 && y <= r.bottom + 3)) return null;
  const first = index.first[index.sentence[here]];
  return { range, first, at: offs[first] };
}
