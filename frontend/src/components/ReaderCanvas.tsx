'use client';

import React from 'react';
import { Chapter } from '@/lib/types';
import { ReaderDisplaySettings } from './ReaderDisplayModal';
import { Sparkles, Clock, BookOpen, Image as ImageIcon } from 'lucide-react';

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
        <BookOpen className="w-8 h-8 mb-3 opacity-40" />
        <p className="text-sm font-medium">Select a chapter from the Table of Contents to begin reading.</p>
      </div>
    );
  }

  // Parse chapter title into a refined book eyebrow and main title
  const parseHeaderInfo = () => {
    const raw = (chapter.title || '').trim();

    // Explicit chapter_number available
    if (chapter.chapter_number) {
      // If title starts with "Chapter X: Something" or "Chapter X - Something", extract the subtitle
      const subMatch = raw.match(/^chapter\s+\d+\s*[:\-–—]\s*(.+)$/i);
      return {
        eyebrow: `CHAPTER ${chapter.chapter_number}`,
        mainTitle: subMatch ? subMatch[1].trim() : raw.replace(/^chapter\s+\d+\s*/i, '').trim() || `Chapter ${chapter.chapter_number}`,
      };
    }

    // Pattern: "Chapter 8: Discovering Our Different Emotional Needs"
    const match = raw.match(/^(chapter\s+\d+|part\s+[ivx\d]+|section\s+\d+)\s*[:\-–—]\s*(.+)$/i);
    if (match) {
      return {
        eyebrow: match[1].toUpperCase(),
        mainTitle: match[2].trim(),
      };
    }

    // Pattern: Just "Chapter 8"
    const simpleChapter = raw.match(/^chapter\s+(\d+)$/i);
    if (simpleChapter) {
      return {
        eyebrow: `CHAPTER ${simpleChapter[1]}`,
        mainTitle: `Chapter ${simpleChapter[1]}`,
      };
    }

    // Non-numbered standard sections (e.g. Introduction, Acknowledgments)
    const stdMatch = raw.match(/^(introduction|prologue|epilogue|preface|foreword|acknowledgments|acknowledgements|dedication|conclusion|afterword|about the author)/i);
    if (stdMatch) {
      return {
        eyebrow: stdMatch[1].toUpperCase(),
        mainTitle: raw,
      };
    }

    // Fallback: Use index
    return {
      eyebrow: `CHAPTER ${chapter.index || 1}`,
      mainTitle: raw,
    };
  };

  const { eyebrow, mainTitle } = parseHeaderInfo();

  const rawContent =
    useCleanScript && chapter.clean_script
      ? chapter.clean_script
      : chapter.text || chapter.preview_text || '';

  // Split content into clean paragraphs
  const allParagraphs = rawContent
    .split(/\n\s*\n|\r\n\s*\r\n/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0);

  // Deduplicate redundant chapter number / title at the beginning of the body text
  const cleanParagraphs: string[] = [];
  let isLeadingTitle = true;

  for (const para of allParagraphs) {
    if (isLeadingTitle) {
      const lower = para.toLowerCase().trim();
      const titleLower = chapter.title.toLowerCase().trim();
      const mainLower = mainTitle.toLowerCase().trim();
      const eyebrowLower = eyebrow.toLowerCase().trim();

      if (
        lower === titleLower ||
        lower === mainLower ||
        lower === eyebrowLower ||
        lower === `chapter ${chapter.chapter_number || chapter.index}` ||
        lower.match(/^chapter\s+\d+$/i) ||
        lower.match(/^chapter\s+\d+\s*[:\-–—]\s*/i)
      ) {
        continue; // Skip duplicate title lines at start of text
      }
      isLeadingTitle = false;
    }
    cleanParagraphs.push(para);
  }

  // Detect subheadings in text (e.g. "THE TWELVE KINDS OF LOVE", "Understanding Your Primary Needs")
  const isSubheading = (para: string): boolean => {
    const trimmed = para.trim();
    if (trimmed.length < 3 || trimmed.length > 70) return false;
    // Punctuation check
    if (trimmed.endsWith('.') || trimmed.endsWith(',') || trimmed.endsWith(';') || trimmed.endsWith(':')) {
      return false;
    }
    // All Uppercase Heading (e.g. "THE TWELVE KINDS OF LOVE")
    const letters = trimmed.replace(/[^a-zA-Z]/g, '');
    if (letters.length >= 4 && letters === letters.toUpperCase()) {
      return true;
    }
    // Title Case Heading (short, capitalized words, no dialogue)
    if (
      trimmed.length < 55 &&
      !trimmed.startsWith('"') &&
      !trimmed.startsWith("'") &&
      !trimmed.match(/^\d+\./)
    ) {
      const words = trimmed.split(/\s+/);
      if (words.length >= 2 && words.length <= 7) {
        const capitalized = words.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
        if (capitalized.length >= words.length * 0.7) {
          return true;
        }
      }
    }
    return false;
  };

  const fontClass = settings.font === 'serif' ? 'font-bookerly' : 'font-reader-sans';
  const estMinutes = Math.max(1, Math.round((chapter.word_count || 1) / 150));

  const isDark = settings.theme === 'dark';
  const isSepia = settings.theme === 'sepia';

  const accentColor = isDark
    ? 'text-amber-400'
    : isSepia
    ? 'text-amber-800'
    : 'text-amber-700';

  const dividerBorder = isDark
    ? 'border-[#282D37]'
    : isSepia
    ? 'border-[#DECFA8]'
    : 'border-[#E5D8C3]';

  const subheadingColor = isDark
    ? 'text-amber-300/90 border-[#282D37]'
    : isSepia
    ? 'text-[#4A3820] border-[#DECFA8]'
    : 'text-[#2C241B] border-[#E5D8C3]';

  const paragraphSpacing =
    settings.lineHeight <= 1.5
      ? 'space-y-4'
      : settings.lineHeight >= 2.0
      ? 'space-y-8'
      : 'space-y-6';

  return (
    <main
      className="flex-1 w-full mx-auto px-6 sm:px-12 py-10 pb-36 transition-all"
      style={{ maxWidth: `${settings.maxWidth || 720}px` }}
    >
      {/* Editorial Chapter Header */}
      <header className={`text-center mb-12 pb-8 border-b ${dividerBorder}`}>
        {/* Eyebrow badge (e.g. CHAPTER 8) */}
        <div className="flex items-center justify-center gap-2 mb-3">
          <span className="h-[1px] w-6 bg-current opacity-20"></span>
          <span className={`text-[11px] font-reader-sans font-bold tracking-[0.25em] uppercase ${accentColor}`}>
            {eyebrow}
          </span>
          <span className="h-[1px] w-6 bg-current opacity-20"></span>
        </div>

        {/* Main Chapter Title */}
        <h1
          className={`text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight mb-4 leading-snug ${fontClass}`}
        >
          {mainTitle}
        </h1>

        {/* Minimal Editorial Metadata Bar (Divided by | with sleek proportional font) */}
        <div className={`flex flex-wrap items-center justify-center gap-x-3 gap-y-1.5 text-xs sm:text-[13px] font-reader-sans ${
          isDark ? 'text-slate-400' : isSepia ? 'text-[#7A6A55]' : 'text-[#786E65]'
        }`}>
          <span>
            Page {chapter.start_page}{chapter.end_page !== chapter.start_page ? `–${chapter.end_page}` : ''}
          </span>
          <span className="opacity-30 select-none">|</span>
          <span>
            {chapter.word_count?.toLocaleString()} words
          </span>
          <span className="opacity-30 select-none">|</span>
          <span className="inline-flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 opacity-60" />
            <span>~{estMinutes} min listen</span>
          </span>

          {/* Script Doctor Toggle (Minimal inline indicator) */}
          {chapter.clean_script && (
            <>
              <span className="opacity-30 select-none">|</span>
              <button
                onClick={onToggleScriptMode}
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium transition ${
                  useCleanScript
                    ? 'bg-amber-500/15 text-amber-500 font-semibold'
                    : 'opacity-70 hover:opacity-100 hover:text-amber-500'
                }`}
                title="Toggle between original text and AI-cleaned speech script"
              >
                <Sparkles className="w-3 h-3 text-amber-500" />
                <span>{useCleanScript ? 'Speech Script Active' : 'Clean Script Available'}</span>
              </button>
            </>
          )}
        </div>
      </header>

      {/* Book Reading Paragraphs */}
      <article
        className={`${paragraphSpacing} ${fontClass}`}
        style={{
          fontSize: `${settings.fontSize}px`,
          lineHeight: settings.lineHeight,
        }}
      >
        {cleanParagraphs.map((para, idx) => {
          if (isSubheading(para)) {
            return (
              <h2
                key={idx}
                className={`pt-8 pb-2 text-lg sm:text-xl font-bold tracking-tight border-b ${subheadingColor} ${fontClass}`}
              >
                {para}
              </h2>
            );
          }

          // Editorial visual caption card (e.g. [Figure 1: Emotional waves], [Illustration: ...])
          if (
            para.startsWith('[') &&
            para.endsWith(']') &&
            /^(Figure|Illustration|Photo|Chart|Diagram|Table)/i.test(para.slice(1, -1).trim())
          ) {
            return (
              <figure
                key={idx}
                className={`my-6 px-4 py-3 rounded-lg border flex items-start gap-3 ${
                  isDark
                    ? 'bg-[#181B22]/70 border-[#282D37] text-slate-300'
                    : isSepia
                    ? 'bg-[#EAE0C7]/80 border-[#DECFA9] text-[#4A3B29]'
                    : 'bg-[#EDE4D3]/80 border-[#DFD3BE] text-[#4E4437]'
                }`}
              >
                <ImageIcon className="w-4 h-4 mt-0.5 opacity-60 flex-shrink-0" />
                <figcaption className="text-xs sm:text-sm italic font-serif leading-snug">
                  {para.slice(1, -1)}
                </figcaption>
              </figure>
            );
          }

          // Render extracted illustrations if present at first natural break
          const showExtractedImages =
            chapter.images &&
            chapter.images.length > 0 &&
            idx === Math.min(1, cleanParagraphs.length - 1);

          // First paragraph classic editorial drop-cap accent
          const isFirstPara = idx === 0;

          return (
            <React.Fragment key={idx}>
              <p
                style={{ lineHeight: settings.lineHeight }}
                className={`text-left sm:text-justify hyphens-auto ${
                  isFirstPara
                    ? `first-letter:text-3xl sm:first-letter:text-4xl first-letter:font-bold first-letter:float-left first-letter:mr-2.5 first-letter:leading-none first-letter:${accentColor}`
                    : ''
                }`}
              >
                {para}
              </p>

              {showExtractedImages && (
                <div className="my-8 space-y-4">
                  {chapter.images!.map((imgUrl, imgIdx) => (
                    <figure
                      key={imgIdx}
                      className={`rounded-xl overflow-hidden border p-3 text-center ${
                        isDark
                          ? 'bg-[#15181F] border-[#282D37]'
                          : isSepia
                          ? 'bg-[#EDE4CE] border-[#DECFA9]'
                          : 'bg-[#EFE7D8] border-[#DFD3BE]'
                      }`}
                    >
                      <img
                        src={imgUrl}
                        alt={`Chapter visual ${imgIdx + 1}`}
                        className="max-h-[380px] w-auto mx-auto object-contain rounded-lg shadow-sm"
                        loading="lazy"
                      />
                      <figcaption className="mt-2 text-xs opacity-60 font-mono tracking-wide">
                        Illustration {imgIdx + 1}
                      </figcaption>
                    </figure>
                  ))}
                </div>
              )}
            </React.Fragment>
          );
        })}
      </article>

      {/* Elegant Editorial Book End Mark */}
      <footer className={`text-center mt-20 pt-10 border-t ${dividerBorder} opacity-60`}>
        <div className={`flex items-center justify-center gap-2 mb-2 text-xs ${accentColor}`}>
          <span>❖</span>
          <span>❖</span>
          <span>❖</span>
        </div>
        <span className="text-[11px] font-reader-sans font-medium uppercase tracking-[0.2em]">
          End of {eyebrow}
        </span>
      </footer>
    </main>
  );
};
