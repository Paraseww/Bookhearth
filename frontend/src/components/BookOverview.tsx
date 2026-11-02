'use client';

import React, { useState } from 'react';
import { BookOpen, Sparkles, User, Tag, Loader2, Check } from 'lucide-react';
import { BookMetadata } from '@/lib/types';
import { refineMetadata } from '@/lib/api';

interface BookOverviewProps {
  metadata: BookMetadata;
  onMetadataUpdated: (updated: BookMetadata) => void;
}

export const BookOverview: React.FC<BookOverviewProps> = ({
  metadata,
  onMetadataUpdated,
}) => {
  const [isRefining, setIsRefining] = useState(false);
  const [refinedMessage, setRefinedMessage] = useState<string | null>(null);

  const handleRefineMetadata = async () => {
    const bookId = metadata.id || metadata.book_id;
    if (!bookId) return;

    setIsRefining(true);
    setRefinedMessage(null);
    try {
      const updated = await refineMetadata(bookId);
      const merged: BookMetadata = {
        ...metadata,
        title: updated.title || metadata.title,
        subtitle: updated.subtitle || metadata.subtitle,
        author: updated.author || metadata.author,
        genre: updated.genre || metadata.genre,
        description: updated.one_sentence_description || metadata.description,
      };
      onMetadataUpdated(merged);
      setRefinedMessage('Cover analysis complete! Metadata updated.');
      setTimeout(() => setRefinedMessage(null), 4000);
    } catch (err: any) {
      alert(err.message || 'Metadata Detective failed to process cover.');
    } finally {
      setIsRefining(false);
    }
  };

  return (
    <div className="rounded-3xl bg-gradient-to-b from-[#131722] to-[#0e121b] border border-slate-800/90 p-6 sm:p-7 shadow-xl">
      <div className="flex flex-col sm:flex-row items-start justify-between gap-4 border-b border-slate-800/80 pb-5">
        <div className="flex items-start gap-4">
          {/* Book Icon / Cover Art Mock */}
          <div className="w-14 h-18 sm:w-16 sm:h-20 rounded-2xl bg-gradient-to-br from-indigo-500/20 via-purple-500/10 to-slate-800 border border-indigo-500/30 flex items-center justify-center shrink-0 shadow-lg">
            <BookOpen className="w-7 h-7 text-indigo-400" />
          </div>

          <div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] uppercase font-bold tracking-wider text-indigo-400 bg-indigo-500/10 px-2 py-0.5 rounded-full border border-indigo-500/20">
                Active Book
              </span>
              {metadata.genre && (
                <span className="text-[10px] uppercase font-medium tracking-wide text-purple-300 bg-purple-500/10 px-2 py-0.5 rounded-full border border-purple-500/20 flex items-center gap-1">
                  <Tag className="w-2.5 h-2.5" />
                  {metadata.genre}
                </span>
              )}
            </div>

            <h2 className="text-xl sm:text-2xl font-bold text-white mt-1.5 tracking-tight leading-tight">
              {metadata.title || metadata.filename}
            </h2>

            {metadata.subtitle && (
              <p className="text-xs sm:text-sm text-slate-400 italic mt-0.5">
                {metadata.subtitle}
              </p>
            )}

            <div className="flex items-center gap-2 text-xs text-slate-300 mt-2">
              <User className="w-3.5 h-3.5 text-slate-400" />
              <span>{metadata.author || 'Author Unknown'}</span>
            </div>
          </div>
        </div>

        {/* Pillar 1: AI Metadata Detective Trigger */}
        <button
          onClick={handleRefineMetadata}
          disabled={isRefining}
          className="px-3.5 py-2 rounded-xl bg-purple-600/20 hover:bg-purple-600/30 border border-purple-500/40 text-purple-200 hover:text-white text-xs font-semibold flex items-center gap-1.5 transition shadow-sm shrink-0 self-start sm:self-center"
          title="Analyze cover and front matter to recover true title, author, and genre"
        >
          {isRefining ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin text-purple-400" />
          ) : (
            <Sparkles className="w-3.5 h-3.5 text-purple-400" />
          )}
          <span>{isRefining ? 'Detecting Cover...' : 'AI Metadata Detective'}</span>
        </button>
      </div>

      {/* Book Stats Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 mt-5">
        <div className="p-3 rounded-2xl bg-slate-900/60 border border-slate-800/80">
          <span className="text-[11px] text-slate-500 font-medium uppercase tracking-wider block">
            Total Chapters
          </span>
          <span className="text-base sm:text-lg font-bold text-slate-100 mt-0.5 block">
            {metadata.total_chapters || 0}
          </span>
        </div>

        <div className="p-3 rounded-2xl bg-slate-900/60 border border-slate-800/80">
          <span className="text-[11px] text-slate-500 font-medium uppercase tracking-wider block">
            Total Pages
          </span>
          <span className="text-base sm:text-lg font-bold text-slate-100 mt-0.5 block">
            {metadata.total_pages} Pages
          </span>
        </div>

        <div className="p-3 rounded-2xl bg-slate-900/60 border border-slate-800/80">
          <span className="text-[11px] text-slate-500 font-medium uppercase tracking-wider block">
            Filename
          </span>
          <span className="text-xs font-bold text-slate-200 mt-1 block truncate">
            {metadata.filename}
          </span>
        </div>
      </div>

      {metadata.description && (
        <div className="mt-4 p-3.5 rounded-2xl bg-slate-950/70 border border-slate-800/80 text-xs text-slate-400 leading-relaxed">
          <span className="text-slate-300 font-medium block mb-1">Book Summary:</span>
          {metadata.description}
        </div>
      )}

      {refinedMessage && (
        <div className="mt-3 flex items-center gap-1.5 text-xs text-purple-300 bg-purple-950/50 p-2.5 rounded-xl border border-purple-800/60">
          <Check className="w-3.5 h-3.5 text-purple-400" />
          <span>{refinedMessage}</span>
        </div>
      )}
    </div>
  );
};
