'use client';

import { listenMinutes } from '@/lib/listenTime';
import { fusesPageBreaks, showsPages } from '@/lib/books';
import React from 'react';
import { Chapter } from '@/lib/types';
import { ReaderDisplaySettings } from './ReaderDisplayModal';
import { ChapterLoading } from '@/components/ChapterLoading';
import { ContentsGrid } from './ContentsGrid';
import { contentsTokenIndex, extractContentsBlocks } from '@/lib/contents';
import { blendsLikeText, extractFormulas, formulaAlt, formulaTokenIndex, inkOnly, pictureWidth, zoomView, type Formula } from '@/lib/formulas';
import { blockText, htmlProp, needsChapterText } from '@/lib/epubHtml';
import { leadingTitleBlocks } from '@/lib/titleLines';
import { captionText } from '@/lib/captions';
import { formulaUrl } from '@/lib/api';
import { fuseHeadingPair, headingText, isSubheading } from '@/lib/headings';
import { seekForWord, type Word } from '@/lib/readalong';
import { HighlightCtor, buildReadAlong, highlights, pageWordAt, sentenceAtPoint, sentenceRangeOf, wordRange, type ReadAlongIndex } from '@/lib/readalongDom';
import { onTime } from '@/lib/playbackClock';
import { paraFraction, snippetOf, wordAround } from '@/lib/reading';
import { ReadingSpotTracker, readTo, savesJump, type SpotCandidate } from '@/lib/readingSpot';
import type { Highlight, HighlightColor } from '@/lib/highlights';
import { usePageHighlights } from './usePageHighlights';
import { HighlightBar } from './HighlightBar';
import { ChapterOpening } from './ChapterOpening';
import { numberWord, dropChapterNumber, openingIndexes } from '@/lib/chapterHead';

interface ReaderCanvasProps {
  chapter: Chapter | null;
  /** The book ends with this chapter: "The End" after its text (`firstTime`: the words fade in). */
  ending?: { title: string; chapters: number; listening: string; firstTime: boolean; stamps?: React.ReactNode } | null;
  onBackToShelf?: () => void;
  /** The last chapter is reached for the first time: its opening lights up once (ChapterOpening). */
  lastChapterSurprise?: boolean;
  onLastChapterPlayed?: () => void;
  book?: { format?: string | null; book_id?: string | null } | null;
  settings: ReaderDisplaySettings;
  useCleanScript: boolean;
  onShowPageText?: () => void;
  isEnhancingLayout?: boolean;
  /** The reader's AI plan is at its limit: a quiet line under the title. */
  restNote?: string | null;
  isAiConfigured?: boolean;
  /** Keys `${chapterId}:extract` being worked on. */
  fixingKeys?: Set<string>;
  /** The blocks as shown (one per `data-para` index), reported when they change. */
  onParagraphs?: (chapterId: string, paras: string[]) => void;
  /** The voice reads from here: a block's margin ▶ (its start; user, 2026-12-06), or a tapped line (user, 2026-12-26):
   * `word` is where the line starts in the block's text, `ms` when it is spoken in the audio already made. */
  onListenFrom?: (para: number, word?: number, ms?: number | null) => void;
  /** Scroll this block into view and let it glow briefly; a new `key` repeats it. */
  glow?: { para: number; key: number; word?: number; resume?: boolean } | null;
  /** Called once the glow has been shown. */
  onGlowDone?: () => void;
  /** When each word of the loaded narration is spoken (read-along); null when there is none for this chapter. */
  words?: Word[] | null;
  /** The block being spoken and where the spoken word starts in its text, whenever the word changes. */
  onSpokenBlock?: (block: number, word: number) => void;
  /** The block near the top of the screen, reported once scrolling has stopped for a moment (where the reader is now). */
  onReadingSpot?: (chapterId: string, spot: SpotCandidate & { at: number }) => void;
  /** A contents link in an EPUB chapter was chosen: its `data-echo-chapter` and `data-echo-block` values
   * (see lib/epubHtml.linkTarget). */
  onOpenLink?: (chapter: string | null, block: string | null) => void;
  /** This chapter's highlights, drawn on the page; a new one, a change (colour, note) or a removal. */
  pageHighlights?: Highlight[];
  onAddHighlight?: (h: Highlight) => void;
  onEditHighlight?: (id: string, change: { color?: HighlightColor; note?: string } | 'remove') => void;
  /** The text shown in each block (highlights count their places in it), reported when it changes. */
  onBlockTexts?: (chapterId: string, texts: string[]) => void;
}

/** Continue: the word where listening stopped, marked inside its glowing block (user, 2026-12-05). */
function markResumeWord(block: HTMLElement, at: number | undefined) {
  const reg = highlights();
  reg?.delete('echo-resume-word');
  if (!reg || at === undefined) return;
  const nodes: Text[] = [];
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) nodes.push(n);
  const w = wordAround(nodes.map((n) => n.data).join(''), at);
  if (!w) return;
  const point = (off: number): [Text, number] | null => {
    for (const n of nodes) {
      if (off <= n.data.length) return [n, off];
      off -= n.data.length;
    }
    return null;
  };
  const a = point(w.start);
  const b = point(w.end);
  if (!a || !b) return;
  const range = new Range();
  range.setStart(a[0], a[1]);
  range.setEnd(b[0], b[1]);
  const h = new (HighlightCtor())(range) as { priority: number };
  h.priority = 2; // over the reader's own highlights and the read-along tint
  reg.set('echo-resume-word', h);
}
const clearResumeWord = () => highlights()?.delete('echo-resume-word');

function clearHighlights() {
  const reg = highlights();
  reg?.delete('echo-word');
  reg?.delete('echo-sentence');
}

/** The element that scrolls the reader (the page itself when nothing inside scrolls). */
function scrollerOf(el: HTMLElement | null): HTMLElement | null {
  for (let p = el?.parentElement; p; p = p.parentElement) {
    const o = getComputedStyle(p).overflowY;
    if ((o === 'auto' || o === 'scroll') && p.scrollHeight > p.clientHeight) return p;
  }
  return null;
}

const NO_HIGHLIGHTS: Highlight[] = [];

