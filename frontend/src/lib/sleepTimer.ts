/** Stops the voice by itself, for readers who fall asleep listening. The usual choice is in the profile's Listening. */
export const SLEEP_KEY = 'echo_sleep_timer_v1';

/** Minutes; 0 is off. A chapter's end needs no choice of its own: Echo's voice always stops there. */
export const SLEEP_CHOICES = [0, 15, 30, 60] as const;

export function parseSleep(raw: string | null): number {
  const n = Number(raw);
  return raw !== null && (SLEEP_CHOICES as readonly number[]).includes(n) ? n : 0;
}

export function sleepLabel(minutes: number): string {
  return minutes === 0 ? 'Off' : `${minutes} min`;
}

const MINUTE = 60_000;
// Looked at every second; a longer gap than this means the computer slept.
const LONGEST_GAP = 1.5 * MINUTE;
// A pause this long is another evening, not a short break: the timer starts from the full time again.
const NEW_START = 10 * MINUTE;

/** Counts only while the voice is heard; a short pause holds it. */
export class SleepTimer {
  /** The choice for now: the usual one, or another for this time only. */
  minutes: number;
  private usual: number;
  private left: number;
  private last: number | null = null;
  private pausedAt: number | null = null;

  constructor(usual: number) {
    this.usual = usual;
    this.minutes = usual;
    this.left = usual * MINUTE;
  }

  /** For this time only: after it has stopped the voice, the usual choice counts again. */
  choose(minutes: number): void {
    this.minutes = minutes;
    this.left = minutes * MINUTE;
  }

  setUsual(minutes: number): void {
    this.usual = minutes;
    this.choose(minutes);
  }

  /** Whole minutes to go, or null when off. */
  minutesLeft(): number | null {
    return this.minutes === 0 ? null : Math.max(1, Math.ceil(this.left / MINUTE));
  }

  /** Called when the voice starts or stops, and every second while it plays. True: stop the voice now. */
  run(now: number, playing: boolean): boolean {
    if (this.last !== null) {
      const gap = now - this.last;
      if (gap > 0 && gap <= LONGEST_GAP) this.left -= gap;
    } else if (playing && this.pausedAt !== null && now - this.pausedAt >= NEW_START) {
      this.left = this.minutes * MINUTE;
    }
    if (!playing && this.last !== null) this.pausedAt = now;
    this.last = playing ? now : null;
    if (!playing || this.minutes === 0 || this.left > 0) return false;
    this.last = null;
    this.pausedAt = now;
    this.choose(this.usual);
    return true;
  }
}
