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

/** In the fallback, page words are only matched this far ahead of the last match... */
const WINDOW = 40;
/** ...and a match further ahead than this must be confirmed by the next word too. */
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
 * For each spoken word, the index of the same word on the page, or -1. Both run in the same order, but the voice also
 * says things the page doesn't show here (a chapter title) and skips things it shows (page numbers, a table), so a
 * word can't simply be taken from just ahead. Like a file comparison: word groups found exactly once on both sides pin
 * the two together (only pins in the same order on both sides count), and the stretches between pins are matched
 * exactly (longest common run of words).
 */
export function alignWords(spoken: string[], page: string[]): number[] {
  const out: number[] = new Array(spoken.length).fill(-1);
  alignRange(spoken, page, 0, spoken.length, 0, page.length, out);
  return out;
}

/** Stretches up to this many word pairs are matched exactly; longer ones are pinned first. */
const EXACT_CELLS = 400_000;
/** Words in a pinning group. */
const PIN = 3;

function alignRange(s: string[], p: string[], s0: number, s1: number, p0: number, p1: number, out: number[]): void {
  // Equal starts and ends match as they are.
  while (s0 < s1 && p0 < p1 && s[s0] === p[p0]) out[s0++] = p0++;
  while (s0 < s1 && p0 < p1 && s[s1 - 1] === p[p1 - 1]) out[--s1] = --p1;
  if (s0 >= s1 || p0 >= p1) return;
  if ((s1 - s0) * (p1 - p0) <= EXACT_CELLS) {
    exactMatch(s, p, s0, s1, p0, p1, out);
    return;
  }
  const pins = orderedPins(s, p, s0, s1, p0, p1);
  if (pins.length === 0) {
    nearMatch(s, p, s0, s1, p0, p1, out);
    return;
  }
  let si = s0;
  let pi = p0;
  for (const [a, b] of pins) {
    if (a < si || b < pi) continue; // overlaps the pin before it
    alignRange(s, p, si, a, pi, b, out);
    for (let k = 0; k < PIN; k++) out[a + k] = b + k;
    si = a + PIN;
    pi = b + PIN;
  }
  alignRange(s, p, si, s1, pi, p1, out);
}

/** Word groups found exactly once on each side, kept only where they run in the same order on both sides. */
function orderedPins(s: string[], p: string[], s0: number, s1: number, p0: number, p1: number): [number, number][] {
  const key = (w: string[], i: number) => `${w[i]} ${w[i + 1]} ${w[i + 2]}`;
  const count = (w: string[], from: number, to: number) => {
    const m = new Map<string, number>();
    for (let i = from; i + PIN <= to; i++) {
      const k = key(w, i);
      m.set(k, m.has(k) ? -1 : i); // -1: seen twice
    }
    return m;
  };
  const inPage = count(p, p0, p1);
  const pairs: [number, number][] = [];
  for (const [k, i] of count(s, s0, s1)) {
    const j = inPage.get(k);
    if (i >= 0 && j !== undefined && j >= 0) pairs.push([i, j]);
  }
  pairs.sort((x, y) => x[0] - y[0]);
  // Longest run of pins increasing on the page side too.
  const tails: number[] = [];
  const prev: number[] = new Array(pairs.length).fill(-1);
  for (let i = 0; i < pairs.length; i++) {
    let lo = 0;
    let hi = tails.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (pairs[tails[mid]][1] < pairs[i][1]) lo = mid + 1;
      else hi = mid;
    }
    if (lo > 0) prev[i] = tails[lo - 1];
    tails[lo] = i;
  }
  const chain: [number, number][] = [];
  for (let i = tails.length ? tails[tails.length - 1] : -1; i >= 0; i = prev[i]) chain.push(pairs[i]);
  return chain.reverse();
}

/** The longest common run of words between two short stretches. */
function exactMatch(s: string[], p: string[], s0: number, s1: number, p0: number, p1: number, out: number[]): void {
  const n = s1 - s0;
  const m = p1 - p0;
  const len = new Int32Array((n + 1) * (m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      len[i * (m + 1) + j] =
        s[s0 + i] === p[p0 + j]
          ? len[(i + 1) * (m + 1) + j + 1] + 1
          : Math.max(len[(i + 1) * (m + 1) + j], len[i * (m + 1) + j + 1]);
    }
  }
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (s[s0 + i] === p[p0 + j]) {
      out[s0 + i] = p0 + j;
      i++;
      j++;
    } else if (len[(i + 1) * (m + 1) + j] >= len[i * (m + 1) + j + 1]) {
      i++;
    } else {
      j++;
    }
  }
}

/** Fallback for a long stretch with nothing to pin: each word is looked for a little ahead of the last match. */
function nearMatch(s: string[], p: string[], s0: number, s1: number, p0: number, p1: number, out: number[]): void {
  let cursor = p0;
  for (let i = s0; i < s1; i++) {
    const limit = Math.min(p1, cursor + WINDOW);
    for (let j = cursor; j < limit; j++) {
      if (s[i] !== p[j]) continue;
      if (j - cursor > NEAR && i + 1 < s1 && p[j + 1] !== s[i + 1]) continue;
      out[i] = j;
      cursor = j + 1;
      break;
    }
  }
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

/**
 * When the voice starts block `block` of the page (the first spoken word lined up with it or with a later block, as a
 * block the voice skips, a table or picture, starts where the next one does); null when it never gets there.
 */
export function blockStartMs(words: Word[], paras: string[], block: number): number | null {
  if (words.length === 0 || block < 0 || block >= paras.length) return null;
  const blocks: number[] = [];
  const page: string[] = [];
  paras.forEach((p, b) => {
    for (const t of tokenize(p)) {
      page.push(t.norm);
      blocks.push(b);
    }
  });
  const map = alignWords(words.map((w) => normWord(w[2])), page);
  for (let i = 0; i < map.length; i++) if (map[i] >= 0 && blocks[map[i]] >= block) return words[i][0];
  return null;
}

/** When the voice reaches page word `from` (or the first word after it that it says as written); null when never. */
export function spokenStartMs(words: Word[], page: string[], from: number): number | null {
  const at = alignWords(words.map((w) => normWord(w[2])), page).findIndex((p) => p >= from);
  return at < 0 ? null : words[at][0];
}

/**
 * When page word `page` is spoken in the audio made so far; `map`: the page word of each spoken word. null when it lies
 * before the session's start or is not made yet (a new session starts there).
 */
export function seekForWord(words: Word[], map: number[], page: number): number | null {
  const start = map.find((p) => p >= 0);
  if (start === undefined || page < start) return null;
  const at = map.findIndex((p) => p >= page);
  return at < 0 ? null : words[at][0];
}

/** A seek lands this long before the block's first word, so its start is heard. */
const LEAD_MS = 150;

/**
 * Listen from here, while a session plays: seek when the block's first word has arrived (it is inside the made
 * audio); a new session starting at the block when it lies before the session's start or is not made yet.
 */
export function listenFromDecision(
  words: Word[],
  paras: string[],
  block: number,
  session: { startBlock: number; madeUntilMs: number },
): { seekMs: number } | { newSession: true } {
  if (block < session.startBlock) return { newSession: true };
  const ms = blockStartMs(words, paras, block);
  if (ms == null || ms > session.madeUntilMs) return { newSession: true };
  return { seekMs: Math.max(0, ms - LEAD_MS) };
}
