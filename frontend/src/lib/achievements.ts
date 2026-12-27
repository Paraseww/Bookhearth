/** The reader's achievements as stamps (user picked mockup A, 2026-12-27). What earns each one, and when, is the
 * backend's (services/achievements.py); here are their names, words and drawings. */

export type StampGroup = 'books' | 'hours' | 'special';
export type StampDrawing = 'owl' | 'pen' | 'road' | 'compass';

export interface Stamp {
  id: string;
  group: StampGroup;
  /** In the middle: a number, or a drawing. */
  mark: number | StampDrawing;
  /** Around the ring. */
  ring: string;
  name: string;
  /** What to do for it, shown until it is earned; the ones with a count show the count instead. */
  how?: string;
}

const books = (n: number): Stamp => ({ id: `book_${n}`, group: 'books', mark: n, ring: n === 1 ? 'BOOK' : 'BOOKS', name: n === 1 ? 'First book' : `${n} books` });
const hours = (n: number): Stamp => ({ id: `hour_${n}`, group: 'hours', mark: n, ring: n === 1 ? 'HOUR' : 'HOURS', name: n === 1 ? 'First hour' : `${n} hours` });

export const STAMPS: readonly Stamp[] = [
  ...[1, 5, 10, 25].map(books),
  ...[1, 10, 50, 100].map(hours),
  { id: 'night_owl', group: 'special', mark: 'owl', ring: 'NIGHT', name: 'Night Owl', how: 'Listen after midnight' },
  { id: 'note_taker', group: 'special', mark: 'pen', ring: 'NOTES', name: 'Note Taker' },
  { id: 'long_journey', group: 'special', mark: 'road', ring: 'LONG', name: 'Long Journey', how: 'Finish a book of 10 hours or more' },
  { id: 'explorer', group: 'special', mark: 'compass', ring: 'AUTHORS', name: 'Explorer' },
];

export const GROUPS: readonly { id: StampGroup; title: string }[] = [
  { id: 'books', title: 'Books finished' },
  { id: 'hours', title: 'Time listened' },
  { id: 'special', title: 'Special moments' },
];

/** The avatars to win, and the stamp that brings each. */
export const REWARDS = [
  { id: 'dragon', name: 'Dragon', stamp: 'book_5' },
  { id: 'whale', name: 'Whale', stamp: 'hour_50' },
  { id: 'unicorn', name: 'Unicorn', stamp: 'hour_100' },
] as const;

export const stampById = (id: string): Stamp | undefined => STAMPS.find((s) => s.id === id);
export const rewardOf = (stampId: string) => REWARDS.find((r) => r.stamp === stampId);

/** One achievement as the backend answers it. */
export interface Progress {
  id: string;
  /** When it was earned, in seconds; null: not yet. */
  at: number | null;
  now: number;
  goal: number;
}

/** The line under a stamp not earned yet. */
export function progressText(stamp: Stamp, p: Progress): string {
  if (stamp.how) return stamp.how;
  const what = stamp.id === 'note_taker' ? ' notes' : stamp.id === 'explorer' ? ' authors' : '';
  return `${Math.floor(p.now)} of ${p.goal}${what}`;
}

export function dayText(seconds: number, today: Date = new Date()): string {
  const d = new Date(seconds * 1000);
  const year = d.getFullYear() === today.getFullYear() ? undefined : 'numeric';
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year });
}

/** What is still missing: "3 hours to go", "25 min to go", "1 book to go". */
export function toGoText(stamp: Stamp, p: Progress): string {
  const left = p.goal - p.now;
  if (stamp.group === 'hours') {
    if (left < 1) return `${Math.max(1, Math.ceil(left * 60))} min to go`;
    const h = Math.ceil(left);
    return `${h} ${h === 1 ? 'hour' : 'hours'} to go`;
  }
  const n = Math.ceil(left);
  const what = stamp.group === 'books' ? 'book' : stamp.id === 'note_taker' ? 'note' : 'author';
  return `${n} ${what}${n === 1 ? '' : 's'} to go`;
}

/** The one to show at the top: the nearest of those with a count; null when all of them are earned. */
export function nextUp(all: readonly Progress[]): { stamp: Stamp; progress: Progress } | null {
  let best: { stamp: Stamp; progress: Progress } | null = null;
  for (const progress of all) {
    const stamp = stampById(progress.id);
    if (!stamp || stamp.how || progress.at !== null) continue;
    if (!best || progress.now / progress.goal > best.progress.now / best.progress.goal) best = { stamp, progress };
  }
  return best;
}

/** These come from finishing a book, so "The End" shows them. */
export const comesFromABook = (id: string) => stampById(id)?.group === 'books' || id === 'long_journey' || id === 'explorer';
