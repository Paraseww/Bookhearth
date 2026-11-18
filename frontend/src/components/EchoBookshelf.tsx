'use client';

import React, { useRef, useState } from 'react';
import {
  BookOpen,
  Plus,
  User,
  Sparkles,
  Loader2,
  Play,
  Trash2,
} from 'lucide-react';
import { BookMetadata, Chapter } from '@/lib/types';
import { uploadPdf } from '@/lib/api';
import { ReaderTheme } from './ReaderDisplayModal';
import { AiUploadPrompt } from './AiUploadPrompt';
import { rememberSkipAiUploadPrompt, shouldAskAiOnUpload } from '@/lib/aiPrompt';

interface EchoBookshelfProps {
  books: BookMetadata[];
  activeBook: BookMetadata | null;
  activeChapter: Chapter | null;
  onOpenBook: (book: BookMetadata) => void;
  onDeleteBook: (book: BookMetadata) => Promise<void>;
  onResumeReading: () => void;
  onUploadSuccess: (data: { metadata: BookMetadata; chapters: Chapter[] }) => void;
  theme: ReaderTheme;
  onOpenGateway: () => void;
  isAiConfigured?: boolean;
  activeProviderName?: string;
}

export const EchoBookshelf: React.FC<EchoBookshelfProps> = ({
  books,
  activeBook,
  activeChapter,
  onOpenBook,
  onDeleteBook,
  onResumeReading,
  onUploadSuccess,
  theme,
  onOpenGateway,
  isAiConfigured,
  activeProviderName,
}) => {
  const [isUploading, setIsUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [askAi, setAskAi] = useState(false);

  const storage = (): Storage | null => {
    try {
      return window.localStorage;
    } catch {
      return null;
    }
  };

  /** Add PDF: without AI, recommend connecting it first (once, unless the person opted out). */
  const handleAddClick = () => {
    if (shouldAskAiOnUpload(Boolean(isAiConfigured), storage())) setAskAi(true);
    else fileInputRef.current?.click();
  };
  // Book whose "Remove?" confirmation is showing, and the one being removed right now
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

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

  const isDark = theme === 'dark';
  const isSepia = theme === 'sepia';

  const cardBg = isDark
    ? 'bg-[#181B22] border-[#262B37] text-[#DDD7CE]'
    : isSepia
    ? 'bg-[#EFE5CD] border-[#DCCCA7] text-[#3D3222]'
    : 'bg-[#F5ECE0] border-[#E3D3BE] text-[#2C2621]';

  const cardHover = isDark
    ? 'hover:border-amber-500/60 hover:bg-[#1E232D]'
    : isSepia
    ? 'hover:border-[#966733] hover:bg-[#E8DCBF]'
    : 'hover:border-[#966733] hover:bg-[#EFE2D2]';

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
    setUploadStatus('');
    setIsUploading(true);
    setUploadStatus('Importing book & segmenting chapters...');

    try {
      const result = await uploadPdf(file);
      setUploadStatus(`Ready! Extracted ${result.chapters?.length || 0} chapters.`);
      onUploadSuccess({
        metadata: result.book,
        chapters: result.chapters,
      });
    } catch (err: unknown) {
      // Shows the backend's 400/413 detail (e.g. "File is not a PDF", size limit).
      setUploadStatus('');
      setError(err instanceof Error && err.message ? err.message : 'Failed to import PDF');
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-6 sm:px-10 py-10 w-full animate-in fade-in duration-300">
      {/* Bookshelf Header */}
      <div className="flex items-center justify-between border-b border-black/10 dark:border-white/10 pb-6 mb-8">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-widest opacity-50 block mb-1">
            Echo Literary Reader
          </span>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">Your Bookshelf</h1>
        </div>

        {/* AI Gateway Switcher Pill */}
        <button
          type="button"
          onClick={onOpenGateway}
          className={`px-3.5 py-1.5 rounded-xl text-xs font-medium border flex items-center gap-2 transition ${
            !isAiConfigured
              ? 'border-amber-500/40 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20 shadow-sm shadow-amber-500/10'
              : `${cardBg} ${cardHover} text-slate-300 hover:text-white`
          }`}
          title={isAiConfigured ? 'AI Engine Ready' : 'AI not connected - click to sign in with Claude'}
        >
          {!isAiConfigured ? (
            <>
              <span className="w-2 h-2 rounded-full bg-amber-400 animate-pulse shrink-0" />
              <span className="font-semibold text-amber-300">Sign in to AI</span>
            </>
          ) : (
            <>
              <Sparkles className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="font-medium">{activeProviderName || 'AI Ready'}</span>
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" />
            </>
          )}
        </button>
      </div>

      {/* Continue Reading Feature Card */}
      {activeBook && (
        <button
          type="button"
          onClick={onResumeReading}
          aria-label={`Resume reading ${activeBook.title}`}
          className={`w-full text-left cursor-pointer rounded-3xl border p-6 sm:p-8 mb-10 transition-all shadow-lg flex flex-col md:flex-row items-start md:items-center justify-between gap-6 ${cardBg} ${cardHover}`}
        >
          <div className="flex items-start gap-5">
            {/* Spine / Mini Cover */}
            <div className="w-16 h-24 rounded-2xl bg-gradient-to-br from-amber-600/30 to-amber-900/40 border border-amber-500/30 flex items-center justify-center shrink-0 shadow-md">
              <BookOpen className="w-8 h-8 text-amber-500" />
            </div>

            <div>
              <span className="text-[10px] font-bold uppercase tracking-widest px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-400 border border-amber-500/20 inline-block mb-1.5">
                Currently Reading
              </span>
              <h2 className="text-xl sm:text-2xl font-bold tracking-tight">{activeBook.title}</h2>
              <p className="text-xs opacity-70 mt-1 flex items-center gap-1.5">
                <User className="w-3 h-3" />
                <span>{activeBook.author || 'Author Unknown'}</span>
                <span>•</span>
                <span>{activeBook.total_chapters} Chapters</span>
              </p>
              {activeChapter && (
                <p className="text-xs font-semibold text-amber-600 dark:text-amber-400 mt-2">
                  Resume: {activeChapter.title}
                </p>
              )}
            </div>
          </div>

          <span
            aria-hidden="true"
            className="px-5 py-2.5 rounded-xl bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold shadow-md shadow-amber-600/30 flex items-center gap-2 transition shrink-0"
          >
            <Play className="w-4 h-4 fill-white" />
            <span>Resume Reading</span>
          </span>
        </button>
      )}

      {/* Books Grid */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-bold uppercase tracking-wider opacity-70">
            Books in Library
          </h3>
          <span className="text-xs opacity-50">
            {books.length} {books.length === 1 ? 'Book' : 'Books'}
          </span>
        </div>

        {error && (
          <p role="alert" className="text-xs text-rose-500 font-medium mb-3">
            {error}
          </p>
        )}

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4 sm:gap-6">
          {/* 1. Add Book Card (Dropzone) */}
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleFileChange}
            className="hidden"
            tabIndex={-1}
            aria-hidden="true"
          />
          <AiUploadPrompt
            open={askAi}
            onClose={() => setAskAi(false)}
            onConnect={() => {
              setAskAi(false);
              onOpenGateway();
            }}
            onContinue={(dontAskAgain) => {
              if (dontAskAgain) rememberSkipAiUploadPrompt(storage());
              setAskAi(false);
              fileInputRef.current?.click();
            }}
          />
          <button
            type="button"
            onClick={handleAddClick}
            disabled={isUploading}
            aria-busy={isUploading}
            className={`cursor-pointer disabled:cursor-wait rounded-2xl border-2 border-dashed p-6 text-center flex flex-col items-center justify-center transition min-h-[220px] ${cardBg} ${cardHover}`}
          >
            {isUploading ? (
              <Loader2 className="w-8 h-8 animate-spin text-amber-500 mb-2" />
            ) : (
              <div className="w-10 h-10 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-600 dark:text-amber-400 mb-2">
                <Plus className="w-5 h-5" />
              </div>
            )}
            <span className="text-xs font-bold block">
              {isUploading ? 'Importing...' : 'Add PDF Book'}
            </span>
            <span className="text-[10px] opacity-60 block mt-1">Up to 150MB</span>

            {uploadStatus && (
              <span className="text-[10px] text-emerald-500 mt-2 block font-medium">
                {uploadStatus}
              </span>
            )}
          </button>

          {/* Existing Books */}
          {books.map((book) => {
            const isSelected = activeBook?.id === book.id;
            const isConfirming = confirmId === book.id;
            const isDeleting = deletingId === book.id;

            return (
              <div key={book.id} className="relative group">
                <button
                  type="button"
                  onClick={() => onOpenBook(book)}
                  disabled={isConfirming || isDeleting}
                  aria-current={isSelected ? 'true' : undefined}
                  className={`w-full h-full text-left cursor-pointer disabled:cursor-default rounded-2xl border p-4 transition flex flex-col justify-between min-h-[220px] shadow-sm ${cardBg} ${cardHover} ${
                    isSelected ? 'ring-2 ring-amber-500' : ''
                  }`}
                >
                  <div>
                    {/* Book Cover Mock (2:3 ratio) */}
                    <div className="w-full h-28 rounded-xl bg-gradient-to-br from-amber-600/20 via-black/10 to-transparent border border-black/10 dark:border-white/10 flex items-center justify-center mb-3 group-hover:scale-[1.02] transition">
                      <BookOpen className="w-8 h-8 text-amber-600 dark:text-amber-400 opacity-80" />
                    </div>

                    <h4 className="text-xs font-bold line-clamp-2 leading-snug">{book.title}</h4>
                    <p className="text-[11px] opacity-60 truncate mt-1">
                      {book.author || 'Author Unknown'}
                    </p>
                  </div>

                  <div className="pt-2 border-t border-black/5 dark:border-white/5 text-[10px] opacity-50 flex items-center justify-between mt-2">
                    <span>{book.total_chapters || 0} chs</span>
                    <span>{book.total_pages || 0} pages</span>
                  </div>
                </button>

                {/* Remove button: shows on hover or keyboard focus, always on touch screens */}
                {!isConfirming && !isDeleting && (
                  <button
                    type="button"
                    onClick={() => setConfirmId(book.id)}
                    aria-label={`Remove ${book.title} from library`}
                    title="Remove from library"
                    className="absolute top-6 right-6 p-1.5 rounded-lg bg-black/55 text-slate-200 hover:bg-rose-600 hover:text-white transition opacity-0 group-hover:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}

                {/* Confirmation */}
                {(isConfirming || isDeleting) && (
                  <div
                    role="alertdialog"
                    aria-label={`Remove ${book.title}?`}
                    className="absolute inset-0 rounded-2xl bg-black/80 backdrop-blur-sm flex flex-col items-center justify-center gap-3 p-4 text-center text-slate-100"
                  >
                    <p className="text-xs font-bold">Remove this book?</p>
                    <p className="text-[10px] opacity-70 leading-snug">
                      The PDF, its chapter text and its audio will be deleted.
                    </p>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setConfirmId(null)}
                        disabled={isDeleting}
                        autoFocus
                        className="px-3 py-1.5 rounded-lg text-[11px] font-semibold border border-white/20 hover:bg-white/10 disabled:opacity-40 transition"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        onClick={() => confirmDelete(book)}
                        disabled={isDeleting}
                        className="px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-60 flex items-center gap-1.5 transition"
                      >
                        {isDeleting ? <Loader2 className="w-3 h-3 animate-spin" /> : <Trash2 className="w-3 h-3" />}
                        Remove
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

