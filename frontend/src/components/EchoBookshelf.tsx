'use client';

import { addSpotWords, bookFiles, dropMessage, hasDraggedFiles, BOOK_ACCEPT } from '@/lib/books';
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { BookMetadata, Chapter } from '@/lib/types';
import { ProfileButton, type ProfileButtonProps } from './ProfileButton';
import { BookCover, BookNote, CoverFilters, RemoveConfirm } from './BookCover';
import { ShelfPlank, ADD_GAP, type PlankSlot } from './ShelfPlank';
import { WindowLight } from './WindowLight';
import type { Wallpaper } from '@/lib/wallpapers';
import { uploadPdf } from '@/lib/api';
import { PALETTES, THEME_LABELS, type ReaderTheme } from '@/lib/theme';
import {
  COVER_TITLE_BOX,
  RING_SHARE,
  TITLE_LINE_HEIGHT,
  bookSize,
  bookStep,
  chunkShelf,
  displayTitle,
  hoverShift,
  ledgeRow,
  shelfStyles,
  turnInset,
} from '@/lib/shelf';

const pct = (f: number) => `${f * 100}%`;

interface EchoBookshelfProps {
  /** The picture of light behind the shelf. */
  wallpaper: Wallpaper;
  books: BookMetadata[];
  onOpenBook: (book: BookMetadata) => void;
  /** `withNotes`: the reader chose to delete their highlights and notes in it too. */
  onDeleteBook: (book: BookMetadata, withNotes: boolean) => Promise<void>;
  /** The reader's highlights and notes in a book, in words; null when there are none. */
  ownWritingIn: (bookId: string) => string | null;
  /** A book was added; `open` is false while several dropped books are added one after another. */
  onUploadSuccess: (data: { metadata: BookMetadata; chapters: Chapter[] }, open: boolean) => void;
  /** The reader's avatar and name on the button that opens their profile. */
  profileButton: Omit<ProfileButtonProps, 'compact'>;
  /** Shelf note per book id ("45% read", "✓ Finished" or "New"). */
  notes: Record<string, string>;
  /** Shown on hover per book id: where the reader is ("Chapter 2 of 9"). */
  hints: Record<string, string>;
  /** Which books show the bookmark ribbon (started, not finished). */
  /** The progress ring per book (null: not started). */
  progress: Record<string, number | 'done' | null>;
  /** The order books stand in (book ids; `shelfOrder`): reading first, then new, then finished. Default: `books`. */
  order?: string[];
  /** The reader's favourite books (ids), and adding one or taking one out. */
  favourites: string[];
  onFavourite: (bookId: string, on: boolean) => void;
  /** "Read again" in a finished book's menu. */
  onReadAgain?: (book: BookMetadata) => void;
  continueBook: { book: BookMetadata; label: string } | null;
  onContinue: () => void;
  /** The page colour in use, and how to pick another (shared with the reader's Aa panel). */
  theme: ReaderTheme;
  onPickTheme: (theme: ReaderTheme) => void;
}

const THEME_ORDER: ReaderTheme[] = ['cream', 'sepia', 'dark'];

/** Three colour dots in the top bar: one click picks Cream, Sepia or Night (the same setting as the reader's Aa panel). */
function ThemeDots({ theme, onPick }: { theme: ReaderTheme; onPick: (theme: ReaderTheme) => void }) {
  return (
    <div role="group" aria-label="Page colour" className="flex items-center gap-1.5">
      {THEME_ORDER.map((t) => (
        <button
          key={t}
          type="button"
          onClick={() => onPick(t)}
          aria-pressed={theme === t}
          aria-label={THEME_LABELS[t]}
          title={THEME_LABELS[t]}
          className="w-5 h-5 rounded-full outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
          style={{
            background: PALETTES[t].page,
            border: `1px solid ${PALETTES[t].line}`,
            boxShadow: theme === t ? '0 0 0 2px var(--page), 0 0 0 3.5px var(--ink)' : undefined,
          }}
        />
      ))}
    </div>
  );
}

