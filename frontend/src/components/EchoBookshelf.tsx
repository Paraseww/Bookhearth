'use client';

import { bookFiles, hasDraggedFiles, isBookFile, BOOK_ACCEPT } from '@/lib/books';
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AccountUser, BookMetadata, Chapter } from '@/lib/types';
import { AccountMenu } from './AccountMenu';
import { BookCover, BookNote, CoverFilters, RemoveConfirm } from './BookCover';
import { ShelfPlank, ADD_GAP, LEDGE_PAD, type PlankSlot } from './ShelfPlank';
import { uploadPdf } from '@/lib/api';
import { PALETTES, THEME_LABELS, type ReaderTheme } from '@/lib/theme';
import { bookSize, bookStep, booksPerLedge, chunkShelf, displayTitle, hoverShift, ledgeCapacity, shelfStyles } from '@/lib/shelf';

interface EchoBookshelfProps {
  books: BookMetadata[];
  onOpenBook: (book: BookMetadata) => void;
  onDeleteBook: (book: BookMetadata) => Promise<void>;
  /** A book was added; `open` is false while several dropped books are added one after another. */
  onUploadSuccess: (data: { metadata: BookMetadata; chapters: Chapter[] }, open: boolean) => void;
  onOpenGateway: () => void;
  user: AccountUser;
  onSignOut: () => void;
  /** Shelf note per book id ("45% read", "✓ Finished" or "New"). */
  notes: Record<string, string>;
  /** Shown on hover per book id: where the reader is ("Chapter 2 of 9"). */
  hints: Record<string, string>;
  /** Which books show the bookmark ribbon (started, not finished). */
  /** The progress ring per book (null: not started). */
  progress: Record<string, number | 'done' | null>;
  /** The order books stand in (book ids; `shelfOrder`): reading first, then new, then finished. Default: `books`. */
  order?: string[];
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

/** Book size from the screen width, and the ledge's inner width measured from the shelf element. */
function useShelfLayout(ref: React.RefObject<HTMLElement | null>): { w: number; h: number; inner: number } {
  const [size, setSize] = useState(() => bookSize(typeof window !== 'undefined' ? window.innerWidth : 0));
  const [inner, setInner] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    const update = () => {
      const next = bookSize(window.innerWidth);
      setSize((s) => (s.w === next.w && s.h === next.h ? s : next));
      if (el) setInner(Math.max(0, el.clientWidth - 2 * LEDGE_PAD));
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
  books,
  onOpenBook,
  onDeleteBook,
  onUploadSuccess,
  onOpenGateway,
  user,
  onSignOut,
  notes,
  continueBook,
  onContinue,
  hints,
  progress,
  order,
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
  // Room for the hover shift is kept free, so a moved last book or "+" is never cut off by the ledge's edge.
  const room = ledgeCapacity(inner, w);
  const perLedge = booksPerLedge(room, w);

  const confirmDelete = async (book: BookMetadata) => {
    setError(null);
    setDeletingId(book.id);
    // After a removal focus goes to the next book (or the "+" spot); if it fails, back to this book's "⋯".
    const next = books[books.findIndex((b) => b.id === book.id) + 1];
    focusAfter.current = { kind: 'more', id: book.id };
    try {
      await onDeleteBook(book);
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
      await processFile(file);
    }
  };

  const processFile = async (file: File, open = true): Promise<boolean> => {
    if (!isBookFile(file.name)) {
      setError('Echo reads PDF and EPUB files.');
      return false;
    }

    setError(null);
    setIsUploading(true);

    try {
      const result = await uploadPdf(file);
      onUploadSuccess({ metadata: result.book, chapters: result.chapters }, open);
      return true;
    } catch (err: unknown) {
      // Shows the backend's 400/413 detail (e.g. "File is not a PDF", size limit).
      const why = err instanceof Error && err.message ? err.message : 'Failed to import book';
      setError(open ? why : `${file.name}: ${why}`);
      return false;
    } finally {
      setIsUploading(false);
    }
  };

  // Dropped files: one book is added and opened, as with "+"; several are added one after another and the
  // reader stays on the shelf. Files Echo can't read are named in the message; the others are still added.
  const processDropped = async (files: FileList) => {
    if (isUploading) return;
    const { books: dropped, rejected } = bookFiles(files);
    if (dropped.length === 0) {
      setError('Echo reads PDF and EPUB files.');
      return;
    }
    if (dropped.length === 1) {
      await processFile(dropped[0]);
    } else {
      let failed = false;
      for (let i = 0; i < dropped.length; i++) {
        setQueue({ at: i + 1, of: dropped.length });
        if (!(await processFile(dropped[i], false))) failed = true;
      }
      setQueue(null);
      if (failed) return; // the last failure's message stays
    }
    if (rejected > 0) setError(`Echo reads PDF and EPUB files, so ${rejected === 1 ? '1 file was' : `${rejected} files were`} left out.`);
  };
  const dropRef = useRef(processDropped);
  dropRef.current = processDropped;

  // Drag a file anywhere over the shelf. Counted, because the drag enters and leaves every element on its way.
  useEffect(() => {
    let depth = 0;
    const enter = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      depth++;
      setDragging(true);
    };
    const leave = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setDragging(false);
    };
    const over = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
    };
    const drop = (e: DragEvent) => {
      if (!hasDraggedFiles(e.dataTransfer?.types)) return;
      e.preventDefault();
      depth = 0;
      setDragging(false);
      if (e.dataTransfer?.files.length) void dropRef.current(e.dataTransfer.files);
    };
    window.addEventListener('dragenter', enter);
    window.addEventListener('dragleave', leave);
    window.addEventListener('dragover', over);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragenter', enter);
      window.removeEventListener('dragleave', leave);
      window.removeEventListener('dragover', over);
      window.removeEventListener('drop', drop);
    };
  }, []);

  const pickFile = () => fileInputRef.current?.click();

  const addSpot = (
    <div style={{ width: w }}>
      <button
        type="button"
        data-echo-add=""
        onClick={pickFile}
        disabled={isUploading || !!queue}
        aria-busy={isUploading}
        aria-label={isUploading ? 'Reading your book' : 'Add a book'}
        style={{ width: w, height: h }}
        className="rounded-[2px] border-2 border-dashed border-line text-muted font-serif flex flex-col items-center justify-center gap-2 px-2 text-center cursor-pointer disabled:cursor-wait hover:text-ink hover:border-ink outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
      >
        {isUploading ? (
          <>
            <span className="text-[11px] leading-snug text-muted">
              Reading your book…{queue ? ` (${queue.at} of ${queue.of})` : ''}
            </span>
            <span className="block w-4/5 h-px bg-hairline relative overflow-hidden" aria-hidden="true">
              <span className="echo-progress-bar absolute inset-y-0 w-1/3 bg-accent" />
            </span>
          </>
        ) : (
          <span className="text-3xl leading-none" aria-hidden="true">+</span>
        )}
      </button>
    </div>
  );
  const addNote = <BookNote note={isUploading || queue ? '' : books.length === 0 ? 'Add your first book' : 'Add a book'} />;

  const byId = new Map(books.map((b) => [b.id, b]));
  const shelfOrder = shelfStyles(books.map((b) => b.book_id));
  const styles = new Map(books.map((b, i) => [b.id, shelfOrder[i]]));

  // A packed book shows `step` px before the next one covers it; the last book on a ledge shows all of it.
  const slotFor = (id: string, isLast: boolean): Omit<PlankSlot, 'delay'> => {
    const book = byId.get(id)!;
    const title = displayTitle(book.title);
    const width = isLast ? w : step;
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
            deleting={book.id === deletingId}
            onCancel={() => {
              focusAfter.current = { kind: 'more', id: book.id };
              setConfirmId(null);
            }}
            onConfirm={() => confirmDelete(book)}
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
    ids.map((id, i) => ({ ...slotFor(id, i === ids.length - 1), delay: delay() })),
  );
  const addSlot: PlankSlot = { key: 'add', kind: 'add', width: w, book: addSpot, note: addNote, delay: delay() };
  const last = ledges[ledges.length - 1];
  const lastWidth = last ? (last.length - 1) * step + w : 0;
  if (last && lastWidth + ADD_GAP + w <= room) last.push(addSlot);
  else ledges.push([addSlot]);

  return (
    <div className="max-w-5xl mx-auto px-5 sm:px-10 py-8 w-full font-serif text-ink">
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
        <h1 className="text-xl font-semibold">
          Echo <em className="font-normal text-muted">audiobooks</em>
        </h1>
        <div className="flex items-center gap-3">
          <ThemeDots theme={theme} onPick={onPickTheme} />
          <button
            type="button"
            onClick={pickFile}
            disabled={isUploading || !!queue}
            className="px-3 py-1.5 text-sm border border-line rounded-sm text-ink hover:bg-paper disabled:opacity-50 disabled:cursor-wait"
          >
            + Add a book
          </button>
          <AccountMenu user={user} onSignOut={onSignOut} onOpenClaudeSettings={onOpenGateway} />
        </div>
      </header>

      <div className="flex items-baseline justify-between mb-2">
        <h2 className="text-2xl font-semibold">Your shelf</h2>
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
          <ShelfPlank key={i} slots={row} shift={hoverShift(w)} />
        ))}
      </div>
    </div>
  );
};
