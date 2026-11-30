/**
 * Read-along: lines the narrator's spoken words (with their times, from the voice engine) up with the words on the
 * page, so the page can highlight the sentence and word being spoken.
 */

/** One spoken word: [start_ms, end_ms, text]. */
export type Word = [number, number, string];

export interface Token {
  start: number;
  end: number;
  /** Lower case, letters and digits only; '' for a token with none (a dash). */
  norm: string;
  raw: string;
}

/** Page words are only matched this far ahead of the last match... */
const WINDOW = 40;
/** ...unless this many spoken words in a row found nothing: then the rest of the page is searched (a long table or
 * block the voice skipped), and a match there must be confirmed by the next two words. */
const LOST_AFTER = 8;
/** A match further ahead than this must be confirmed by the next word too. */
const NEAR = 3;
/** Words that end in a full stop without ending the sentence. */
const ABBREVIATIONS = new Set(['mr', 'mrs', 'ms', 'dr', 'st', 'capt', 'col', 'gen', 'lt', 'rev', 'prof', 'jr', 'sr', 'vs', 'no', 'mt']);

export function normWord(s: string): string {
  return s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
}

/** The words of a text with their character positions; tokens with no letters or digits are left out. */
export function tokenize(text: string): Token[] {
  const out: Token[] = [];
  // A dash joining two words ("sea—Youthful") is spoken as two words.
  for (const m of text.matchAll(/[^\s\u2013\u2014]+/g)) {
    const norm = normWord(m[0]);
    if (norm) out.push({ start: m.index!, end: m.index! + m[0].length, norm, raw: m[0] });
  }
  return out;
}

/**
 * For each spoken word, the index of the same word on the page, or -1. Both run in the same order, so each match is
 * searched a little ahead of the previous one; a far match of a common word needs the next word to agree.
 */
export function alignWords(spoken: string[], page: string[]): number[] {
  const out: number[] = new Array(spoken.length).fill(-1);
  let cursor = 0;
  let misses = 0;
  for (let i = 0; i < spoken.length; i++) {
    const w = spoken[i];
    if (!w) continue;
    const lost = misses >= LOST_AFTER;
    const limit = lost ? page.length : Math.min(page.length, cursor + WINDOW);
    for (let j = cursor; j < limit; j++) {
      if (page[j] !== w) continue;
      const confirms = (k: number) => spoken[i + k] === undefined || page[j + k] === spoken[i + k];
      if (j - cursor > NEAR && !(confirms(1) && (!lost || confirms(2)))) continue;
      out[i] = j;
      cursor = j + 1;
      break;
    }
    misses = out[i] < 0 ? misses + 1 : 0;
  }
  return out;
}

/** Unmatched spoken words keep the last matched page word (the highlight stays put rather than vanishing). */
export function fillForward(map: number[]): number[] {
  const out = map.slice();
  for (let i = 1; i < out.length; i++) if (out[i] < 0) out[i] = out[i - 1];
  return out;
}

/** The index of the word being spoken at `ms` (the last one started), or -1 before the first. */
export function wordAt(words: Word[], ms: number): number {
  let lo = 0;
  let hi = words.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (words[mid][0] <= ms) {
      found = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return found;
}

/** A sentence number per page word: a new sentence starts after . ! ? (not "Mr.") and at each new block. */
export function sentenceIds(raws: string[], blocks: number[]): number[] {
  const out: number[] = [];
  let id = 0;
  for (let i = 0; i < raws.length; i++) {
    if (i > 0 && blocks[i] !== blocks[i - 1]) id++;
    out.push(id);
    const raw = raws[i];
    const ends = /[.!?]["'”’)\]]*$/.test(raw) && !(raw.endsWith('.') && ABBREVIATIONS.has(normWord(raw)));
    if (ends && i + 1 < raws.length && blocks[i + 1] === blocks[i]) id++;
  }
  return out;
}
