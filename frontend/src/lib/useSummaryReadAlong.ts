'use client';

import { useEffect, type RefObject } from 'react';
import type { Word } from './readalong.ts';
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
  }, [root, words, state, active, clock, shown]);
}

function keepInView(el: HTMLElement, range: Range, handsOff: boolean) {
  const scroller = el.closest<HTMLElement>('[data-scroll]');
  if (!scroller || handsOff) return;
  const box = range.getBoundingClientRect();
  const view = scroller.getBoundingClientRect();
  const top = view.top + 90; // under the player, which stays at the top
  if (box.top >= top && box.bottom <= view.bottom - 24) return;
  const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  scroller.scrollBy({ top: box.top - top - view.height * 0.2, behavior: still ? 'auto' : 'smooth' });
}
