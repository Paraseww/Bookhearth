'use client';

import React from 'react';
import { Chapter } from '@/lib/types';
import { ReaderDisplaySettings } from './ReaderDisplayModal';

interface ReaderCanvasProps {
  chapter: Chapter | null;
  settings: ReaderDisplaySettings;
  useCleanScript: boolean;
  onToggleScriptMode: () => void;
}

export const ReaderCanvas: React.FC<ReaderCanvasProps> = ({
  chapter,
  settings,
  useCleanScript,
  onToggleScriptMode,
}) => {
  if (!chapter) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-12 text-center opacity-50">
        <p className="text-sm">Select a chapter from the Table of Contents to begin reading.</p>
      </div>
    );
  }

  const rawContent =
    useCleanScript && chapter.clean_script
      ? chapter.clean_script
      : chapter.text || chapter.preview_text;

  // Split content into readable book paragraphs
  const paragraphs = rawContent
    .split(/\n\s*\n|\r\n\s*\r\n/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0);

  const fontClass = settings.font === 'serif' ? 'font-bookerly' : 'font-reader-sans';

  return (
    <main
      className="flex-1 w-full mx-auto px-6 sm:px-12 py-10 pb-36 transition-all"
      style={{ maxWidth: `${settings.maxWidth || 720}px` }}
    >
      {/* Chapter Title & Header */}
      <div className="text-center mb-10 pb-6 border-b border-black/10 dark:border-white/10">
        <span className="text-[11px] font-bold uppercase tracking-widest opacity-50 block mb-2">
          {chapter.chapter_number ? `Chapter ${chapter.chapter_number}` : 'Section'}
        </span>
        <h1
          className={`text-2xl sm:text-3xl font-bold tracking-tight mb-3 ${fontClass}`}
        >
          {chapter.title}
        </h1>
        <div className="flex items-center justify-center gap-3 text-xs opacity-60">
          <span>
            p. {chapter.start_page}
            {chapter.end_page !== chapter.start_page ? `-${chapter.end_page}` : ''}
          </span>
          <span>•</span>
          <span>{chapter.word_count?.toLocaleString()} words</span>
          {chapter.clean_script && (
            <>
              <span>•</span>
              <button
                onClick={onToggleScriptMode}
                className="underline hover:opacity-100 font-semibold"
                title="Toggle between original text and AI-cleaned speech script"
              >
                {useCleanScript ? 'Speech Script Active' : 'View Script Doctor'}
              </button>
            </>
          )}
        </div>
      </div>

      {/* Book Reading Paragraphs */}
      <article
        className={`space-y-6 ${fontClass}`}
        style={{
          fontSize: `${settings.fontSize}px`,
          lineHeight: settings.lineHeight,
        }}
      >
        {paragraphs.map((para, idx) => (
          <p key={idx} className="text-justify leading-relaxed">
            {para}
          </p>
        ))}
      </article>

      {/* End of Chapter Mark */}
      <div className="text-center mt-16 pt-8 border-t border-black/10 dark:border-white/10 opacity-40">
        <span className="text-xs font-mono uppercase tracking-widest">• • • End of Section • • •</span>
      </div>
    </main>
  );
};