/** Each slot's entrance starts 80ms after the one before, never more than 0.6s in. */
const STAGGER_MS = 80;
const STAGGER_CAP_MS = 600;

/** Book size from the screen width, and the ledge's width measured from the shelf element. */
function useShelfLayout(ref: React.RefObject<HTMLElement | null>): { w: number; h: number; inner: number } {
  const [size, setSize] = useState(() => bookSize(typeof window !== 'undefined' ? window.innerWidth : 0));
  const [inner, setInner] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    const update = () => {
      const next = bookSize(window.innerWidth);
      setSize((s) => (s.w === next.w && s.h === next.h ? s : next));
      if (el) setInner(el.clientWidth);
    };
    update();
    window.addEventListener('resize', update);
    const ro = typeof ResizeObserver === 'undefined' || !el ? null : new ResizeObserver(update);
    if (el) ro?.observe(el);
    return () => {
      window.removeEventListener('resize', update);
      ro?.disconnect();
    };
  }, [ref]);
  return { ...size, inner };
}

export const EchoBookshelf: React.FC<EchoBookshelfProps> = ({
  wallpaper,
  books,
  onOpenBook,
  onDeleteBook,
  ownWritingIn,
  onUploadSuccess,
  profileButton,
  notes,
  continueBook,
  onContinue,
  hints,
  progress,
  order,
  favourites,
  onFavourite,
  onReadAgain,
  theme,
  onPickTheme,
}) => {
  const [isUploading, setIsUploading] = useState(false);
  // Several dropped books: which one is being read now ("2 of 3"); null for a single book.
  const [queue, setQueue] = useState<{ at: number; of: number } | null>(null);
  // A file is being dragged over the window: the "Drop to add" card shows.
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  // Book whose "Remove?" confirmation is showing, and the one being removed right now
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const shelfRef = useRef<HTMLDivElement>(null);
  // Where focus goes once the remove question closes: a book's "⋯" button, a book's open button, or the "+" spot.
  const focusAfter = useRef<{ kind: 'more' | 'open'; id: string } | 'add' | null>(null);
  useEffect(() => {
    const target = focusAfter.current;
    if (!target) return;
    focusAfter.current = null;
    const sel = target === 'add' ? '[data-echo-add]' : `[data-echo-${target.kind}="${CSS.escape(target.id)}"]`;
    shelfRef.current?.querySelector<HTMLElement>(sel)?.focus();
  });
  const { w, h, inner } = useShelfLayout(shelfRef);
  const step = bookStep(w);
  // A full row spreads out to the ledge's right end; a row that is not full stays packed from the left.
  const { perLedge, fullStep } = ledgeRow(inner, w);

  const confirmDelete = async (book: BookMetadata, withNotes: boolean) => {
    setError(null);
    setDeletingId(book.id);
    // After a removal focus goes to the next book (or the "+" spot); if it fails, back to this book's "⋯".
    const next = books[books.findIndex((b) => b.id === book.id) + 1];
    focusAfter.current = { kind: 'more', id: book.id };
    try {
      await onDeleteBook(book, withNotes);
      focusAfter.current = next ? { kind: 'open', id: next.id } : 'add';
    } catch (err: unknown) {
      setError(err instanceof Error && err.message ? err.message : 'Could not remove this book');
    } finally {
      setDeletingId(null);
      setConfirmId(null);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const input = e.target;
    const file = input.files?.[0];
    // Reset so choosing the same file again still fires onChange.
    input.value = '';
    if (file) {
      const { books: picked } = bookFiles([file]);
      await addBooks(picked, 0); // not a PDF or EPUB: "Echo reads PDF and EPUB files."
    }
  };

  // Uploads one book; the reason it failed, or null. Shows nothing itself: the caller tells the reader.
  const upload = async (file: File, open: boolean): Promise<string | null> => {
    try {
      const result = await uploadPdf(file);
      onUploadSuccess({ metadata: result.book, chapters: result.chapters }, open);
      return null;
    } catch (err: unknown) {
      // The backend's 400/413 detail (e.g. "File is not a PDF", size limit).
      return err instanceof Error && err.message ? err.message : 'Failed to import book';
    }
  };

  // The books still to read in the running queue: a drop while Echo is reading joins it ("3 of 3"), never runs
  // alongside. `total` counts every book of the queue, `rejected` every file Echo can't read.
  const queueRef = useRef<{ pending: File[]; total: number; rejected: number } | null>(null);

  // One book (picked with "+" or dropped alone) is added and opened; several are added one after another and the
  // reader stays on the shelf. Every failure is named at the end; files Echo can't read are counted.
  const addBooks = async (files: File[], rejected: number) => {
    const running = queueRef.current;
    if (running) {
      running.pending.push(...files);
      running.total += files.length;
      running.rejected += rejected;
      return;
    }
    if (files.length === 0) {
      setError('Echo reads PDF and EPUB files.');
      return;
    }
    const q = { pending: [...files], total: files.length, rejected };
    queueRef.current = q;
    setError(null);
    setIsUploading(true);
    const failures: { name: string; why: string }[] = [];
    try {
      for (let done = 0; q.pending.length > 0; ) {
        const file = q.pending.shift()!;
        done++;
        // Opened only when it is the only book of the queue (nothing else dropped meanwhile).
        const open = q.total === 1;
        if (!open) setQueue({ at: done, of: q.total });
        const why = await upload(file, open);
        if (why) failures.push({ name: file.name, why });
      }
    } finally {
      queueRef.current = null;
      setQueue(null);
      setIsUploading(false);
    }
    // A single book's own reason reads best alone ("File is not a PDF"); a queue gets the count and every name.
    const alone = q.total === 1 && q.rejected === 0;
    setError(alone ? (failures[0]?.why ?? null) : dropMessage({
      added: q.total - failures.length,
      failures: failures.map((f) => `${f.name}: ${f.why}`),
      rejected: q.rejected,
    }));
  };

  const processDropped = (files: FileList) => {
    const { books: dropped, rejected } = bookFiles(files);
    void addBooks(dropped, rejected);
  };
  const dropRef = useRef(processDropped);
  dropRef.current = processDropped;

  // Drag a file anywhere over the shelf. Counted, because the drag enters and leaves every element on its way;
  // a drag that leaves the window, is cancelled, or loses the window's focus always hides the card.
  useEffect(() => {
    let depth = 0;
    const reset = () => {
      depth = 0;
      setDragging(false);
    };
    const enter = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      depth++;
      setDragging(true);
    };
    const leave = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0 || e.relatedTarget === null) reset();
    };
    const over = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
    };
    const drop = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      e.preventDefault();
      reset();
      if (e.dataTransfer?.files.length) dropRef.current(e.dataTransfer.files);
    };
    window.addEventListener('dragenter', enter);
    window.addEventListener('dragleave', leave);
    window.addEventListener('dragover', over);
    window.addEventListener('drop', drop);
    window.addEventListener('dragend', reset);
    window.addEventListener('blur', reset);
    return () => {
      window.removeEventListener('dragenter', enter);
      window.removeEventListener('dragleave', leave);
      window.removeEventListener('dragover', over);
      window.removeEventListener('drop', drop);
      window.removeEventListener('dragend', reset);
      window.removeEventListener('blur', reset);
    };
  }, []);

  const pickFile = () => fileInputRef.current?.click();
  const addWords = addSpotWords(books.length);

  const addSpot = (
    <div style={{ width: w }}>
      <button
        type="button"
        data-echo-add=""
        onClick={pickFile}
        disabled={isUploading}
        aria-busy={isUploading}
        aria-label={isUploading ? 'Reading your book' : addWords.label}
        style={{ width: w, height: h }}
        className="group relative rounded-[2px_3px_3px_2px] border-2 border-dashed border-line disabled:border-transparent text-ink font-serif flex flex-col items-center justify-center gap-2 px-3 text-center cursor-pointer disabled:cursor-wait enabled:hover:border-ink enabled:hover:bg-[color-mix(in_srgb,var(--ink)_6%,transparent)] outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
      >
        {isUploading ? (
          <>
            <svg aria-hidden="true" className="echo-line-round" width={w} height={h} fill="none">
              <rect x="1" y="1" width={w - 2} height={h - 2} rx="3" />
              <rect x="1" y="1" width={w - 2} height={h - 2} rx="3" pathLength={100} />
            </svg>
            <span className="font-sans text-sm leading-snug">
              Reading your book{queue ? ` (${queue.at} of ${queue.of})` : ''}
            </span>
            <span className="font-sans text-xs leading-snug text-muted">Scanned books take longer</span>
          </>
        ) : (
          // A ghost book laid out like a cover: dashed spine line, title top-left, a round + where the progress ring
          // sits, the tip where the author goes.
          <span aria-hidden="true" className="absolute inset-0 block text-left">
            <span
              className="absolute block border-l-2 border-dashed border-hairline group-hover:border-line"
              style={{ left: Math.round(w * 0.05), top: 6, bottom: 6 }}
            />
            <span
              className="absolute flex flex-col justify-between"
              style={{ left: pct(COVER_TITLE_BOX.left), right: pct(COVER_TITLE_BOX.right), top: pct(COVER_TITLE_BOX.top), bottom: pct(COVER_TITLE_BOX.bottom) }}
            >
              <span
                className="block font-serif italic font-semibold text-muted group-hover:text-ink"
                style={{ fontSize: Math.round(w * 0.115), lineHeight: TITLE_LINE_HEIGHT }}
              >
                {addWords.title}
              </span>
              <span
                className="grid place-items-center rounded-full border-2 border-ink font-serif font-light"
                style={{ width: Math.round(w * RING_SHARE), height: Math.round(w * RING_SHARE), fontSize: Math.round(w * 0.18), lineHeight: 1 }}
              >
                +
              </span>
              <span
                className="block font-serif text-muted group-hover:text-ink"
                style={{ fontSize: Math.max(8, Math.round(w * 0.07)), lineHeight: 1.25 }}
              >
                {addWords.tip[0]}
                <br />
                {addWords.tip[1]}
              </span>
            </span>
          </span>
        )}
      </button>
    </div>
  );
  // The words are inside the box; the empty note keeps the row of notes lined up.
  const addNote = <BookNote note="" />;

  const byId = new Map(books.map((b) => [b.id, b]));
  const shelfOrder = shelfStyles(books.map((b) => b.book_id));
  const styles = new Map(books.map((b, i) => [b.id, shelfOrder[i]]));

  // A book shows `rowStep` px before the next one covers it; the last book on a ledge shows all of it.
  const slotFor = (id: string, isLast: boolean, rowStep: number): Omit<PlankSlot, 'delay'> => {
    const book = byId.get(id)!;
    const title = displayTitle(book.title);
    const width = isLast ? w : rowStep;
    // A book waiting for its "Remove?" answer shows the question over its place until it is answered.
    if (book.id === confirmId || book.id === deletingId) {
      return {
        key: id,
        kind: 'asking',
        width,
        book: (
          <RemoveConfirm
            book={book}
            w={w}
            h={h}
            favourite={favourites.includes(book.id)}
            deleting={book.id === deletingId}
            onCancel={() => {
              focusAfter.current = { kind: 'more', id: book.id };
              setConfirmId(null);
            }}
            own={ownWritingIn(book.id)}
            onConfirm={(withNotes) => confirmDelete(book, withNotes)}
          />
        ),
        note: null,
      };
    }
    return {
      key: id,
      kind: 'book',
      width,
      book: (
        <BookCover
          book={book}
          {...styles.get(book.id)!}
          w={w}
          h={h}
          hitW={width}
          onOpen={() => onOpenBook(book)}
          favourite={favourites.includes(book.id)}
          onFavourite={() => onFavourite(book.id, !favourites.includes(book.id))}
          onRemove={() => setConfirmId(book.id)}
          onReadAgain={onReadAgain && progress[book.id] === 'done' ? () => onReadAgain(book) : undefined}
          hint={hints[book.id]}
          progress={progress[book.id] ?? null}
        />
      ),
      // How far the reader is shows on the cover (its ring), so books need no note under the shelf.
      note: notes[book.id] ? <BookNote title={title} note={notes[book.id]} /> : null,
    };
  };

  // Ledges of packed books; the dashed "+" stands after the last book when it fits there whole, else on a new ledge.
  // Each slot's entrance starts STAGGER_MS after the one before, counted across the whole shelf.
  let n = 0;
  const delay = () => Math.min(n++ * STAGGER_MS, STAGGER_CAP_MS);
  // Colours above follow the library's order (they never change when a book moves); places follow `order`.
  const shown = order ? [...order.filter((id) => byId.has(id)), ...books.map((b) => b.id).filter((id) => !order.includes(id))] : books.map((b) => b.id);
  const ledges: PlankSlot[][] = chunkShelf(shown, perLedge).map((ids) =>
    ids.map((id, i) => ({ ...slotFor(id, i === ids.length - 1, ids.length === perLedge ? fullStep : step), delay: delay() })),
  );
  const addSlot: PlankSlot = { key: 'add', kind: 'add', width: w, book: addSpot, note: addNote, delay: delay() };
  const last = ledges[ledges.length - 1];
  // The "+" is flat, so its right edge is its box's; the first book's pull left gives the row turnInset px more.
  if (last && last.length < perLedge && (last.length - 1) * step + w + ADD_GAP + w <= inner + turnInset(w)) last.push(addSlot);
  else ledges.push([addSlot]);

  return (
    // Clipped sideways at the page's edges: while a book is hovered, the books after it slide past the ledge's end.
    <div className="w-full overflow-x-clip">
    <WindowLight wallpaper={wallpaper} />
    {/* Positioned and later than the window light, so the shelf always draws over it. */}
    <div className="relative max-w-5xl mx-auto px-5 sm:px-10 py-8 w-full font-sans text-ink">
      <CoverFilters />
      {dragging && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[color-mix(in_srgb,var(--page)_80%,transparent)] p-8 pointer-events-none"
          role="status"
          aria-live="polite"
        >
          <div className="rounded border-2 border-dashed border-ink bg-paper px-10 py-8 text-center">
            <p className="text-xl font-semibold">Drop to add to your shelf</p>
            <p className="mt-1 text-sm text-muted">PDF and EPUB books</p>
          </div>
        </div>
      )}
      <input
        ref={fileInputRef}
        type="file"
        accept={BOOK_ACCEPT}
        onChange={handleFileChange}
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
      />

      <header className="flex items-center justify-between border-b border-hairline pb-4 mb-8">
        <h1 className="font-serif text-xl font-semibold">
          Echo <em className="font-normal text-muted">audiobooks</em>
        </h1>
        <div className="flex items-center gap-3">
          <ThemeDots theme={theme} onPick={onPickTheme} />
          <ProfileButton {...profileButton} />
        </div>
      </header>

      <div className="flex items-baseline justify-between mb-2">
        <h2 className="font-serif text-2xl font-semibold">Your shelf</h2>
        <span className="text-sm text-muted">
          {books.length} {books.length === 1 ? 'book' : 'books'}
        </span>
      </div>

      {continueBook && (
        <p className="mb-6 text-sm text-muted">
          <button
            type="button"
            onClick={onContinue}
            className="text-left underline decoration-hairline underline-offset-4 hover:text-ink"
          >
            Continue <em className="text-ink">{displayTitle(continueBook.book.title)}</em>
            {continueBook.label ? ` · ${continueBook.label}` : ''}
          </button>
        </p>
      )}

      {error && (
        <p role="alert" className="text-sm text-ink border-l-2 border-accent pl-3 mb-4">
          {error}
        </p>
      )}

      <div ref={shelfRef} className="mt-8">
        {ledges.map((row, i) => (
          <ShelfPlank key={i} slots={row} shift={hoverShift(w)} inset={turnInset(w)} full={row.length === perLedge && row.every((s) => s.kind !== 'add')} />
        ))}
      </div>
    </div>
    </div>
  );
};
