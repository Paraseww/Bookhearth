/**
 * When the reader's spot on screen ("where you are now") is saved. Only the reader's own scrolling, or a jump to a
 * resume spot, counts: merely opening a chapter saves nothing, and the page following the voice saves nothing.
 */
import type { BookSpots } from './reading.ts';

/** A block as saved: its index, its opening words, and how far into the chapter it starts (0..1). */
export type SpotCandidate = { para: number; snippet: string; fraction: number };

export class ReadingSpotTracker {
  private candidate: SpotCandidate | null = null;
  private armed = false;
  private jump: SpotCandidate | null = null;

  /** The reader scrolled (wheel, touch, keys, scrollbar). Wins over an earlier jump. */
  moved(): void {
    this.armed = true;
    this.jump = null;
  }

  /** The page jumped to this block to resume: it is the spot, not the block that ends up above it. */
  jumped(c: SpotCandidate): void {
    this.jump = c;
    this.armed = false;
  }

  /** The block now at the top of the reading band. */
  bandTop(c: SpotCandidate): void {
    this.candidate = c;
  }

  /** The spot to save now, if any; each scroll or jump is saved once. */
  take(): SpotCandidate | null {
    const out = this.jump ?? (this.armed ? this.candidate : null);
    this.jump = null;
    this.armed = false;
    return out;
  }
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
