'use client';

import React from 'react';
import {
  newHighlightId,
  placeHighlight,
  pointInRects,
  sameSelectionBar,
  selectionAnchor,
  HIGHLIGHT_COLORS,
  type Highlight,
  type HighlightColor,
  type Place,
} from '@/lib/highlights';

/**
 * Highlights on the page (user, 2026-12-05, like Kindle). Places are counted in the text shown in each `data-para`
 * block (its text nodes, in order), so a highlight lands exactly on what was selected whatever the block holds.
 * Drawn with the CSS Custom Highlight API under the read-along tint; the text itself is never changed.
 */

type Registry = { set(name: string, h: unknown): void; delete(name: string): void };
function registry(): Registry | null {
  const reg = (globalThis.CSS as unknown as { highlights?: Registry })?.highlights;
  return reg && typeof (globalThis as { Highlight?: unknown }).Highlight === 'function' ? reg : null;
}
type HighlightObject = { priority: number };
const makeHighlight = (ranges: Range[]): HighlightObject =>
  new (globalThis as unknown as { Highlight: new (...r: Range[]) => HighlightObject }).Highlight(...ranges);

const clearAll = () => {
  const reg = registry();
  for (const c of HIGHLIGHT_COLORS) reg?.delete(`echo-hl-${c}`);
};

function blockOf(node: Node | null, root: HTMLElement): HTMLElement | null {
  const el = node instanceof Element ? node : node?.parentElement ?? null;
  const block = el?.closest<HTMLElement>('[data-para]') ?? null;
  return block && root.contains(block) ? block : null;
}

function textNodes(block: HTMLElement): Text[] {
  const out: Text[] = [];
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) out.push(n);
  return out;
}

/** Each block's shown text, by its `data-para` index. */
export function shownBlockTexts(root: HTMLElement | null): string[] {
  const texts: string[] = [];
  for (const el of root?.querySelectorAll<HTMLElement>('[data-para]') ?? []) {
    const i = Number(el.dataset.para);
    if (Number.isInteger(i) && i >= 0) texts[i] = textNodes(el).map((n) => n.data).join('');
  }
  for (let i = 0; i < texts.length; i++) texts[i] ??= '';
  return texts;
}

/** A point in the page (a node and offset, as selections and caret lookups give) as a block and offset. */
function placeOf(root: HTMLElement, node: Node, offset: number, blocks: HTMLElement[], atEnd: boolean): Place | null {
  const block = blockOf(node, root);
  if (block) {
    const r = document.createRange();
    r.setStart(block, 0);
    r.setEnd(node, offset);
    return { para: Number(block.dataset.para), off: r.toString().length };
  }
  // Outside any block (between blocks, on a heading row): the next block's start, or the previous block's end.
  const point = document.createRange();
  point.setStart(node, offset);
  if (!atEnd) {
    const next = blocks.find((b) => point.comparePoint(b, 0) >= 0);
    return next ? { para: Number(next.dataset.para), off: 0 } : null;
  }
  const prev = [...blocks].reverse().find((b) => point.comparePoint(b, b.childNodes.length) <= 0);
  return prev ? { para: Number(prev.dataset.para), off: Number.MAX_SAFE_INTEGER } : null;
}

function rangeFor(root: HTMLElement, from: Place, to: Place): Range | null {
  const point = (p: Place): [Node, number] | null => {
    const block = root.querySelector<HTMLElement>(`[data-para="${p.para}"]`);
    if (!block) return null;
    let left = p.off;
    const nodes = textNodes(block);
    for (const n of nodes) {
      if (left <= n.data.length) return [n, left];
      left -= n.data.length;
    }
    const last = nodes[nodes.length - 1];
    return last ? [last, last.data.length] : [block, block.childNodes.length];
  };
  const a = point(from);
  const b = point(to);
  if (!a || !b) return null;
  const r = document.createRange();
  r.setStart(a[0], a[1]);
  r.setEnd(b[0], b[1]);
  return r;
}

export type BarState =
  | { kind: 'new'; anchor: { from: Place; to: Place; text: string }; x: number; y: number }
  | { kind: 'edit'; h: Highlight; x: number; y: number }
  | { kind: 'note'; h: Highlight; x: number; y: number };

