import type { ModelConfigResponse } from './types';

/** Who is reading, kept on this computer. */
export interface Profile {
  /** The reader chose a name and an avatar (the name may be empty). */
  saved: boolean;
  name: string;
  avatar: string;
  books_finished: number;
  listened_seconds: number;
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

export const finishedLabel = (books: number) => (books === 1 ? 'book finished' : 'books finished');

/** The words beside the avatar on the shelf. */
export function profileLabel(config: ModelConfigResponse | null, name: string): string {
  return config && !config.configured ? 'Check your AI' : name || 'Your profile';
}

// Looked at every second; a hidden window may be looked at only once a minute. A longer gap means the computer slept.
const LONGEST_GAP_MS = 90_000;
const MOST_AT_ONCE_S = 3600;

/** Adds up the time the voice really plays. */
export class ListenClock {
  private since: number | null = null;
  private kept = 0;

  /** Called when the voice starts or stops, and every second while it plays. */
  run(now: number, playing: boolean): void {
    if (this.since !== null) {
      const gap = now - this.since;
      if (gap > 0 && gap <= LONGEST_GAP_MS) this.kept += gap / 1000;
    }
    this.since = playing ? now : null;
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
