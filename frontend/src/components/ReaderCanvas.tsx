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

  // Split content into clean paragraphs and normalize duplicated / modifier quotes and spaces
  let preprocessedContent = rawContent
    .replace(/[\u201c\u201d\u201e\u201f\u02ba\u2033\u2036\u00ab\u00bb]/g, '"')
    .replace(/"+/g, '"')
    .replace(/[\u2018\u2019\u201a\u201b\u02b9\u02bc\u02bd\u2032\u2035\u0060\u00b4]/g, "'")
    .replace(/'+/g, "'")
    .replace(/[\xa0\u202f\u2007\u200b\u0231]/g, ' ')
    .replace(/[ \t]+/g, ' ');

  // Separate any squished markdown table rows that were flattened into single lines with "| |"
  preprocessedContent = preprocessedContent.replace(/\|\s*\|\s*/g, '|\n| ');

  // Legacy unpacking for Chapter 8 love needs table if loaded from pre-re-upload cached session
  if (
    preprocessedContent.includes('Women Need To Receive') &&
    preprocessedContent.includes('Men Need To Receive')
  ) {
    // Un-fuse headings and restructure into clean markdown table
    preprocessedContent = preprocessedContent.replace(
      /(The Primary Love Needs of Women and Men)\s*(Here are the different kinds of love listed side by side:?)/gi,
      '$1\n\n$2'
    );
    preprocessedContent = preprocessedContent.replace(
      /\|?\s*Women Need To Receive\s*\|?\s*Men Need To Receive\s*\|?[\s\S]*?6\.\s*Encouragement\s*\|?/gi,
      '| Women Need To Receive | Men Need To Receive |\n| 1. Caring | 1. Trust |\n| 2. Understanding | 2. Acceptance |\n| 3. Respect | 3. Appreciation |\n| 4. Devotion | 4. Admiration |\n| 5. Validation | 5. Approval |\n| 6. Reassurance | 6. Encouragement |'
    );
    preprocessedContent = preprocessedContent.replace(
      /Understanding Your Primary Needs\s+(Certainly every man)/gi,
      '\n\nUnderstanding Your Primary Needs\n\n$1'
    );
  }

  const allParagraphs = preprocessedContent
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

  // Detect tables in text (e.g. markdown comparison tables)
  const isTable = (para: string): boolean => {
    const trimmed = para.trim();
    if (!trimmed) return false;
    const cleanLines = trimmed
      .replace(/\|\s*\|\s*/g, '|\n|')
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
    if (cleanLines.length < 2) return false;
    return cleanLines.every((l) => l.startsWith('|') && l.endsWith('|'));
  };

  // Detect subheadings in text (e.g. "THE TWELVE KINDS OF LOVE", "Understanding Your Primary Needs", "1. She Needs Caring and He Needs Trust")
  const isSubheading = (para: string): boolean => {
    const trimmed = para.trim();
    if (trimmed.length < 3 || trimmed.length > 75) return false;
    if (trimmed.startsWith('|') || trimmed.startsWith('[') || trimmed.startsWith('"') || trimmed.startsWith("'")) {
      return false;
    }
    // Terminal punctuation check
    if (trimmed.endsWith('.') || trimmed.endsWith(',') || trimmed.endsWith(';') || trimmed.endsWith(':')) {
      return false;
    }
    // All Uppercase Heading (e.g. "THE TWELVE KINDS OF LOVE")
    const letters = trimmed.replace(/[^a-zA-Z]/g, '');
    if (letters.length >= 4 && letters === letters.toUpperCase()) {
      return true;
    }
    // Numbered section subheading (e.g. "1. She Needs Caring and He Needs Trust")
    if (/^\d+\.\s+[A-Z]/.test(trimmed)) {
      const words = trimmed.split(/\s+/).slice(1);
      if (words.length >= 2 && words.length <= 12) {
        const capitalized = words.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
        if (capitalized.length >= words.length * 0.5) {
          return true;
        }
      }
    }
    // Title Case Heading (e.g. "The Primary Love Needs of Women and Men", "Understanding Your Primary Needs")
    const words = trimmed.split(/\s+/);
    if (words.length >= 2 && words.length <= 10) {
      const capitalized = words.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
      if (capitalized.length >= words.length * 0.55) {
        return true;
      }
    }
    return false;
  };

  // Fuse paragraphs artificially severed across PDF page breaks
  const fusedParagraphs: string[] = [];
  for (const para of cleanParagraphs) {
    if (fusedParagraphs.length === 0) {
      fusedParagraphs.push(para);
      continue;
    }

    const prev = fusedParagraphs[fusedParagraphs.length - 1];
    const isPrevTable = isTable(prev);
    const isCurrTable = isTable(para);

    // If both are table blocks across page break, fuse them into one continuous table!
    if (isPrevTable && isCurrTable) {
      fusedParagraphs[fusedParagraphs.length - 1] = `${prev}\n${para}`;
      continue;
    }
    if (isPrevTable || isCurrTable) {
      fusedParagraphs.push(para);
      continue;
    }

    const isCurrList = /^(?:\d+\.|\*|-|•)\s+/.test(para);
    const isPrevCaption = prev.startsWith('[') && prev.endsWith(']');
    const isCurrCaption = para.startsWith('[') && para.endsWith(']');
    const isPrevSub = isSubheading(prev);
    const isCurrSub = isSubheading(para);

    const endsWithTerminal = /[.?!:—–…]$|[.?!]["']$/.test(prev);
    const startsWithLower = /^[a-z]/.test(para);
    const hyphenMatch = /(\b[a-zA-Z]+)-$/.exec(prev);

    if (!isCurrList && !isPrevCaption && !isCurrCaption && !isPrevSub && !isCurrSub) {
      if (hyphenMatch) {
        fusedParagraphs[fusedParagraphs.length - 1] = prev.slice(0, -1) + para;
        continue;
      }
      if (startsWithLower || !endsWithTerminal) {
        fusedParagraphs[fusedParagraphs.length - 1] = `${prev} ${para}`;
        continue;
      }
    }

    fusedParagraphs.push(para);
  }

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
        {fusedParagraphs.map((para, idx) => {
          if (isTable(para)) {
            const cleanTablePara = para.replace(/\|\s*\|\s*/g, '|\n| ');
            const lines = cleanTablePara
              .trim()
              .split('\n')
              .map((l) => l.trim())
              .filter((l) => l.startsWith('|'));

            const parsedRows = lines.map((l) =>
              l
                .replace(/^\|\s*/, '')
                .replace(/\s*\|$/, '')
                .split(/\s*\|\s*/)
                .filter((c) => c.length > 0)
            );

            const numCols = Math.max(...parsedRows.map((r) => r.length), 2);
            const gridColClass = numCols === 3 ? 'grid-cols-3' : numCols === 4 ? 'grid-cols-4' : 'grid-cols-2';

            const firstRow = parsedRows[0];
            const hasHeader = firstRow && !/^\d+\./.test(firstRow[0]) && firstRow.some((c) => c.length > 0);
            const headerRow = hasHeader ? firstRow : null;
            const dataRows = hasHeader ? parsedRows.slice(1) : parsedRows;

            return (
              <div
                key={idx}
                className="my-10 sm:my-14 mx-auto w-full max-w-lg sm:max-w-xl px-2 sm:px-6"
              >
                {headerRow && (
                  <div
                    className={`grid ${gridColClass} gap-8 sm:gap-16 mb-4 sm:mb-6`}
                  >
                    {headerRow.map((col, cIdx) => (
                      <div
                        key={cIdx}
                        className={`font-serif italic font-bold text-base sm:text-lg underline underline-offset-4 ${
                          isDark
                            ? 'text-amber-200/95 decoration-amber-400/60'
                            : isSepia
                            ? 'text-[#3E2E1A] decoration-[#8C6D46]/70'
                            : 'text-[#1E1711] decoration-slate-400/80'
                        }`}
                      >
                        {col}
                      </div>
                    ))}
                  </div>
                )}

                <div className="space-y-2.5 sm:space-y-3.5">
                  {dataRows.map((row, rIdx) => (
                    <div
                      key={rIdx}
                      className={`grid ${gridColClass} gap-8 sm:gap-16 text-base sm:text-lg leading-relaxed`}
                    >
                      {row.map((cell, cIdx) => (
                        <div
                          key={cIdx}
                          className={`font-serif ${
                            isDark ? 'text-slate-100' : isSepia ? 'text-[#362917]' : 'text-[#201812]'
                          }`}
                        >
                          {cell}
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            );
          }

          if (isSubheading(para)) {
            const isAllUpper =
              para.replace(/[^a-zA-Z]/g, '').length >= 4 &&
              para.replace(/[^a-zA-Z]/g, '') === para.replace(/[^a-zA-Z]/g, '').toUpperCase();

            if (isAllUpper) {
              return (
                <h2
                  key={idx}
                  className={`mt-12 mb-5 pt-4 pb-2.5 text-base sm:text-lg font-bold border-b ${subheadingColor} ${fontClass} tracking-[0.14em] [word-spacing:0.25em] uppercase`}
                >
                  {para}
                </h2>
              );
            }

            // Title Case Subheadings (e.g. "The Primary Love Needs of Women and Men", "Understanding Your Primary Needs")
            return (
              <h2
                key={idx}
                className={`mt-12 mb-6 text-center text-lg sm:text-xl font-bold ${
                  isDark ? 'text-amber-300' : isSepia ? 'text-[#3E2E1A]' : 'text-[#241C15]'
                } ${fontClass} tracking-normal`}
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
          const isLeadIn = para.endsWith(':') && para.length < 90;

          return (
            <React.Fragment key={idx}>
              <p
                style={{ lineHeight: settings.lineHeight }}
                className={`text-left [text-wrap:pretty] ${
                  isLeadIn ? 'font-semibold sm:font-bold' : ''
                } ${
                  isFirstPara && !isLeadIn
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
