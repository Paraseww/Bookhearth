'use client';

import React, { useState } from 'react';
import { Headphones, Theater, FileText, CheckCircle2, Clock, ChevronRight, Search } from 'lucide-react';
import { Chapter } from '@/lib/types';

interface ChapterListProps {
  chapters: Chapter[];
  activeChapterId: string | null;
  onSelectChapter: (chapter: Chapter) => void;
  onPlayChapter: (chapter: Chapter, mode: 'narrator' | 'cinematic') => void;
  playingChapterId: string | null;
  isPlaying: boolean;
}

export const ChapterList: React.FC<ChapterListProps> = ({
  chapters,
  activeChapterId,
  onSelectChapter,
  onPlayChapter,
  playingChapterId,
  isPlaying,
}) => {
  const [filter, setFilter] = useState<'all' | 'numbered' | 'front_matter'>('all');
  const [searchQuery, setSearchQuery] = useState('');

  const filteredChapters = chapters.filter((ch) => {
    if (filter === 'numbered' && ch.is_front_matter) return false;
    if (filter === 'front_matter' && !ch.is_front_matter) return false;
    if (searchQuery.trim()) {
      return ch.title.toLowerCase().includes(searchQuery.toLowerCase());
    }
    return true;
  });

  const getEstimatedMinutes = (words: number) => {
    return Math.max(1, Math.round(words / 150));
  };

  return (
    <div className="rounded-3xl bg-gradient-to-b from-[#131722] to-[#0e121b] border border-slate-800/90 p-5 shadow-xl flex flex-col h-full max-h-[750px]">
      {/* Header & Tabs */}
      <div className="flex items-center justify-between border-b border-slate-800/80 pb-3 mb-3">
        <div>
          <h3 className="text-sm font-bold uppercase tracking-wider text-slate-300">
            Chapter Playlist
          </h3>
          <span className="text-[11px] text-slate-500">
            {chapters.length} sections extracted
          </span>
        </div>

        {/* Filter Pills */}
        <div className="flex items-center gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800 text-[11px]">
          <button
            onClick={() => setFilter('all')}
            className={`px-2.5 py-1 rounded-lg transition font-medium ${
              filter === 'all'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            All
          </button>
          <button
            onClick={() => setFilter('numbered')}
            className={`px-2.5 py-1 rounded-lg transition font-medium ${
              filter === 'numbered'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Chapters
          </button>
          <button
            onClick={() => setFilter('front_matter')}
            className={`px-2.5 py-1 rounded-lg transition font-medium ${
              filter === 'front_matter'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Front Matter
          </button>
        </div>
      </div>

      {/* Search Bar */}
      <div className="relative mb-3">
        <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
        <input
          type="text"
          placeholder="Search chapter titles..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="w-full bg-slate-950/80 border border-slate-800/80 rounded-xl pl-8 pr-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500 transition"
        />
      </div>

      {/* Chapter List Scroll Area */}
      <div className="flex-1 overflow-y-auto space-y-2 pr-1">
        {filteredChapters.length === 0 ? (
          <div className="text-center py-8 text-xs text-slate-500">
            No chapters match your query
          </div>
        ) : (
          filteredChapters.map((chapter) => {
            const isActive = activeChapterId === chapter.id;
            const isCurrentlyPlaying = playingChapterId === chapter.id && isPlaying;

            return (
              <div
                key={chapter.id}
                onClick={() => onSelectChapter(chapter)}
                className={`group relative rounded-2xl p-3 cursor-pointer transition-all border ${
                  isActive
                    ? 'bg-indigo-600/10 border-indigo-500/60 shadow-md shadow-indigo-600/10'
                    : 'bg-slate-900/40 hover:bg-slate-900/90 border-slate-800/80 hover:border-slate-700'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 mb-1">
                      {chapter.is_front_matter ? (
                        <span className="text-[10px] font-semibold text-purple-400 bg-purple-500/10 px-2 py-0.5 rounded-md border border-purple-500/20">
                          Front Matter
                        </span>
                      ) : (
                        <span className="text-[10px] font-semibold text-indigo-400 bg-indigo-500/10 px-2 py-0.5 rounded-md border border-indigo-500/20">
                          Chapter {chapter.chapter_number || ''}
                        </span>
                      )}

                      <span className="text-[10px] text-slate-500 flex items-center gap-1">
                        <Clock className="w-2.5 h-2.5" />
                        ~{getEstimatedMinutes(chapter.word_count)}m
                      </span>
                    </div>

                    <h4
                      className={`text-xs font-semibold truncate ${
                        isActive ? 'text-indigo-200' : 'text-slate-200 group-hover:text-white'
                      }`}
                    >
                      {chapter.title}
                    </h4>

                    <div className="flex items-center gap-3 text-[11px] text-slate-400 mt-1">
                      <span>{chapter.word_count.toLocaleString()} words</span>
                      <span>•</span>
                      <span>
                        p. {chapter.start_page}
                        {chapter.end_page !== chapter.start_page ? `-${chapter.end_page}` : ''}
                      </span>
                    </div>
                  </div>

                  {/* Play Actions */}
                  <div className="flex items-center gap-1 shrink-0 pt-1" onClick={(e) => e.stopPropagation()}>
                    <button
                      onClick={() => onPlayChapter(chapter, 'narrator')}
                      title="Listen with single narrator"
                      className={`p-2 rounded-xl transition ${
                        isCurrentlyPlaying
                          ? 'bg-emerald-500 text-white shadow-md shadow-emerald-500/30'
                          : 'bg-slate-800/80 hover:bg-emerald-600 text-slate-300 hover:text-white'
                      }`}
                    >
                      <Headphones className="w-3.5 h-3.5" />
                    </button>

                    <button
                      onClick={() => onPlayChapter(chapter, 'cinematic')}
                      title="Listen with Full-Cast Multi-Voice Drama"
                      className="p-2 rounded-xl bg-slate-800/80 hover:bg-gradient-to-r hover:from-purple-600 hover:to-pink-600 text-slate-300 hover:text-white transition"
                    >
                      <Theater className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

