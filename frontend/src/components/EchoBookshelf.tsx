'use client';

import React, { useEffect, useRef, useState } from 'react';
import { AccountUser, BookMetadata, Chapter } from '@/lib/types';
import { AccountMenu } from './AccountMenu';
import { BookCover, CoverFilters } from './BookCover';
import { ShelfPlank } from './ShelfPlank';
import { uploadPdf } from '@/lib/api';

interface EchoBookshelfProps {
  books: BookMetadata[];
  onOpenBook: (book: BookMetadata) => void;
  onDeleteBook: (book: BookMetadata) => Promise<void>;
  onUploadSuccess: (data: { metadata: BookMetadata; chapters: Chapter[] }) => void;
  onOpenGateway: () => void;
  user: AccountUser;
  onSignOut: () => void;
  /** Shelf note per book id ("Chapter 2 of 9" or "New"). */
  notes: Record<string, string>;
  continueBook: { book: BookMetadata; label: string } | null;
  onContinue: () => void;
}

/** Books per plank: 5 from 1024px, 4 from 640px, 3 below. */
function columnsFor(width: number): number {
  if (width >= 1024) return 5;
  if (width >= 640) return 4;
  return 3;
}

function useColumns(): number {
  const [columns, setColumns] = useState(3);
  useEffect(() => {
    const update = () => setColumns(columnsFor(window.innerWidth));
    update();
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);
  return columns;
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
}) => {
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  // Book whose "Remove?" confirmation is showing, and the one being removed right now
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const columns = useColumns();

  const confirmDelete = async (book: BookMetadata) => {
    setError(null);
    setDeletingId(book.id);
    try {
      await onDeleteBook(book);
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

  const processFile = async (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('Please choose a valid PDF file.');
      return;
    }

    setError(null);
    setIsUploading(true);

    try {
      const result = await uploadPdf(file);
      onUploadSuccess({
        metadata: result.book,
        chapters: result.chapters,
      });
    } catch (err: unknown) {
      // Shows the backend's 400/413 detail (e.g. "File is not a PDF", size limit).
      setError(err instanceof Error && err.message ? err.message : 'Failed to import PDF');
    } finally {
      setIsUploading(false);
    }
  };

  const pickFile = () => fileInputRef.current?.click();

  const addSpot = (
    <div key="add" className="mx-auto w-full max-w-[120px]">
      <button
        type="button"
        onClick={pickFile}
        disabled={isUploading}
        aria-busy={isUploading}
        aria-label={isUploading ? 'Reading your PDF' : 'Add a PDF'}
        className="w-full aspect-[5/7] rounded-[2px] border-2 border-dashed border-line text-muted font-serif flex flex-col items-center justify-center gap-2 px-2 text-center cursor-pointer disabled:cursor-wait hover:text-ink hover:border-ink outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
      >
        {isUploading ? (
          <>
            <span className="text-[11px] leading-snug text-muted">Reading your PDF…</span>
            <span className="block w-4/5 h-px bg-hairline relative overflow-hidden" aria-hidden="true">
              <span className="echo-progress-bar absolute inset-y-0 w-1/3 bg-accent" />
            </span>
          </>
        ) : (
          <span className="text-3xl leading-none" aria-hidden="true">+</span>
        )}
      </button>
      <p className="mt-2 text-[11px] text-muted font-serif text-center">
        {isUploading ? '' : books.length === 0 ? 'Add your first PDF' : 'Add a PDF'}
      </p>
    </div>
  );

  const items: React.ReactNode[] = books.map((book) => {
    const isConfirming = confirmId === book.id;
    const isDeleting = deletingId === book.id;
    if (isConfirming || isDeleting) {
      return (
        <div
          key={book.id}
          role="alertdialog"
          aria-label={`Remove ${book.title}?`}
          className="mx-auto w-full max-w-[120px] aspect-[5/7] rounded-[2px] border border-hairline bg-paper p-2 flex flex-col items-center justify-center gap-2 text-center font-serif text-ink"
        >
          <p className="text-xs font-semibold">Remove this book?</p>
          <p className="text-[10px] text-muted leading-snug">
            The PDF, its chapter text and its audio will be deleted.
          </p>
          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={() => setConfirmId(null)}
              disabled={isDeleting}
              autoFocus
              className="px-2 py-1 text-[11px] border border-line rounded-sm text-ink disabled:opacity-40"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => confirmDelete(book)}
              disabled={isDeleting}
              className="px-2 py-1 text-[11px] rounded-sm bg-ink text-paper disabled:opacity-60"
            >
              {isDeleting ? 'Removing…' : 'Remove'}
            </button>
          </div>
        </div>
      );
    }
    return (
      <BookCover
        key={book.id}
        book={book}
        note={notes[book.id] ?? 'New'}
        onOpen={() => onOpenBook(book)}
        onRemove={() => setConfirmId(book.id)}
      />
    );
  });
  items.push(addSpot);

  const planks: React.ReactNode[][] = [];
  for (let i = 0; i < items.length; i += columns) planks.push(items.slice(i, i + columns));

  return (
    <div className="max-w-5xl mx-auto px-5 sm:px-10 py-8 w-full font-serif text-ink">
      <CoverFilters />
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,application/pdf"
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
          <button
            type="button"
            onClick={pickFile}
            disabled={isUploading}
            className="px-3 py-1.5 text-sm border border-line rounded-sm text-ink hover:bg-paper disabled:opacity-50 disabled:cursor-wait"
          >
            + Add a PDF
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
            Continue <em className="text-ink">{continueBook.book.title}</em>
            {continueBook.label ? ` · ${continueBook.label}` : ''}
          </button>
        </p>
      )}

      {error && (
        <p role="alert" className="text-sm text-ink border-l-2 border-accent pl-3 mb-4">
          {error}
        </p>
      )}

      <div className="mt-8">
        {planks.map((row, i) => (
          <ShelfPlank key={i} columns={columns} sprig={i === 0}>
            {row}
          </ShelfPlank>
        ))}
      </div>
    </div>
  );
};