export const ReaderCanvas: React.FC<ReaderCanvasProps> = ({
  ending,
  onBackToShelf,
  lastChapterSurprise = false,
  onLastChapterPlayed,
  chapter,
  book,
  settings,
  useCleanScript,
  onShowPageText,
  isEnhancingLayout = false,
  restNote = null,
  fixingKeys,
  onParagraphs,
  onListenFrom,
  glow = null,
  onGlowDone,
  words = null,
  onSpokenBlock,
  onReadingSpot,
  pageHighlights = NO_HIGHLIGHTS,
  onAddHighlight,
  onEditHighlight,
  onBlockTexts,
  onOpenLink,
}) => {
  const articleRef = React.useRef<HTMLElement>(null);
  const parasRef = React.useRef<string[]>([]);
  const sentRef = React.useRef('');
  const glowDone = React.useRef<number | null>(null);
  // One HTML object per EPUB block text, so React never rewrites an unchanged block (lib/epubHtml.htmlProp).
  const htmlCache = React.useRef(new Map<string, { __html: string }>());
  // The block under the pointer (or last tapped): its margin tick button shows at `top`.
  const [hover, setHover] = React.useState<{ para: number; top: number } | null>(null);
  // The ▶ stays a moment after the pointer leaves the text, so it can be reached without hurrying.
  const hideTimer = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const keepHover = () => clearTimeout(hideTimer.current);
  const hideHoverSoon = () => {
    clearTimeout(hideTimer.current);
    hideTimer.current = setTimeout(() => setHover(null), 600);
  };
  React.useEffect(() => () => clearTimeout(hideTimer.current), []);
  const chapterId = chapter?.id ?? '';

  // A new chapter: no tick button left over at an old position, and no glow left on a reused block.
  React.useEffect(() => {
    setHover(null);
    for (const el of articleRef.current?.querySelectorAll('.echo-spot-glow') ?? []) el.classList.remove('echo-spot-glow');
  }, [chapterId]);

  // Report the shown blocks whenever they change (after render, from the list built below).
  React.useEffect(() => {
    const list = parasRef.current;
    const key = `${chapterId}|${list.length}|${list.reduce((n, p) => n + p.length, 0)}|${list[0] ?? ''}|${list[list.length - 1] ?? ''}`;
    if (!chapterId || key === sentRef.current) return;
    sentRef.current = key;
    onParagraphs?.(chapterId, parasRef.current);
  });

  // Where the reader is now: the block at the top of the reading band (15% down the screen), saved 1.5 s after the
  // page stops scrolling, and when the chapter closes or the tab is hidden. Only the reader's own scrolling (wheel,
  // touch, keys, mouse) or a jump to a resume spot counts: opening a chapter or the page following the voice saves
  // nothing (lib/readingSpot.ts).
  const readingSpotCb = React.useRef(onReadingSpot);
  readingSpotCb.current = onReadingSpot;
  const spotJump = React.useRef<((para: number) => void) | null>(null);
  /** Tells the reading-spot tracker a mark was placed (so an older scroll spot is not saved after it). */
  const spotMarked = React.useRef<(() => void) | null>(null);
  React.useEffect(() => {
    if (!chapterId) return;
    const tracker = new ReadingSpotTracker();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let frame = 0;
    const candidate = (para: number): SpotCandidate => {
      const paras = parasRef.current;
      return { para, snippet: snippetOf(paras[para] ?? ''), fraction: paraFraction(paras, para) };
    };
    const bandTop = (): number | null => {
      const band = window.innerHeight * 0.15;
      for (const el of articleRef.current?.querySelectorAll<HTMLElement>('[data-para]') ?? []) {
        if (el.getBoundingClientRect().bottom > band) {
          const p = Number(el.getAttribute('data-para'));
          return Number.isFinite(p) ? p : null;
        }
      }
      return null;
    };
    const measure = () => {
      frame = 0;
      const p = bandTop();
      if (p === null) return;
      const blocks = articleRef.current?.querySelectorAll<HTMLElement>('[data-para]');
      const end = blocks?.[blocks.length - 1]?.getBoundingClientRect().bottom ?? Infinity;
      tracker.bandTop(readTo(candidate(p), end, window.innerHeight));
    };
    const flush = () => {
      clearTimeout(timer);
      const c = tracker.take();
      if (c) readingSpotCb.current?.(chapterId, c);
    };
    const later = () => {
      clearTimeout(timer);
      timer = setTimeout(flush, 1500);
    };
    const onScroll = () => {
      tracker.scrolled();
      if (!frame) frame = requestAnimationFrame(measure);
      later();
    };
    const onPage = (e: Event) => !(e.target as HTMLElement | null)?.closest?.('input, textarea, select, [contenteditable], [data-audio-bar]');
    const moved = (e: Event) => {
      if (onPage(e)) tracker.moved();
    };
    // A click is not reading movement; only scrolling while the mouse is down (the scrollbar) is.
    const pressed = (e: Event) => {
      if (onPage(e)) tracker.pressed();
    };
    const released = () => tracker.released();
    const keys = (e: KeyboardEvent) => {
      if (onPage(e) && ['PageUp', 'PageDown', 'ArrowUp', 'ArrowDown', 'Home', 'End', ' '].includes(e.key)) tracker.moved();
    };
    const wheel = () => tracker.moved();
    const hidden = () => {
      if (document.visibilityState === 'hidden') flush();
    };
    spotJump.current = (para) => {
      tracker.jumped(candidate(para));
      later();
    };
    spotMarked.current = () => tracker.marked();
    document.addEventListener('scroll', onScroll, { capture: true, passive: true });
    window.addEventListener('wheel', wheel, { passive: true });
    window.addEventListener('touchmove', moved, { passive: true });
    window.addEventListener('mousedown', pressed, { passive: true });
    window.addEventListener('mouseup', released, { passive: true });
    window.addEventListener('keydown', keys);
    window.addEventListener('pagehide', flush);
    document.addEventListener('visibilitychange', hidden);
    return () => {
      flush();
      cancelAnimationFrame(frame);
      spotJump.current = null;
      spotMarked.current = null;
      document.removeEventListener('scroll', onScroll, { capture: true });
      window.removeEventListener('wheel', wheel);
      window.removeEventListener('touchmove', moved);
      window.removeEventListener('mousedown', pressed);
      window.removeEventListener('mouseup', released);
      window.removeEventListener('keydown', keys);
      window.removeEventListener('pagehide', flush);
      document.removeEventListener('visibilitychange', hidden);
    };
  }, [chapterId]);

  // EPUB contents links have no address (only the chapter they open): make them reachable and announced as links.
  React.useEffect(() => {
    for (const a of articleRef.current?.querySelectorAll<HTMLElement>('a[data-echo-chapter]') ?? []) {
      a.setAttribute('role', 'link');
      a.tabIndex = 0;
    }
  });

  // Highlights: select words for the bar; tap a highlight to change it (usePageHighlights).
  const pageHl = usePageHighlights({
    articleRef,
    chapterId,
    highlights: pageHighlights,
    textKey: () => {
      const list = parasRef.current;
      return `${list.length}|${list.reduce((n, p) => n + p.length, 0)}|${list[0] ?? ''}|${list[list.length - 1] ?? ''}`;
    },
    onBlockTexts,
    onAdd: onAddHighlight,
    onEdit: onEditHighlight,
  });

  const openLink = (e: React.SyntheticEvent) => {
    const link = (e.target as HTMLElement).closest?.('a[data-echo-chapter]');
    if (!link) return false;
    e.preventDefault();
    onOpenLink?.(link.getAttribute('data-echo-chapter'), link.getAttribute('data-echo-block'));
    return true;
  };


  // Continue: bring the saved block to the middle of the screen and let it glow for a moment.
  React.useEffect(() => {
    if (!glow || glowDone.current === glow.key) return;
    const el = articleRef.current?.querySelector<HTMLElement>(`[data-para="${glow.para}"]`);
    if (!el) return;
    glowDone.current = glow.key;
    if (savesJump(glow)) spotJump.current?.(glow.para);
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ block: 'center', behavior: still ? 'auto' : 'smooth' });
    el.classList.remove('echo-spot-glow');
    void el.offsetWidth; // restart the glow when it runs twice on the same block
    el.classList.add('echo-spot-glow');
    const done = () => el.classList.remove('echo-spot-glow');
    el.addEventListener('animationend', done, { once: true });
    markResumeWord(el, glow.word);
    onGlowDone?.();
  });
  // The marked word stays until the voice plays again or another chapter opens.
  React.useEffect(
    () =>
      onTime((_ms, playing) => {
        if (playing) clearResumeWord();
      }),
    [],
  );
  React.useEffect(() => clearResumeWord, [chapterId]);

  // ---- Read-along: the spoken sentence and word are highlighted; the page follows the voice. ----
  const indexRef = React.useRef<ReadAlongIndex | null>(null);
  const [following, setFollowing] = React.useState(true);
  const followingRef = React.useRef(true);
  const spokenBlockCb = React.useRef(onSpokenBlock);
  spokenBlockCb.current = onSpokenBlock;
  const sentenceRange = React.useRef<Range | null>(null);
  const indexKey = React.useRef<{ words: Word[] | null; text: string }>({ words: null, text: '' });
  /** Where each page word starts in its block's text (for the listening spot). */
  const tokenOffs = React.useRef<number[]>([]);

  // Line the spoken words up with the page's words, again whenever the narration or the shown text changes.
  React.useEffect(() => {
    const list = parasRef.current;
    const text = `${chapterId}|${list.length}|${list.reduce((n, p) => n + p.length, 0)}|${list[0] ?? ''}`;
    // Also rebuild when React replaced the text nodes (a fix mark added, same length).
    const toks = indexRef.current?.tokens;
    const connected = !toks || toks.length === 0 || (toks[0].node.isConnected && toks[toks.length - 1].node.isConnected);
    if (indexKey.current.words === words && indexKey.current.text === text && connected) return;
    indexKey.current = { words, text };
    indexRef.current = null;
    sentenceRange.current = null;
    clearHighlights();
    const root = articleRef.current;
    if (!root || !words || words.length === 0) return;
    const blocks = [...root.querySelectorAll<HTMLElement>('[data-para]')].map((el) => ({ el, block: Number(el.dataset.para) }));
    const built = buildReadAlong(blocks, words);
    tokenOffs.current = built.offs;
    indexRef.current = built.index;
  });
  React.useEffect(() => () => clearHighlights(), []);

  // Follow the clock: highlight when the spoken word changes; scroll when the sentence leaves the middle of the screen.
  React.useEffect(() => {
    if (!words || words.length === 0) return;
    let lastPage = -2;
    let lastSentence = -1;
    let lastIndex: ReadAlongIndex | null = null;
    let wasPlaying = false;
    return onTime((ms, playing) => {
      const index = indexRef.current;
      const reg = highlights();
      if (playing && !wasPlaying) {
        followingRef.current = true;
        setFollowing(true);
      }
      wasPlaying = playing;
      if (!index || !reg) return;
      if (index !== lastIndex) {
        // Rebuilt for new text: draw again from scratch.
        lastIndex = index;
        lastPage = -2;
        lastSentence = -1;
      }
      const page = pageWordAt(index, words, ms);
      if (page === lastPage) return;
      lastPage = page;
      if (page < 0) {
        clearHighlights();
        lastSentence = -1;
        return;
      }
      const H = HighlightCtor();
      const tok = index.tokens[page];
      reg.set('echo-word', new H(wordRange(index, page)));
      spokenBlockCb.current?.(tok.block, tokenOffs.current[page] ?? 0);
      const sid = index.sentence[page];
      if (sid === lastSentence) return;
      lastSentence = sid;
      const sentence = sentenceRangeOf(index, page);
      reg.set('echo-sentence', new H(sentence));
      sentenceRange.current = sentence;
      // Keep the sentence in the middle band of the screen, between the top bar and the audio bar.
      const box = sentence.getBoundingClientRect();
      const bandTop = 90;
      const bandBottom = window.innerHeight - 140;
      if (followingRef.current && playing && (box.top < bandTop || box.bottom > bandBottom)) {
        bringIntoView(box);
      }
    });
  }, [words]);

  // Scrolling by hand pauses following (until "Back to the voice" or the next play).
  React.useEffect(() => {
    if (!words || words.length === 0) return;
    const pause = () => {
      if (!followingRef.current) return;
      followingRef.current = false;
      setFollowing(false);
    };
    // Touch and keys count only on the page: not typing, not dragging the audio bar's seek line.
    const onPage = (e: Event) => !(e.target as HTMLElement | null)?.closest?.('input, textarea, select, [contenteditable], [data-audio-bar]');
    const keys = (e: KeyboardEvent) => {
      if (onPage(e) && ['PageUp', 'PageDown', 'ArrowUp', 'ArrowDown', 'Home', 'End', ' '].includes(e.key)) pause();
    };
    const moved = (e: Event) => {
      if (onPage(e)) pause();
    };
    // A mouse wheel scrolls the page wherever the pointer is (also over the audio bar).
    window.addEventListener('wheel', pause, { passive: true });
    window.addEventListener('touchmove', moved, { passive: true });
    window.addEventListener('keydown', keys);
    return () => {
      window.removeEventListener('wheel', pause);
      window.removeEventListener('touchmove', moved);
      window.removeEventListener('keydown', keys);
    };
  }, [words]);

  // ---- Tap a line to listen from there. A double click selects a word, so a tap waits a moment to be sure. ----
  const tapTimer = React.useRef<number | undefined>(undefined);
  const dismissing = React.useRef(false); // the press only closed a selection or a bar
  const lineHover = React.useRef(false);
  React.useEffect(() => () => window.clearTimeout(tapTimer.current), [chapterId]);
  React.useEffect(() => () => void highlights()?.delete('echo-line-hover'), []);
  const blockOf = (target: EventTarget) => (target as HTMLElement).closest?.<HTMLElement>('[data-para]') ?? null;
  const tapToListen = (e: React.MouseEvent<HTMLElement>) => {
    window.clearTimeout(tapTimer.current);
    const el = blockOf(e.target);
    if (!onListenFrom || !el || e.detail > 1 || dismissing.current || !document.getSelection()?.isCollapsed) return;
    const line = sentenceAtPoint(el, e.clientX, e.clientY);
    if (!line) return;
    tapTimer.current = window.setTimeout(() => {
      const index = indexRef.current;
      const { startContainer: node, startOffset } = line.range;
      const page = index ? index.tokens.findIndex((t) => t.node === node && t.start === startOffset) : -1;
      const ms = index && words && page >= 0 ? seekForWord(words, index.map, page) : null;
      followingRef.current = true;
      setFollowing(true);
      spotMarked.current?.();
      onListenFrom(Number(el.dataset.para), line.at, ms);
    }, 260);
  };
  /** While the voice is on, the line under the mouse is softly marked: a tap goes there. */
  const markLine = (e: React.PointerEvent<HTMLElement> | null) => {
    const el = e && words && words.length > 0 && e.buttons === 0 ? blockOf(e.target) : null;
    const line = e && el ? sentenceAtPoint(el, e.clientX, e.clientY) : null;
    if (line) highlights()?.set('echo-line-hover', new (HighlightCtor())(line.range));
    else if (lineHover.current) highlights()?.delete('echo-line-hover');
    lineHover.current = line !== null;
  };

  const backToVoice = () => {
    followingRef.current = true;
    setFollowing(true);
    const range = sentenceRange.current;
    if (range) bringIntoView(range.getBoundingClientRect());
  };

  /** Scrolls so a box (the spoken sentence) sits a third of the way down the screen. */
  function bringIntoView(box: DOMRect) {
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const by = box.top - window.innerHeight * 0.35;
    (scrollerOf(articleRef.current) ?? window).scrollBy({ top: by, behavior: still ? 'auto' : 'smooth' });
  }

  const pointAt = (e: React.PointerEvent<HTMLElement>) => {
    if (!onListenFrom) return;
    const target = (e.target as HTMLElement).closest<HTMLElement>('[data-para]');
    const root = articleRef.current;
    if (!target || !root || !root.contains(target)) return;
    const para = Number(target.dataset.para);
    const top = target.getBoundingClientRect().top - root.getBoundingClientRect().top;
    setHover((h) => (h && h.para === para && Math.abs(h.top - top) < 1 ? h : { para, top }));
  };

  if (!chapter) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-12 text-center text-muted">
        <p className="font-serif text-sm">Choose a chapter from the list to begin reading.</p>
      </div>
    );
  }

  // Parse chapter title into a refined book eyebrow and main title
  const parseHeaderInfo = () => {
    const raw = (chapter.title || '').trim();

    // Contents, title page, notes, index and similar parts carry only their own name, as in a book.
    if (chapter.kind === 'front' || chapter.kind === 'back') {
      return { eyebrow: '', mainTitle: raw };
    }

    // Explicit chapter_number available
    if (chapter.chapter_number) {
      // "Chapter 3: Something", "Chapter IV - Something", "Chapter Three: Something"
      const subMatch = raw.match(/^chapter\s+[\w-]+\s*[:\-–—]\s*(.+)$/i);
      const n = chapter.chapter_number;
      const title = subMatch ? subMatch[1].trim() : raw.replace(/^chapter\s+[\w-]+\s*/i, '').trim() || `Chapter ${n}`;
      // "Chapter Two" spelled out; a number in front of the title that repeats it ("II: …") is dropped.
      return { eyebrow: `CHAPTER ${numberWord(n)}`, mainTitle: dropChapterNumber(title, n) };
    }

    // Pattern: "Chapter 8: Discovering Our Different Emotional Needs"
    const match = raw.match(/^(chapter\s+\d+|part\s+[ivx\d]+|section\s+\d+)\s*[:\-–—]\s*(.+)$/i);
    if (match) {
      return {
        eyebrow: match[1].toUpperCase(),
        mainTitle: match[2].trim(),
      };
    }

    // Pattern: Just "Chapter 8"
    const simpleChapter = raw.match(/^chapter\s+(\d+)$/i);
    if (simpleChapter) {
      return {
        eyebrow: `CHAPTER ${simpleChapter[1]}`,
        mainTitle: `Chapter ${simpleChapter[1]}`,
      };
    }

    // Non-numbered standard sections (e.g. Introduction, Acknowledgments)
    const stdMatch = raw.match(/^(introduction|prologue|epilogue|preface|foreword|acknowledgments|acknowledgements|dedication|conclusion|afterword|about the author)/i);
    if (stdMatch) {
      return {
        eyebrow: stdMatch[1].toUpperCase(),
        mainTitle: raw,
      };
    }

    // Fallback: a named section without a number ("The Boy Who Lived")
    return {
      eyebrow: 'CHAPTER',
      mainTitle: raw,
    };
  };

  const { eyebrow, mainTitle } = parseHeaderInfo();

  const rawContent =
    useCleanScript && chapter.clean_script
      ? chapter.clean_script
      : chapter.enhanced_layout_text
      ? chapter.enhanced_layout_text
      : chapter.text || chapter.preview_text || '';

  // Rebuilt contents pages become one token paragraph each, so the clean-up below leaves them whole.
  const { text: withoutContents, blocks: contentsBlocks } = extractContentsBlocks(rawContent);
  // Equations, figures, tables, charts and contents pages cut from the page as pictures: one token paragraph
  // each, drawn as the picture below.
  const { text: contentWithoutContents, formulas } = extractFormulas(withoutContents);

  // Split content into clean paragraphs and normalize duplicated / modifier quotes and spaces
  let preprocessedContent = contentWithoutContents
    .replace(/[\u201c\u201d\u201e\u201f\u02ba\u2033\u2036\u00ab\u00bb]/g, '"')
    .replace(/"+/g, '"')
    .replace(/[\u2018\u2019\u201a\u201b\u02b9\u02bc\u02bd\u2032\u2035\u0060\u00b4]/g, "'")
    .replace(/'+/g, "'")
    .replace(/[\xa0\u202f\u2007\u200b\u0231]/g, ' ')
    .replace(/[ \t]+/g, ' ');

  // Separate any squished markdown table rows that were flattened into single lines with "| |"
  preprocessedContent = preprocessedContent.replace(/\|\s*\|\s*/g, '|\n| ');

  // One list item per block. Extracted lists arrive as consecutive lines ("1. ...", "2. ..."),
  // which would otherwise be drawn as a single item with the rest run together.
  preprocessedContent = preprocessedContent
    .replace(/\r\n?/g, '\n')
    .replace(/\n[ \t]*(?=(?:\d{1,3}[.)]|[•*-])[ \t]+\S)/g, '\n\n');

  // Split inlined list items that were flattened: e.g. "Sentence. 2. Next item" or '..." 2. "Next item"'
  preprocessedContent = preprocessedContent.replace(/([.?!]["'”’]?)\s+(?=(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+["'(]?[A-Z])/g, '$1\n\n');





  // Clean any remaining unmapped control codes. Unreadable characters (U+FFFD) stay: they are
  // marked as extraction problems so the reader can fix them.
  preprocessedContent = preprocessedContent.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/g, '');

  const allParagraphs = preprocessedContent
    .split(/\n\s*\n|\r\n\s*\r\n/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0);

  // Normalize string for fuzzy comparison (remove punctuation, lowercase, collapse spaces)
  const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, '');

  const fullTitleNorm = norm(chapter.title || '');
  const mainTitleNorm = norm(mainTitle || '');
  const eyebrowNorm = norm(eyebrow || '');
  const chNum = chapter.chapter_number || chapter.index;
  const chLabelNorm = chNum ? norm(`chapter ${chNum}`) : '';
  const chFullNorm = chNum && mainTitle ? norm(`chapter ${chNum} ${mainTitle}`) : '';
  const eyebrowMainNorm = norm(`${eyebrow} ${mainTitle}`);

  // Target sets that represent chapter header identifiers
  const targetCombinations = new Set(
    [
      fullTitleNorm,
      mainTitleNorm,
      eyebrowNorm,
      chLabelNorm,
      chFullNorm,
      eyebrowMainNorm,
      // Texts made before parts had book names may still open with Echo's old label.
      'frontmatter',
      'backmatter',
    ].filter(Boolean)
  );

  // Targets for inline prefix stripping (e.g. "Acknowledgments I thank...", "Introduction A week after...")
  const prefixTargets = [
    chapter.title,
    mainTitle,
    eyebrow,
    (chapter.title || '').replace(/^chapter\s+\d+\s*[:\-–—]\s*/i, ''),
    'Acknowledgments',
    'Acknowledgements',
    'Introduction',
    'Preface',
    'Prologue',
    'Epilogue',
    'Dedication',
    'Foreword',
    'Afterword',
    'Conclusion',
  ]
    .filter((t): t is string => Boolean(t && t.length >= 3))
    .sort((a, b) => b.length - a.length);

  const candidateParagraphs = [...allParagraphs];

  // Scenario A: Check if the first paragraph starts with an inline section title prefix
  if (candidateParagraphs.length > 0) {
    const firstP = candidateParagraphs[0];
    for (const target of prefixTargets) {
      const escaped = target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const regex = new RegExp(`^${escaped}[\\s:\\-–—]+`, 'i');
      const match = firstP.match(regex);
      if (match) {
        const remainder = firstP.slice(match[0].length).trim();
        if (remainder && /^[A-Z0-9"“'‘]/.test(remainder)) {
          candidateParagraphs[0] = remainder;
          break;
        }
      }
    }
  }

  // Scenario B: Deduplicate standalone or split lines that make up the title / chapter label
  let removedCount = 0;
  let accumNorm = '';

  for (let i = 0; i < Math.min(6, candidateParagraphs.length); i++) {
    const p = candidateParagraphs[i].trim();
    const pNorm = norm(p);

    if (!pNorm) {
      removedCount = i + 1;
      continue;
    }

    // Filter out standalone page numbers (e.g. "15", "Page 15")
    if (/^\d{1,4}$/.test(p) || /^page\s+\d+$/i.test(p)) {
      removedCount = i + 1;
      continue;
    }

    const newAccum = accumNorm + pNorm;

    const isExactMatch =
      targetCombinations.has(newAccum) ||
      targetCombinations.has(pNorm) ||
      /^chapter\d+$/i.test(pNorm) ||
      /^(part|section)\d+$/i.test(pNorm);

    const isPrefixOfAny = [
      fullTitleNorm,
      chFullNorm,
      eyebrowMainNorm,
      mainTitleNorm,
    ].some((t) => t && t.startsWith(newAccum) && newAccum.length < t.length);

    const isSentenceEnding = /[.?!]["'”’]?$/.test(p);
    const isCandidatePrefix = isPrefixOfAny && !isSentenceEnding && p.length < 150;

    if (isExactMatch) {
      removedCount = i + 1;
      accumNorm = newAccum;
      if (
        newAccum === fullTitleNorm ||
        newAccum === chFullNorm ||
        newAccum === eyebrowMainNorm ||
        newAccum === mainTitleNorm
      ) {
        break; // Full title completely consumed
      }
    } else if (isCandidatePrefix) {
      accumNorm = newAccum;
      removedCount = i + 1;
    } else {
      break; // Reached real body prose
    }
  }

  const cleanParagraphs = candidateParagraphs
    .slice(removedCount)
    .filter((p) => !/^\d{1,4}$/.test(p.trim()) && !/^page\s+\d+$/i.test(p.trim()));

  // Detect tables in text (e.g. markdown comparison tables)
  const isTable = (para: string): boolean => {
    const trimmed = para.trim();
    if (!trimmed) return false;
    const cleanLines = trimmed
      .replace(/\|\s*\|\s*/g, '|\n|')
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
    if (cleanLines.length < 2) return false;
    return cleanLines.every((l) => l.startsWith('|') && l.endsWith('|'));
  };

  // Fuse paragraphs artificially severed across PDF page breaks
  const fusedParagraphs: string[] = [];
  for (const para of cleanParagraphs) {
    if (fusedParagraphs.length === 0) {
      fusedParagraphs.push(para);
      continue;
    }

    if (!fusesPageBreaks(book)) {
      fusedParagraphs.push(para);
      continue;
    }

    const prev = fusedParagraphs[fusedParagraphs.length - 1];
    if (contentsTokenIndex(prev) !== null || contentsTokenIndex(para) !== null
        || formulaTokenIndex(prev) !== null || formulaTokenIndex(para) !== null) {
      fusedParagraphs.push(para);
      continue;
    }
    const isPrevTable = isTable(prev);
    const isCurrTable = isTable(para);

    // If both are table blocks across page break, fuse them into one continuous table!
    if (isPrevTable && isCurrTable) {
      fusedParagraphs[fusedParagraphs.length - 1] = `${prev}\n${para}`;
      continue;
    }
    if (isPrevTable || isCurrTable) {
      fusedParagraphs.push(para);
      continue;
    }

    const isPrevList = /^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+/.test(prev);
    const isCurrList = /^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+/.test(para);
    if (isPrevList || isCurrList) {
      fusedParagraphs.push(para);
      continue;
    }
    // A caption ([Figure …] or *Figure …*) stands alone: never joined to the paragraph before or after it.
    const isPrevCaption = (prev.startsWith('[') && prev.endsWith(']')) || captionText(prev) !== null;
    const isCurrCaption = (para.startsWith('[') && para.endsWith(']')) || captionText(para) !== null;
    const isPrevSub = isSubheading(prev);
    const isCurrSub = isSubheading(para);

    const endsWithTerminal = /[.?!:—–…]$|[.?!]["']$/.test(prev);
    const startsWithLower = /^[a-z]/.test(para);
    const hyphenMatch = /(\b[a-zA-Z]+)-$/.exec(prev);

    const glued = fuseHeadingPair(prev, para);
    if (glued !== null) {
      fusedParagraphs[fusedParagraphs.length - 1] = glued;
      continue;
    }

    if (!isCurrList && !isPrevCaption && !isCurrCaption && !isPrevSub && !isCurrSub) {
      if (hyphenMatch) {
        fusedParagraphs[fusedParagraphs.length - 1] = prev.slice(0, -1) + para;
        continue;
      }
      if (startsWithLower || !endsWithTerminal) {
        fusedParagraphs[fusedParagraphs.length - 1] = `${prev} ${para}`;
        continue;
      }
    }

    fusedParagraphs.push(para);
  }

  const isFixing = (key: string) => Boolean(fixingKeys?.has(`${chapter.id}:${key}`));
  const extracting = isFixing('extract');

  // Only on the extracted text (the cleaned narration is a different text).
  const showsExtractedText = !(useCleanScript && chapter.clean_script) && Boolean(chapter.enhanced_layout_text);

  const fontClass = settings.font === 'serif' ? 'font-bookerly' : 'font-reader-sans';
  const estMinutes = Math.max(1, Math.round(listenMinutes({ word_count: chapter.word_count || 1 })));

  const paragraphSpacing =
    settings.lineHeight <= 1.5
      ? 'space-y-4'
      : settings.lineHeight >= 2.0
      ? 'space-y-8'
      : 'space-y-6';

  // A plain body paragraph (not a heading, table, list item, caption or contents grid).
  const isProse = (p: string | undefined): boolean =>
    p !== undefined &&
    contentsTokenIndex(p) === null &&
    formulaTokenIndex(p) === null &&
    !isTable(p) &&
    !isSubheading(p) &&
    !(p.startsWith('[') && p.endsWith(']')) &&
    !/^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+/.test(p) &&
    !(p.endsWith(':') && p.length < 90);

  // EPUB books: the chapter's own HTML, cleaned on the server (safe tags only, never the book's CSS), one block
  // each. The clean narration script, when shown, is plain text and takes the usual path.
  const bookBlocks = !(useCleanScript && chapter.clean_script) && chapter.html_blocks?.length ? chapter.html_blocks : null;
  // The chapter's own title lines are already shown above the text.
  const epubBlocks = bookBlocks ? bookBlocks.slice(leadingTitleBlocks(bookBlocks.map(blockText), chapter.title || '')) : null;

  parasRef.current = epubBlocks ? epubBlocks.map(blockText) : fusedParagraphs;

  /** An equation, figure, table, chart or contents page cut from the page (or an EPUB's own picture). */
  const renderPicture = (f: Formula | undefined, idx: number): React.ReactNode =>
    f && book?.book_id ? (
      <figure key={idx} data-para={idx} className="my-2 flex justify-center">
        <CutPicture src={formulaUrl(book.book_id, f.name)} formula={f} bodyXPt={chapter.body_x_pt} fontPx={settings.fontSize} />
      </figure>
    ) : null;

  // The chapter's first paragraph opens with a large letter (a drop cap), as in a printed novel; not in front or
  // back matter (contents, notes) and not on the cleaned narration.
  // A short first line ("Let us skip a number of years.") is set in small capitals instead, and the drop cap goes to
  // the next paragraph (user picked the printed page, 2026-12-21).
  const opening =
    chapter.kind === 'front' || chapter.kind === 'back' || (useCleanScript && chapter.clean_script)
      ? { lead: -1, drop: -1 }
      : epubBlocks
      ? openingIndexes(epubBlocks, (h) => h.startsWith('<p>'), blockText)
      : openingIndexes(fusedParagraphs, isProse, (p) => p);
  const dropCapIndex = opening.drop;
  const leadIndex = opening.lead;

  const renderEpubBlock = (html: string, idx: number, all: string[]): React.ReactNode => {
    const picture = extractFormulas(html).formulas[0];
    if (picture) return renderPicture(picture, idx);
    // Like a printed book: a paragraph that follows another is indented instead of spaced. Lines the book
    // centres or sets right (a title page) follow each other closely, without an indent.
    const indented = html.startsWith('<p>') && (all[idx - 1] ?? '').startsWith('<p>');
    const dropCap = idx === dropCapIndex;
    const plain = html.startsWith('<p>');
    const align = /^<(?:p|h2|h3) data-align="(center|right)"/.exec(html)?.[1];
    const sameAlignAbove = !!align && new RegExp(`^<(?:p|h2|h3) data-align="${align}"`).test(all[idx - 1] ?? '');
    return (
      <div
        key={idx}
        data-para={idx}
        className={`echo-epub [text-wrap:pretty] ${plain ? 'text-left hyphens-auto sm:text-justify' : 'text-left'} ${dropCap ? 'echo-dropcap' : ''} ${idx === leadIndex ? 'echo-lead' : ''}`}
        style={{
          lineHeight: settings.lineHeight,
          textIndent: indented && !dropCap && idx !== leadIndex ? '1.5em' : undefined,
          marginTop: indented ? 0 : sameAlignAbove ? '0.35em' : undefined,
        }}
        // Cleaned on the server to a fixed list of tags with no attributes but table spans (epub_markdown.clean_html).
        dangerouslySetInnerHTML={htmlProp(htmlCache.current, html)}
      />
    );
  };

  const preparingText = chapter.chapter_number ? `Preparing chapter ${chapter.chapter_number}…` : 'Preparing this section…';
  // The chapter's text is still being extracted: the loading page shows instead of the text (and the footer).
  const preparing = (isEnhancingLayout || chapter.extraction_status === 'extracting') && needsChapterText(chapter, book);

  return (
    <main className="flex-1 w-full px-3 pb-44 pt-6 sm:px-6 sm:pt-10">
      <div
        className="mx-auto border border-hairline bg-paper px-6 py-10 sm:px-14 sm:py-14"
        style={{ maxWidth: `${settings.maxWidth || 720}px` }}
      >
      <header className="mb-10 text-center">
        {eyebrow && (
          <p className="mb-3 font-serif text-sm tracking-[0.2em] text-muted [font-variant-caps:all-small-caps]">
            {eyebrow.toLowerCase()}
          </p>
        )}
        <h1 className="mb-4 font-serif text-2xl font-semibold leading-snug sm:text-3xl">{mainTitle}</h1>
        <ChapterOpening key={chapter.id} surprise={lastChapterSurprise} onPlayed={onLastChapterPlayed}>
          <p className="font-serif text-xs italic text-muted sm:text-[13px]">
            {showsPages(book) &&
              `Page ${chapter.start_page}${chapter.end_page !== chapter.start_page ? `–${chapter.end_page}` : ''} · `}
            {estMinutes} min listen
          </p>
        </ChapterOpening>
        {useCleanScript && chapter.clean_script && (
          <p className="mt-3 font-serif text-xs text-muted">
            Showing the cleaned narration ·{' '}
            <button
              type="button"
              onClick={onShowPageText}
              className="underline outline-offset-2 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
            >
              Show the page text
            </button>
          </p>
        )}
        {isEnhancingLayout && !preparing && (
          <p className="mt-3 font-serif text-xs text-muted" role="status">
            {preparingText}
          </p>
        )}
        {restNote && (
          <p className="mx-auto mt-3 max-w-md font-serif text-xs leading-relaxed text-muted" role="status">
            {restNote}
          </p>
        )}
      </header>

      {/* Part of the chapter could not be read: Echo reads the pages again by itself. */}
      {showsExtractedText && chapter.too_short && extracting && (
        <p className="mb-8 font-serif text-xs text-muted" role="status">
          {chapter.needs_ocr
            ? 'Reading the pages again. Scanned pages can take a few minutes.'
            : 'Reading the pages again to find the missing text.'}
        </p>
      )}

      <article
        ref={articleRef}
        onPointerMove={(e) => {
          if (e.pointerType !== 'mouse') return;
          keepHover();
          pointAt(e);
          markLine(e);
        }}
        onPointerDown={(e) => {
          dismissing.current = Boolean(pageHl.bar) || !document.getSelection()?.isCollapsed;
          pointAt(e);
        }}
        onPointerLeave={(e) => {
          if (e.pointerType !== 'mouse') return;
          hideHoverSoon();
          markLine(null);
        }}
        onClick={(e) => {
          // Buttons (the margin tick) and links keep their own clicks.
          if (openLink(e) || (e.target as HTMLElement).closest?.('button, a')) return;
          if (pageHl.tapAt(e.clientX, e.clientY)) return;
          tapToListen(e);
        }}
        onKeyDown={(e) => e.key === 'Enter' && openLink(e)}
        className={`relative ${paragraphSpacing} ${fontClass}`}
        style={{
          fontSize: `${settings.fontSize}px`,
          lineHeight: settings.lineHeight,
        }}
      >
        {preparing ? (
          <ChapterLoading
            label={preparingText}
            pages={showsPages(book) ? [chapter.start_page, chapter.end_page] : null}
            scanned={Boolean(chapter.needs_ocr)}
            note={chapter.needs_ocr ? 'Scanned pages take a few minutes.' : 'This usually takes under a minute.'}
          />
        ) : (
          epubBlocks ? epubBlocks.map((html, idx, all) => renderEpubBlock(html, idx, all)) : fusedParagraphs.map((para, idx) => {
          const contentsIndex = contentsTokenIndex(para);
          if (contentsIndex !== null) {
            const entries = contentsBlocks[contentsIndex];
            return entries && entries.length > 0 ? (
              <ContentsGrid key={idx} entries={entries} />
            ) : null;
          }
          const formulaIndex = formulaTokenIndex(para);
          if (formulaIndex !== null) return renderPicture(formulas[formulaIndex], idx);
          const caption = captionText(para);
          if (caption !== null) {
            return (
              <p key={idx} data-para={idx} className="mx-auto max-w-prose text-center text-[0.85em] italic leading-snug text-muted">
                {caption}
              </p>
            );
          }
          if (isTable(para)) {
            const cleanTablePara = para.replace(/\|\s*\|\s*/g, '|\n| ');
            const lines = cleanTablePara
              .trim()
              .split('\n')
              .map((l) => l.trim())
              .filter((l) => l.startsWith('|'));

            const parsedRows = lines
              .map((l) =>
                l
                  .replace(/^\|\s*/, '')
                  .replace(/\s*\|$/, '')
                  .split(/\s*\|\s*/)
                  .filter((c) => c.length > 0)
              )
              .filter((r) => r.length > 0 && !r.every((c) => /^[-: ]+$/.test(c)));

            const numCols = Math.max(...parsedRows.map((r) => r.length), 2);
            const gridColClass = numCols === 3 ? 'grid-cols-3' : numCols === 4 ? 'grid-cols-4' : 'grid-cols-2';

            const firstRow = parsedRows[0];
            const hasHeader = firstRow && !/^\d+\./.test(firstRow[0]) && firstRow.some((c) => c.length > 0);
            const headerRow = hasHeader ? firstRow : null;
            const dataRows = hasHeader ? parsedRows.slice(1) : parsedRows;

            return (
              <div
                key={idx}
                data-para={idx}
                className="my-10 sm:my-14 mx-auto w-full max-w-lg sm:max-w-xl px-2 sm:px-6"
              >
                {headerRow && (
                  <div
                    className={`grid ${gridColClass} gap-8 sm:gap-16 mb-4 sm:mb-6`}
                  >
                    {headerRow.map((col, cIdx) => (
                      <div
                        key={cIdx}
                        className={`${fontClass} italic text-base sm:text-lg underline underline-offset-4 decoration-line`}
                      >
                        {col}
                      </div>
                    ))}
                  </div>
                )}

                <div className="space-y-2.5 sm:space-y-3.5">
                  {dataRows.map((row, rIdx) => (
                    <div
                      key={rIdx}
                      className={`grid ${gridColClass} gap-8 sm:gap-16 text-base sm:text-lg leading-relaxed`}
                    >
                      {row.map((cell, cIdx) => (
                        <div
                          key={cIdx}
                          className={fontClass}
                        >
                          {cell}
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            );
          }

          if (isSubheading(para)) {
            const cleanHeading = headingText(para);
            const isAllUpper =
              cleanHeading.replace(/[^a-zA-Z]/g, '').length >= 4 &&
              cleanHeading.replace(/[^a-zA-Z]/g, '') === cleanHeading.replace(/[^a-zA-Z]/g, '').toUpperCase();

            if (isAllUpper) {
              return (
                <h2
                  key={idx}
                  data-para={idx}
                  className={`mt-12 mb-5 pt-4 pb-2.5 text-base sm:text-lg font-bold border-b border-hairline ${fontClass} tracking-[0.14em] [word-spacing:0.25em] uppercase`}
                >
                  {cleanHeading}
                </h2>
              );
            }

            // Title Case Subheadings (e.g. "The Primary Love Needs of Women and Men", "Understanding Your Primary Needs")
            return (
              <h2
                key={idx}
                data-para={idx}
                className={`mt-12 mb-6 text-center text-lg sm:text-xl font-bold ${fontClass} tracking-normal`}
              >
                {cleanHeading}
              </h2>
            );
          }

          // Editorial visual caption card (e.g. [Figure 1: Emotional waves], [Illustration: ...])
          if (
            para.startsWith('[') &&
            para.endsWith(']') &&
            /^(Figure|Illustration|Photo|Chart|Diagram|Table)/i.test(para.slice(1, -1).trim())
          ) {
            return (
              <figure
                key={idx}
                data-para={idx}
                className="my-6 border-y border-hairline px-4 py-3 text-center text-muted"
              >
                <figcaption className="text-xs sm:text-sm italic font-serif leading-snug">
                  {para.slice(1, -1)}
                </figcaption>
              </figure>
            );
          }

          // Render extracted illustrations if present at first natural break
          const showExtractedImages =
            chapter.images &&
            chapter.images.length > 0 &&
            idx === Math.min(1, fusedParagraphs.length - 1);

          // Dedicated clean list item block (e.g. "1. Caring", "• Don't nag me", "2. Don't try to help...")
          const listMatch = para.trim().match(/^(\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+([\s\S]+)$/);
          if (listMatch) {
            const marker = listMatch[1];
            const content = listMatch[2];
            return (
              <div key={idx} data-para={idx} className="flex items-baseline gap-3 sm:gap-4 my-2 sm:my-2.5 pl-1 sm:pl-3">
                <span className="font-serif text-sm sm:text-base select-none flex-shrink-0 text-muted">
                  {marker}
                </span>
                <p
                  style={{ lineHeight: settings.lineHeight }}
                  className="text-base sm:text-lg leading-relaxed flex-1 text-left [text-wrap:pretty]"
                >
                  {/* Echo's own fixes are not marked: a system thing (user, 2026-12-21). */ content}
                </p>
              </div>
            );
          }

          const isLeadIn = para.endsWith(':') && para.length < 90;
          // Like a printed book: a paragraph that follows another is indented instead of spaced.
          const indented = isProse(para) && isProse(fusedParagraphs[idx - 1]);

          return (
            <React.Fragment key={idx}>
              <p
                data-para={idx}
                style={{
                  lineHeight: settings.lineHeight,
                  textIndent: indented && idx !== dropCapIndex && idx !== leadIndex ? '1.5em' : undefined,
                  // No gap between consecutive prose paragraphs, like a printed page.
                  marginTop: indented ? 0 : undefined,
                }}
                className={`text-left hyphens-auto [text-wrap:pretty] sm:text-justify ${isLeadIn ? 'font-semibold' : ''} ${idx === dropCapIndex ? 'echo-dropcap' : ''} ${idx === leadIndex ? 'echo-lead' : ''}`}
              >
                {para}
              </p>

              {showExtractedImages && (
                <div className="my-8 space-y-4">
                  {chapter.images!.map((imgUrl, imgIdx) => (
                    <figure
                      key={imgIdx}
                      className="border border-hairline p-3 text-center"
                    >
                      <img
                        src={imgUrl}
                        alt={`Chapter visual ${imgIdx + 1}`}
                        className="max-h-[380px] w-auto mx-auto object-contain "
                        loading="lazy"
                      />
                      <figcaption className="mt-2 text-xs text-muted">
                        Illustration {imgIdx + 1}
                      </figcaption>
                    </figure>
                  ))}
                </div>
              )}
            </React.Fragment>
          );
        })
        )}
        {onListenFrom && hover && hover.para < parasRef.current.length && (
          <button
            type="button"
            onClick={() => {
              spotMarked.current?.();
              onListenFrom(hover.para);
            }}
            aria-label="Listen from here"
            title="Listen from here"
            onPointerEnter={keepHover}
            onPointerLeave={hideHoverSoon}
            // A large target that reaches right up to the text (its right padding is clickable too), so there is no
            // gap to cross on the way from the words.
            // Wide screens: in the margin, right up to the text. Phones (no margin): a pill just above the paragraph.
            className="echo-tick-button group absolute flex items-center font-sans outline-none max-sm:left-0 max-sm:-translate-y-full max-sm:pb-1.5 sm:right-full sm:py-1 sm:pl-1 sm:pr-2.5"
            // marginTop 0: the article's paragraph spacing would push it down.
            style={{ top: hover.top - 4, marginTop: 0 }}
          >
            <span className="flex items-center rounded-full border border-line bg-paper text-accent group-hover:border-accent group-hover:bg-accent group-hover:text-paper group-focus-visible:outline group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-[var(--ink)] max-sm:pr-3.5">
              <span className="grid h-9 w-9 place-items-center">
                <svg aria-hidden="true" viewBox="0 0 12 12" className="ml-0.5 h-3.5 w-3.5">
                  <path d="M2.5 1.5v9l8-4.5z" fill="currentColor" />
                </svg>
              </span>
              <span aria-hidden="true" className="font-serif text-sm sm:hidden">
                Listen from here
              </span>
            </span>
          </button>
        )}
        {ending && !preparing && <BookEnd ending={ending} onBackToShelf={onBackToShelf} />}
      </article>

      {pageHl.bar && (
        <HighlightBar
          bar={pageHl.bar}
          onColor={pageHl.actions.color}
          onNote={pageHl.actions.note}
          onRemove={pageHl.actions.remove}
          onSaveNote={pageHl.actions.saveNote}
          onClose={pageHl.actions.close}
        />
      )}

      {words && words.length > 0 && !following && highlights() && (
        <button
          type="button"
          onClick={backToVoice}
          className="fixed bottom-24 left-1/2 z-40 -translate-x-1/2 rounded-full border border-line bg-paper px-4 py-1.5 font-serif text-sm text-ink hover:border-ink outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        >
          Back to the voice
        </button>
      )}

      {/* The book's last chapter ends with "The End" instead (user, 2026-12-22). */}
      {!preparing && !ending && (
      <footer className="mt-16 border-t border-hairline pt-8 text-center">
        <span className="font-serif text-xs tracking-[0.2em] text-muted [font-variant-caps:all-small-caps]">
          end of {(eyebrow || mainTitle).toLowerCase()}
        </span>
      </footer>
      )}
      </div>
    </main>
  );
};

/** Largest side (px) the picture is shrunk to before its pixels are looked at. */
const INK_SAMPLE_PX = 240;

/**
 * A picture cut from the page. Equations, contents pages and charts blend in like text; any other picture that
 * turns out to be only ink (a table, a chart's next page Docling called a table) blends in too, so one chart never
 * shows in two styles. Pictures with colour keep their white card.
 */
const CutPicture: React.FC<{ src: string; formula: Formula; bodyXPt?: number | null; fontPx: number }> = ({
  src,
  formula,
  bodyXPt,
  fontPx,
}) => {
  const [blends, setBlends] = React.useState(() => blendsLikeText(formula));
  const [natural, setNatural] = React.useState(0);
  // Whether enlarging makes this picture clearly bigger (zoomView), and the enlarged size when open.
  const [canZoom, setCanZoom] = React.useState(false);
  const [zoom, setZoom] = React.useState<{ w: number; h: number; scrolls: boolean } | null>(null);
  const [scrolledZoom, setScrolledZoom] = React.useState(false);
  const zoomed = zoom != null;
  const imgRef = React.useRef<HTMLImageElement | null>(null);
  // One scale for every picture: its letters come out as big as the reader's text (user, 2026-12-22).
  const width = pictureWidth(natural, bodyXPt, fontPx);
  // A picture already in the browser's memory can finish loading before onLoad is attached.
  React.useEffect(() => {
    const img = imgRef.current;
    if (img?.complete && img.naturalWidth) setNatural(img.naturalWidth);
  }, [src]);
  React.useEffect(() => {
    const img = imgRef.current;
    if (!img || width == null || !img.naturalWidth) return;
    const check = () =>
      setCanZoom(
        zoomView({ w: img.naturalWidth, h: img.naturalHeight }, img.clientWidth, { w: window.innerWidth, h: window.innerHeight }) != null,
      );
    check();
    const ro = new ResizeObserver(check);
    ro.observe(img);
    window.addEventListener('resize', check);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', check);
    };
  }, [width, natural]);
  const openZoom = () => {
    const img = imgRef.current;
    if (!img) return;
    const v = zoomView({ w: img.naturalWidth, h: img.naturalHeight }, img.clientWidth, { w: window.innerWidth, h: window.innerHeight });
    if (v) {
      setScrolledZoom(false);
      setZoom(v);
    }
  };
  React.useEffect(() => {
    if (!zoomed) return;
    const close = (e: KeyboardEvent) => e.key === 'Escape' && setZoom(null);
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [zoomed]);
  const look = (img: HTMLImageElement) => {
    if (blendsLikeText(formula) || !img.naturalWidth) return;
    try {
      const scale = Math.min(1, INK_SAMPLE_PX / Math.max(img.naturalWidth, img.naturalHeight));
      const w = Math.max(1, Math.round(img.naturalWidth * scale));
      const h = Math.max(1, Math.round(img.naturalHeight * scale));
      const canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      if (!ctx) return;
      ctx.drawImage(img, 0, 0, w, h);
      if (inkOnly(ctx.getImageData(0, 0, w, h).data)) setBlends(true);
    } catch {
      // The pixels can't be read: keep the card.
    }
  };
  const look_ = blends ? 'echo-formula' : 'echo-figure';
  return (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element -- a private API picture, not a static asset */}
      <img
        ref={imgRef}
        src={src}
        alt={formulaAlt(formula)}
        loading="lazy"
        onLoad={(e) => {
          setNatural(e.currentTarget.naturalWidth);
          look(e.currentTarget);
        }}
        onClick={canZoom ? openZoom : undefined}
        title={canZoom ? 'Enlarge' : undefined}
        className={`${look_} h-auto max-w-full ${canZoom ? 'cursor-zoom-in' : ''}`}
        style={width != null ? { width: `${width}px` } : { width: 'auto', maxHeight: formula.kind ? '85vh' : '60vh' }}
      />
      {zoom && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Picture enlarged"
          data-picture-zoom
          className="fixed inset-0 z-50 overflow-auto bg-page"
          onClick={() => setZoom(null)}
          onScroll={() => setScrolledZoom(true)}
        >
          <button
            type="button"
            aria-label="Close"
            onClick={() => setZoom(null)}
            className="fixed right-4 top-4 z-10 flex h-10 w-10 items-center justify-center rounded-full border border-hairline bg-paper font-serif text-xl text-ink outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
          >
            ×
          </button>
          {/* Whole on the screen when it fits clearly bigger; else the full width, scrolled to (user, 2026-12-22). */}
          <div className={`flex min-h-full w-max min-w-full justify-center px-6 pb-6 pt-16 ${zoom.scrolls ? 'items-start' : 'items-center'}`}>
            {/* eslint-disable-next-line @next/next/no-img-element -- same private picture, enlarged */}
            <img
              src={src}
              alt={formulaAlt(formula)}
              className={`${look_} block h-auto max-w-none cursor-zoom-out`}
              style={{ width: `${zoom.w}px` }}
            />
          </div>
          {zoom.scrolls && !scrolledZoom && (
            <p
              aria-hidden
              className="pointer-events-none fixed bottom-5 left-1/2 -translate-x-1/2 rounded-full border border-hairline bg-paper px-4 py-1.5 font-serif text-sm text-ink"
            >
              Scroll for the rest ↓
            </p>
          )}
        </div>
      )}
    </>
  );
};

/** "The End" after the book's last real chapter, like a printed book (user picked mockup A, 2026-12-22). */
const BookEnd: React.FC<{ ending: NonNullable<ReaderCanvasProps['ending']>; onBackToShelf?: () => void }> = ({ ending, onBackToShelf }) => (
  <section aria-label="The end of the book" className={`mt-14 text-center ${ending.firstTime ? 'echo-book-end' : ''}`}>
    <div aria-hidden="true" className="mb-6 flex items-center justify-center gap-2">
      <span className="h-px w-10 bg-hairline" />
      <span className="text-[10px] text-accent">◆</span>
      <span className="h-px w-10 bg-hairline" />
    </div>
    <p className="!indent-0 text-3xl tracking-wide text-ink" style={{ textAlign: 'center' }}>The End</p>
    <p className="mt-3 !indent-0 text-sm italic text-muted" style={{ textAlign: 'center' }}>
      You&rsquo;ve finished <span className="not-italic text-ink">{ending.title}</span>
    </p>
    <p className="mt-1 !indent-0 text-xs text-muted" style={{ textAlign: 'center' }}>
      {ending.chapters} {ending.chapters === 1 ? 'chapter' : 'chapters'} · {ending.listening}
    </p>
    {ending.stamps}
    {onBackToShelf && (
      <button
        type="button"
        onClick={onBackToShelf}
        className="mt-6 rounded px-2 py-1 text-sm text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
      >
        <span aria-hidden="true">← </span>Back to your shelf
      </button>
    )}
  </section>
);
