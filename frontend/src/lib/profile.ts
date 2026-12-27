import type { ModelConfigResponse } from './types';

/** Who is reading, kept on this computer. */
export interface Profile {
  /** The reader chose a name and an avatar (the name may be empty). */
  saved: boolean;
  name: string;
  avatar: string;
  books_finished: number;
  listened_seconds: number;
  /** Listened per day, over the last 7 days. */
  daily_seconds: number;
  /** Achievements earned and not shown yet. */
  new_achievements: string[];
  /** Avatars won with achievements. */
  rewards: string[];
  /** Favourite books (ids), the newest first. */
  favourites: string[];
}

/** The animals a reader can choose (user, 2026-12-27); drawn in components/Avatar.tsx, checked by the backend. */
export const AVATARS = [
  { id: 'fox', name: 'Fox' }, { id: 'owl', name: 'Owl' }, { id: 'cat', name: 'Cat' }, { id: 'bear', name: 'Bear' },
  { id: 'rabbit', name: 'Rabbit' }, { id: 'penguin', name: 'Penguin' }, { id: 'dog', name: 'Dog' }, { id: 'panda', name: 'Panda' },
  { id: 'lion', name: 'Lion' }, { id: 'koala', name: 'Koala' }, { id: 'frog', name: 'Frog' }, { id: 'hedgehog', name: 'Hedgehog' },
] as const;

export const MAX_NAME = 30;

/** "12 min", "2 h 15 min", "42 h". */
export function listenedText(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const h = Math.floor(minutes / 60);
  if (h < 1) return `${minutes} min`;
  return h >= 10 || minutes % 60 === 0 ? `${h} h` : `${h} h ${minutes % 60} min`;
}

/** Beside the time listened: "listened · about 25 min a day". It shows from the first seconds (user, 2026-12-27: hidden
 * under a minute, it looked missing); only "listened" when nothing was heard in the last 7 days. */
export function listenedLabel(dailySeconds: number): string {
  if (dailySeconds <= 0) return 'listened';
  return `listened · ${dailySeconds < 60 ? 'less than 1 min' : `about ${listenedText(dailySeconds)}`} a day`;
}

export const finishedLabel = (books: number) => (books === 1 ? 'book finished' : 'books finished');

/** Favourites with one book added in front or taken out: shown at once, before it is saved. */
export function withFavourite(favourites: string[], bookId: string, on: boolean): string[] {
  const others = favourites.filter((id) => id !== bookId);
  if (!on) return others;
  return favourites.includes(bookId) ? favourites : [bookId, ...others];
}

export const favouriteWords = (on: boolean) => (on ? 'Take out of favourites' : 'Add to favourites');

/** How far the reader is in a favourite book. */
export const progressWords = (progress: number | 'done' | null | undefined) =>
  progress === 'done' ? 'Finished' : progress == null ? 'Not started' : `${progress}%`;

/** The words beside the avatar on the shelf. */
export function profileLabel(config: ModelConfigResponse | null, name: string): string {
  return config && !config.configured ? 'Check your AI' : name || 'Your profile';
}

// Looked at every second; a hidden window may be looked at only once a minute. A longer gap means the computer slept.
const LONGEST_GAP_MS = 90_000;
const MOST_AT_ONCE_S = 3600;

/** Adds up the time the voice is really heard. */
export class ListenClock {
  private last: { now: number; heard: number } | null = null;
  private kept = 0;

  /**
   * Called when the voice starts or stops, and every second while it plays. `heard`: where the sound is, in seconds of
   * real time. While it stands still (the voice is still loading) nothing counts; a jump counts only the time that passed.
   */
  run(now: number, playing: boolean, heard: number): void {
    if (this.last) {
      const gap = now - this.last.now;
      if (gap > 0 && gap <= LONGEST_GAP_MS) this.kept += Math.min(gap / 1000, Math.abs(heard - this.last.heard));
    }
    this.last = playing ? { now, heard } : null;
  }

  get seconds(): number {
    return this.kept;
  }

  /** The seconds to save now; they no longer count here. */
  take(): number {
    const out = Math.min(this.kept, MOST_AT_ONCE_S);
    this.kept -= out;
    return out;
  }

  /** They could not be saved: they go with the next ones. */
  giveBack(seconds: number): void {
    this.kept += seconds;
  }
}
