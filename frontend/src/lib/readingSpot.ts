/**
 * When the reader's spot on screen ("where you are now") is saved. Only the reader's own scrolling, or a jump to a
 * resume spot, counts: merely opening a chapter saves nothing, and the page following the voice saves nothing.
 */
import type { BookSpots, Spot } from './reading.ts';

/** A block as saved: its index, its opening words, and how far into the chapter it starts (0..1). */
export type SpotCandidate = { para: number; snippet: string; fraction: number };

/**
 * Each spot keeps the time the reader actually scrolled or jumped, so a mark placed afterwards is newer and Continue
 * goes to it (user, 2026-12-05: "there should be an order"). A click on the page is not scrolling.
 */
export class ReadingSpotTracker {
  private candidate: SpotCandidate | null = null;
  private armed = false;
  private movedAt = 0;
  private jump: { c: SpotCandidate; at: number } | null = null;
  private pressing = false;

  /** The reader scrolled (wheel, touch, keys). Wins over an earlier jump. */
  moved(now: number = Date.now()): void {
    this.armed = true;
    this.movedAt = now;
    this.jump = null;
  }

  /** The mouse is down on the page: scrolling while it is down is the reader dragging the scrollbar. */
  pressed(): void {
    this.pressing = true;
  }

  released(): void {
    this.pressing = false;
  }

  /** The page scrolled: the reader's scrolling while pressed (scrollbar), or the rest of a scroll already counted. */
  scrolled(now: number = Date.now()): void {
    if (this.pressing) this.moved(now);
    else if (this.armed) this.movedAt = now;
  }

  /** The page jumped to this block to resume: it is the spot, not the block that ends up above it. */
  jumped(c: SpotCandidate, now: number = Date.now()): void {
    this.jump = { c, at: now };
    this.armed = false;
  }

  /** The reader placed a mark: any scroll or jump not saved yet is older than it and is dropped. */
  marked(): void {
    this.armed = false;
    this.jump = null;
  }

  /** The block now at the top of the reading band. */
  bandTop(c: SpotCandidate): void {
    this.candidate = c;
  }

  /** The spot to save now, with when it happened, if any; each scroll or jump is saved once. */
  take(): (SpotCandidate & { at: number }) | null {
    const out = this.jump
      ? { ...this.jump.c, at: this.jump.at }
      : this.armed && this.candidate
        ? { ...this.candidate, at: this.movedAt }
        : null;
    this.jump = null;
    this.armed = false;
    return out;
  }
}

/**
 * Whether a jump to a block becomes the reading spot. A Continue jump goes to a spot already saved (a mark, or where
 * listening stopped, with its word), so saving it again as a plain reading spot would hide that spot; a jump the
 * reader chose (a contents link, a highlight in the Notebook) is where they now are.
 */
export function savesJump(glow: { resume?: boolean }): boolean {
  return !glow.resume;
}

/** No reading spot while the audio of this chapter plays: the page scrolls itself to follow the voice. */
export function savesReadingSpot(playingChapterId: string | null, chapterId: string): boolean {
  return playingChapterId !== chapterId;
}

/** The second to resume the audio at when continuing in this chapter: where listening stopped there, if known. */
export function resumeAudioAt(entry: BookSpots | undefined, chapterId: string): number | null {
  const a = entry?.audio;
  return a && a.chapter_id === chapterId && typeof a.audio_s === 'number' ? a.audio_s : null;
}

/**
 * Where pressing play starts in a chapter (user, 2026-12-06: link a mark with the audio): the newer of the chapter's
 * newest mark (the voice starts at that block) and where listening stopped there (its second); null: the start.
 */
export function playStart(entry: BookSpots | undefined, chapterId: string): { seconds: number } | { mark: Spot } | null {
  let mark: Spot | undefined;
  for (const m of entry?.marks ?? []) if (m.chapter_id === chapterId && (!mark || m.at > mark.at)) mark = m;
  const a = entry?.audio;
  const audio = a && a.chapter_id === chapterId && typeof a.audio_s === 'number' ? a : undefined;
  if (mark && (!audio || mark.at > audio.at)) return { mark };
  return audio ? { seconds: audio.audio_s as number } : null;
}
