/** What the profile says about the reader's books: when the open one will be finished, and every note and highlight. */
import type { ChapterBubble, Highlight, HighlightColor } from './highlights.ts';
import { listenMinutes } from './listenTime.ts';
import { listenedText } from './profile.ts';

export interface ShelfChapter {
  id: string;
  title: string;
  chapter_number: number | null;
  kind: string;
  word_count: number;
}

/** A book as the profile needs it. */
export interface ProfileBook {
  id: string;
  title: string;
  /** Its cover colour on the shelf. */
  colour: string;
}

/** Minutes of listening left at `percent` (0..100) of the book, notes and index left out; null when its length is unknown. */
export function minutesLeft(chapters: ShelfChapter[] | undefined, percent: number, rate = 1): number | null {
  const words = (chapters ?? []).filter((c) => c.kind === 'chapter').reduce((n, c) => n + c.word_count, 0);
  if (words <= 0) return null;
  return listenMinutes({ word_count: words }, rate) * (1 - Math.min(100, Math.max(0, percent)) / 100);
}

/** Further away than this says nothing useful, and only discourages. */
const MOST_DAYS = 60;

/** "about 8 days at your pace"; null without a pace (nothing or almost nothing heard in the last 7 days). */
export function paceText(minutes: number, dailySeconds: number): string | null {
  if (dailySeconds < 60) return null;
  const days = Math.max(1, Math.ceil((minutes * 60) / dailySeconds - 0.05));
  if (days > MOST_DAYS) return null;
  return days === 1 ? 'about a day at your pace' : `about ${days} days at your pace`;
}

export const leftText = (minutes: number) => (minutes < 1 ? 'Less than a minute left' : `${listenedText(Math.round(minutes) * 60)} left`);

export interface NoteItem {
  id: string;
  chapterId: string;
  /** The block to show; null: the chapter's top. */
  para: number | null;
  where: string;
  /** The highlighted words. */
  quote?: string;
  colour?: HighlightColor;
  note?: string;
}
export interface BookNotes extends ProfileBook {
  items: NoteItem[];
}

type Annotated = ProfileBook & { highlights?: Highlight[]; chapter_notes?: ChapterBubble[] };

/** Every book with notes or highlights, the one last written in first; inside a book, in reading order. */
export function notesByBook(books: Annotated[], chapters: Record<string, ShelfChapter[]>): BookNotes[] {
  return books
    .map((b) => {
      const list = chapters[b.id] ?? [];
      const order = new Map(list.map((c, i) => [c.id, i]));
      const place = (id: string) => order.get(id) ?? list.length;
      const where = (id: string) => {
        const c = list.find((x) => x.id === id);
        return !c ? '' : c.chapter_number ? `Chapter ${c.chapter_number}` : c.title;
      };
      const marks = (b.highlights ?? []).map((h) => ({
        at: h.at,
        sort: [place(h.chapter_id), h.from.para, h.from.off],
        item: { id: h.id, chapterId: h.chapter_id, para: h.from.para, where: where(h.chapter_id), quote: h.text, colour: h.color, ...(h.note ? { note: h.note } : {}) } as NoteItem,
      }));
      const notes = (b.chapter_notes ?? []).map((n) => ({
        at: n.at,
        sort: [place(n.chapter_id), -1, n.made],
        item: { id: n.id, chapterId: n.chapter_id, para: null, where: where(n.chapter_id), note: n.text } as NoteItem,
      }));
      const all = [...marks, ...notes];
      all.sort((x, y) => x.sort[0] - y.sort[0] || x.sort[1] - y.sort[1] || x.sort[2] - y.sort[2]);
      return { newest: Math.max(0, ...all.map((x) => x.at)), book: { id: b.id, title: b.title, colour: b.colour, items: all.map((x) => x.item) } };
    })
    .filter((b) => b.book.items.length > 0)
    .sort((a, b) => b.newest - a.newest)
    .map((b) => b.book);
}
