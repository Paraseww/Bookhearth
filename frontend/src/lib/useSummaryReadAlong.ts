'use client';

import { useEffect, type RefObject } from 'react';
import { normWord, type Word } from './readalong.ts';
import { HighlightCtor, buildReadAlong, highlights, pageWordAt, sentenceRangeOf, wordRange } from './readalongDom.ts';

const WORD = 'echo-summary-word';
const SENTENCE = 'echo-summary-sentence';
/** After the reader scrolls by hand, the panel does not move by itself for this long. */
const HANDS_OFF_MS = 6000;

/** While the summary is read aloud: marks the spoken sentence and word in the `[data-say]` blocks inside `root`, and
 * keeps the sentence in view. `clock` gives the audio's place in milliseconds. */
export function useSummaryReadAlong(
  root: RefObject<HTMLElement | null>,
  words: Word[] | null,
  state: 'idle' | 'loading' | 'playing' | 'paused',
  clock: () => number,
  shown: unknown,
  /** Changes when the place in the audio is moved while it is paused, so the marks move too. */
  moved: number,
) {
  const active = state === 'playing' || state === 'paused';
  useEffect(() => {
    const el = root.current;
    const reg = highlights();
    if (!el || !reg || !active || !words || words.length === 0) return;
    const blocks = [...el.querySelectorAll<HTMLElement>('[data-say]')].map((b, i) => ({ el: b, block: i }));
    const { index } = buildReadAlong(blocks, words);
    const H = HighlightCtor();
    let scrolledAt = -HANDS_OFF_MS;
    const byHand = () => {
      scrolledAt = performance.now();
    };
    let page = -1;
    let sentence = -1;
    let frame = 0;
    const draw = () => {
      const now = pageWordAt(index, words, clock());
      if (now >= 0 && now !== page) {
        page = now;
        reg.set(WORD, new H(wordRange(index, now)));
        if (index.sentence[now] !== sentence) {
          sentence = index.sentence[now];
          const range = sentenceRangeOf(index, now);
          reg.set(SENTENCE, new H(range));
          keepInView(el, range, performance.now() - scrolledAt < HANDS_OFF_MS);
        }
      }
      if (state === 'playing') frame = requestAnimationFrame(draw);
    };
    draw();
    window.addEventListener('wheel', byHand, { passive: true });
    window.addEventListener('touchmove', byHand, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('wheel', byHand);
      window.removeEventListener('touchmove', byHand);
      reg.delete(WORD);
      reg.delete(SENTENCE);
    };
  }, [root, words, state, active, clock, shown, moved]);
}

const HOVER = 'echo-summary-hover';

/** The line (sentence) of the summary under the pointer: its first word's number and all the words shown. */
function lineAt(root: HTMLElement, x: number, y: number): { from: number; page: string[]; range: Range } | null {
  const caret = document.caretRangeFromPoint?.(x, y);
  if (!caret || !(caret.startContainer instanceof Text)) return null;
  const blocks = [...root.querySelectorAll<HTMLElement>('[data-say]')].map((el, block) => ({ el, block }));
  if (!blocks.some((b) => b.el.contains(caret.startContainer))) return null;
  const { index } = buildReadAlong(blocks, []);
  const here = index.tokens.findIndex((t) => t.node === caret.startContainer && t.end >= caret.startOffset);
  if (here < 0) return null;
  const range = sentenceRangeOf(index, here);
  // Beside or below the text the caret is only the nearest one: the pointer must be on the line itself.
  if (![...range.getClientRects()].some((r) => x >= r.left - 2 && x <= r.right + 2 && y >= r.top - 3 && y <= r.bottom + 3)) return null;
  return { from: index.first[index.sentence[here]], page: index.tokens.map((t) => normWord(t.node.data.slice(t.start, t.end))), range };
}

/** Tap a line of the summary to listen from there; the line under a mouse is softly marked. */
export function summaryLineTaps(root: RefObject<HTMLElement | null>, onListenFrom: (from: number, page: string[]) => void) {
  const clear = () => highlights()?.delete(HOVER);
  return {
    onClick: (e: { clientX: number; clientY: number }) => {
      if (!root.current || !window.getSelection()?.isCollapsed) return; // selecting words, not tapping
      const line = lineAt(root.current, e.clientX, e.clientY);
      if (line) onListenFrom(line.from, line.page);
    },
    onPointerMove: (e: { clientX: number; clientY: number; pointerType: string }) => {
      const line = root.current && e.pointerType === 'mouse' ? lineAt(root.current, e.clientX, e.clientY) : null;
      if (root.current) root.current.style.cursor = line ? 'pointer' : '';
      if (line) highlights()?.set(HOVER, new (HighlightCtor())(line.range));
      else clear();
    },
    onPointerLeave: clear,
  };
}

function keepInView(el: HTMLElement, range: Range, handsOff: boolean) {
  const scroller = el.closest<HTMLElement>('[data-scroll]');
  if (!scroller || handsOff) return;
  const box = range.getBoundingClientRect();
  const view = scroller.getBoundingClientRect();
  const top = view.top + 115; // under the player, which stays at the top
  if (box.top >= top && box.bottom <= view.bottom - 24) return;
  const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  scroller.scrollBy({ top: box.top - top - view.height * 0.2, behavior: still ? 'auto' : 'smooth' });
}
