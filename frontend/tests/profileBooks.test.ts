import { test } from 'node:test';
import assert from 'node:assert/strict';
import { leftText, minutesLeft, notesByBook, paceText, type ShelfChapter } from '../src/lib/profileBooks.ts';
import type { Highlight } from '../src/lib/highlights.ts';
import { finishedLabel } from '../src/lib/profile.ts';

const chapter = (id: string, words: number, n: number | null = null, kind = 'chapter'): ShelfChapter => ({ id, title: `Title ${id}`, chapter_number: n, kind, word_count: words });
const book = [chapter('front', 900, null, 'front'), chapter('a', 1750, 1), chapter('b', 1750), chapter('notes', 5000, null, 'back')];

test('time left counts only the chapters that are read aloud, at the listening speed', () => {
  assert.equal(minutesLeft(book, 0), 20);
  assert.equal(minutesLeft(book, 25), 15);
  assert.equal(minutesLeft(book, 0, 2), 10);
  assert.equal(minutesLeft(book, 100), 0);
  assert.equal(minutesLeft(undefined, 10), null);
  assert.equal(minutesLeft([], 10), null);
  assert.equal(leftText(200), '3 h 20 min left');
  assert.equal(leftText(0.4), 'Less than a minute left');
});

test('the days follow the reader, and nothing discouraging is said', () => {
  assert.equal(paceText(200, 25 * 60), 'about 8 days at your pace');
  assert.equal(paceText(210, 25 * 60), 'about 9 days at your pace');
  assert.equal(paceText(10, 25 * 60), 'about a day at your pace');
  assert.equal(paceText(200, 0), null, 'nothing heard this week');
  assert.equal(paceText(200, 39), null, 'only tried');
  assert.equal(paceText(600, 5 * 60), null, 'months away');
});

const mark = (id: string, chapter_id: string, para: number, at: number, note?: string): Highlight => ({
  id, chapter_id, from: { para, off: 0 }, to: { para, off: 5 }, text: `words ${id}`, color: 'green', at, ...(note ? { note } : {}),
});

test('notes stand book by book, the newest book first, in reading order inside it', () => {
  const books = [
    { id: 'one', title: 'One', colour: '#111', highlights: [mark('h2', 'b', 3, 50, 'my note'), mark('h1', 'a', 9, 60)], chapter_notes: [{ id: 'n1', chapter_id: 'b', text: 'on b', made: 1, at: 55 }] },
    { id: 'two', title: 'Two', colour: '#222', highlights: [mark('h3', 'gone', 0, 90)] },
    { id: 'none', title: 'None', colour: '#333' },
  ];
  const got = notesByBook(books, { one: book });
  assert.deepEqual(got.map((b) => b.id), ['two', 'one']);
  assert.deepEqual(got[1].items.map((i) => [i.id, i.where, i.para]), [['h1', 'Chapter 1', 9], ['n1', 'Title b', null], ['h2', 'Title b', 3]]);
  assert.equal(got[1].items[2].note, 'my note');
  assert.equal(got[0].items[0].where, '', 'chapter names not known (yet)');
});

test('books of this year stand beside all of them', () => {
  assert.equal(finishedLabel(12, 4, 2026), 'books finished · 4 in 2026');
  assert.equal(finishedLabel(1, 1, 2026), 'book finished · 1 in 2026');
  assert.equal(finishedLabel(12, 0, 2026), 'books finished');
});