export function usePageHighlights(opts: {
  articleRef: React.RefObject<HTMLElement | null>;
  chapterId: string;
  /** This chapter's highlights. */
  highlights: Highlight[];
  /** A text key that changes when the shown blocks change (read after render). */
  textKey: () => string;
  onBlockTexts?: (chapterId: string, texts: string[]) => void;
  onAdd?: (h: Highlight) => void;
  onEdit?: (id: string, change: { color?: HighlightColor; note?: string } | 'remove') => void;
}) {
  const { articleRef, chapterId, highlights, textKey } = opts;
  const [bar, setBar] = React.useState<BarState | null>(null);
  const lastColor = React.useRef<HighlightColor>('yellow');
  const placed = React.useRef<{ h: Highlight; range: Range }[]>([]);
  const drawnKey = React.useRef<{ highlights: Highlight[] | null; text: string }>({ highlights: null, text: '' });
  const reported = React.useRef('');
  /** The shown block texts as last drawn (selections reuse them instead of walking the chapter each frame). */
  const textsRef = React.useRef<{ key: string; texts: string[] } | null>(null);
  const cbs = React.useRef(opts);
  cbs.current = opts;
  const chapterIdRef = React.useRef(chapterId);
  chapterIdRef.current = chapterId;

  // A new chapter: nothing left open from the last one.
  React.useEffect(() => setBar(null), [chapterId]);

  // Report the shown text of each block when it changes, and draw the highlights on it.
  React.useEffect(() => {
    const root = articleRef.current;
    if (!root || !chapterId) return;
    const key = `${chapterId}|${textKey()}`;
    const ranges = placed.current;
    const connected = ranges.every((p) => p.range.startContainer.isConnected && p.range.endContainer.isConnected);
    if (drawnKey.current.highlights === highlights && drawnKey.current.text === key && connected) return;
    drawnKey.current = { highlights, text: key };
    const texts = shownBlockTexts(root);
    textsRef.current = { key, texts };
    if (reported.current !== key) {
      reported.current = key;
      cbs.current.onBlockTexts?.(chapterId, texts);
    }
    placed.current = [];
    const byColor = new Map<HighlightColor, Range[]>();
    for (const h of [...highlights].sort((a, b) => a.at - b.at)) {
      const at = placeHighlight(texts, h);
      const range = at && rangeFor(root, at.from, at.to);
      if (!range) continue;
      placed.current.push({ h, range });
      byColor.set(h.color, [...(byColor.get(h.color) ?? []), range]);
    }
    const reg = registry();
    if (!reg) return;
    for (const c of HIGHLIGHT_COLORS) {
      const list = byColor.get(c);
      if (!list?.length) {
        reg.delete(`echo-hl-${c}`);
        continue;
      }
      const hl = makeHighlight(list);
      hl.priority = -1; // under the read-along tint
      reg.set(`echo-hl-${c}`, hl);
    }
  });
  React.useEffect(() => clearAll, []);

  // A selection inside the page: the bar to highlight it.
  React.useEffect(() => {
    let frame = 0;
    const check = () => {
      frame = 0;
      const root = articleRef.current;
      const sel = document.getSelection();
      if (!root || !sel || sel.isCollapsed || sel.rangeCount === 0) {
        setBar((b) => (b?.kind === 'new' ? null : b));
        return;
      }
      const range = sel.getRangeAt(0);
      if (!root.contains(range.commonAncestorContainer)) return;
      const blocks = [...root.querySelectorAll<HTMLElement>('[data-para]')];
      const start = placeOf(root, range.startContainer, range.startOffset, blocks, false);
      const end = placeOf(root, range.endContainer, range.endOffset, blocks, true);
      if (!start || !end) return;
      const key = `${chapterIdRef.current}|${cbs.current.textKey()}`;
      const texts = textsRef.current?.key === key ? textsRef.current.texts : shownBlockTexts(root);
      const anchor = selectionAnchor(texts, start, end);
      if (!anchor) return;
      const box = range.getBoundingClientRect();
      const coarse = window.matchMedia?.('(pointer: coarse)').matches;
      // On touch the phone's own menu sits above the selection: the bar goes below it.
      const next = { anchor, x: box.left + box.width / 2, y: coarse ? box.bottom + 12 : box.top - 8 };
      // Only a real change re-renders the page (a drag fires this every frame).
      setBar((b) =>
        b?.kind === 'new' && sameSelectionBar({ ...b.anchor, x: b.x, y: b.y }, { ...next.anchor, x: next.x, y: next.y })
          ? b
          : { kind: 'new', ...next },
      );
    };
    // The bar follows the selection when the page scrolls; a highlight's bar closes.
    const onScroll = () => {
      setBar((b) => (b?.kind === 'edit' ? null : b));
      if (!frame) frame = requestAnimationFrame(check);
    };
    const onChange = () => {
      if (!frame) frame = requestAnimationFrame(check);
    };
    document.addEventListener('selectionchange', onChange);
    document.addEventListener('scroll', onScroll, { capture: true, passive: true });
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener('selectionchange', onChange);
      document.removeEventListener('scroll', onScroll, { capture: true });
    };
  }, [articleRef]);

  // Escape closes the bar or the note card.
  React.useEffect(() => {
    if (!bar) return;
    const key = (e: KeyboardEvent) => e.key === 'Escape' && setBar(null);
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [bar]);

  /** A tap on the page: on a highlight's words, the bar to change it (returns true); elsewhere it closes that bar. */
  const tapAt = (x: number, y: number): boolean => {
    const sel = document.getSelection();
    if (sel && !sel.isCollapsed) return false;
    const hit = [...placed.current].reverse().find(({ range }) => pointInRects(range.getClientRects(), x, y));
    if (!hit) {
      setBar((b) => (b?.kind === 'edit' ? null : b));
      return false;
    }
    const box = hit.range.getBoundingClientRect();
    setBar({ kind: 'edit', h: hit.h, x: Math.min(Math.max(x, box.left), box.right), y: box.top - 8 });
    return true;
  };

  const add = (anchor: { from: Place; to: Place; text: string }, color: HighlightColor): Highlight => {
    lastColor.current = color;
    const h: Highlight = { id: newHighlightId(), chapter_id: chapterId, ...anchor, color, at: Date.now() };
    cbs.current.onAdd?.(h);
    document.getSelection()?.removeAllRanges();
    return h;
  };

  const actions = {
    color: (color: HighlightColor) => {
      if (!bar) return;
      if (bar.kind === 'new') add(bar.anchor, color);
      else {
        lastColor.current = color;
        cbs.current.onEdit?.(bar.h.id, { color });
      }
      setBar(null);
    },
    note: () => {
      if (!bar) return;
      const h = bar.kind === 'new' ? add(bar.anchor, lastColor.current) : bar.h;
      setBar({ kind: 'note', h, x: bar.x, y: bar.y });
    },
    saveNote: (text: string) => {
      if (bar?.kind === 'note') cbs.current.onEdit?.(bar.h.id, { note: text });
      setBar(null);
    },
    remove: () => {
      if (bar?.kind === 'edit') cbs.current.onEdit?.(bar.h.id, 'remove');
      setBar(null);
    },
    close: () => setBar(null),
  };

  return { bar, tapAt, actions };
}
