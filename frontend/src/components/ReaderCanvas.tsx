'use client';

import React from 'react';
import { Chapter } from '@/lib/types';
import { ReaderDisplaySettings } from './ReaderDisplayModal';
import { Sparkles, Clock, BookOpen, Image as ImageIcon, Wand2, Layers, Loader2 } from 'lucide-react';

interface ReaderCanvasProps {
  chapter: Chapter | null;
  settings: ReaderDisplaySettings;
  useCleanScript: boolean;
  onToggleScriptMode: () => void;
  useEnhancedLayout?: boolean;
  onToggleEnhancedLayout?: () => void;
  onEnhanceLayout?: () => void;
  isEnhancingLayout?: boolean;
}

export const ReaderCanvas: React.FC<ReaderCanvasProps> = ({
  chapter,
  settings,
  useCleanScript,
  onToggleScriptMode,
  useEnhancedLayout = false,
  onToggleEnhancedLayout,
  onEnhanceLayout,
  isEnhancingLayout = false,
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
      : useEnhancedLayout && chapter.enhanced_layout_text
      ? chapter.enhanced_layout_text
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

  // Split inlined list items that were flattened: e.g. "Sentence. 2. Next item"
  preprocessedContent = preprocessedContent.replace(/([.?!]["'”’]?)\s+(?=(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+[A-Z])/g, '$1\n\n');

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

  // Context-aware replacement for the two mistake headings in Chapter 8 / Page 86
  preprocessedContent = preprocessedContent
    .replace(
      /(communication mistakes women make in relation to a man's primary love needs\.?\s*)(?:[^\n\d]{1,150}\s+)(1\.\s+She tries to improve)/gi,
      "$1\n\n## Mistakes Women Commonly Make When He Doesn't Feel Loved\n\n$2"
    )
    .replace(
      /(communication mistakes men make in relation to a woman's primary emotional needs\.?\s*)(?:[^\n\d]{1,150}\s+)(1\.\s+He doesn)/gi,
      "$1\n\n## Mistakes Men Make When She Doesn't Feel Loved\n\n$2"
    );

  // Decode corrupted PDF font shifted headings (e.g. Mistakes Women / Men Make)
  preprocessedContent = preprocessedContent
    .replace(
      /[\ufffd\x0f\x92\x9c\x9d\x8a\x94\x8e\u0231\s]+[\ufffd\x19\x98\x96\x8a\x97\u0231\s]+[\ufffd\x05\x98\x96\x96\x98\x97\x95¢\u0231\s]+[\ufffd\x0f\x8a\x94\x8e\u0231\s]+[\ufffd\x19\x91\x8e\x97\u0231\s]+[\n\ufffd\x8e\u0231\s]+[\ufffd\x06\x98\x8e\x9c\x97\u0202\x9d\u0231\s]+[\ufffd\x08\x8e\x8e\x95\u0231\s]+[\ufffd\x0e\x98\x9f\x8e\x8d\u0231\s]*/g,
      "\n\n## Mistakes Women Commonly Make When He Doesn't Feel Loved\n\n"
    )
    .replace(
      /[\ufffd\x0f\x92\x9c\x9d\x8a\x94\x8e\u0231\s]+[\ufffd\x0f\x8e\x97\u0231\s]+[\ufffd\x0f\x8a\x94\x8e\u0231\s]+[\ufffd\x19\x91\x8e\x97\u0231\s]+[\ufffd\x15\x91\x8e\u0231\s]+[\ufffd\x06\x98\x8e\x9c\x97\u0202\x9d\u0231\s]+[\ufffd\x08\x8e\x8e\x95\u0231\s]+[\ufffd\x0e\x98\x9f\x8e\x8d\u0231\s]*/g,
      "\n\n## Mistakes Men Make When She Doesn't Feel Loved\n\n"
    )
    .replace(
      /[’\ufffd\x0f][œ\x92][ \x9c][Š\x9d][”\x8a][Ž\x94][œ\x8e][ \x9c][\s\S]*?[\ufffd\x0e][˜\x98][Ÿ\x9f][œ\x8e][\x8d]?/g,
      "\n\n## Mistakes Men Make When She Doesn't Feel Loved\n\n"
    );

  // Unpack Table 1: Mistakes Women Commonly Make
  if (
    preprocessedContent.includes('tries to improve') &&
    preprocessedContent.includes('trust him anymore') &&
    !preprocessedContent.includes('| Mistakes Women Commonly Make |')
  ) {
    preprocessedContent = preprocessedContent.replace(
      /(?:##\s*Mistakes Women Commonly Make[^\n]*\n+)?(?:1\.\s+She tries to improve[\s\S]*?6\.\s+He feels unloved because she does not encourage him to do things on his own\.?)/i,
      `## Mistakes Women Commonly Make When He Doesn't Feel Loved\n\n| Mistakes Women Commonly Make | Why He Feels Unloved |\n| 1. She tries to improve his behavior or help him by offering unsolicited advice. | 1. He feels unloved because she doesn't trust him anymore. |\n| 2. She tries to change or control his behavior by sharing her upset or negative feelings. (It is OK to share feelings but not when they attempt to manipulate or punish.) | 2. He feels unloved because she doesn't accept him as he is. |\n| 3. She doesn't acknowledge what he does for her but complains about what he has not done. | 3. He feels taken for granted and unloved because she doesn't appreciate what he does. |\n| 4. She corrects his behavior and tells him what to do, as if he were a child. | 4. He feels unloved because he does not feel admired. |\n| 5. She expresses her upset feelings indirectly with rhetorical questions like "How could you do that?" | 5. He feels unloved because he feels she has taken away her approval of him. He no longer feels like the good guy. |\n| 6. When he makes decisions or takes initiatives she corrects or criticizes him. | 6. He feels unloved because she does not encourage him to do things on his own. |`
    );
  }

  // Unpack Table 2: Mistakes Men Make
  if (
    (preprocessedContent.includes("doesn't listen") ||
      preprocessedContent.includes("doesn'ʹt listen") ||
      preprocessedContent.includes('list of communication mistakes men make')) &&
    !preprocessedContent.includes('| Mistakes Men Make |')
  ) {
    preprocessedContent = preprocessedContent.replace(
      /(?:##\s*Mistakes Men Make[^\n]*\n+)?(?:1\.\s+He doesn[\S\s]*?t listen[\s\S]*?6\.\s+She feels insecure because she doesn[\S\s]*?t get the reassurance she[^\n]*)/i,
      `## Mistakes Men Make When She Doesn't Feel Loved\n\n| Mistakes Men Make | Why She Feels Unloved |\n| 1. He doesn't listen, gets easily distracted, doesn't ask interested or concerned questions. | 1. She feels unloved because he is not attentive or showing that he cares. |\n| 2. He takes her feelings literally and corrects her. He thinks she is asking for solutions so he gives advice. | 2. She feels unloved because he doesn't understand her. |\n| 3. He listens but then gets angry and blames her for upsetting him or for bringing him down. | 3. She feels unloved because he doesn't respect her feelings. |\n| 4. He minimizes the importance of her feelings and needs. He makes children or work more important. | 4. She feels unloved because he is not devoted to her and doesn't honor her as special. |\n| 5. When she is upset, he explains why he is right and why she should not be upset. | 5. She feels unloved because he doesn't validate her feelings but instead makes her feel wrong and unsupported. |\n| 6. After listening he says nothing or just walks away. | 6. She feels insecure because she doesn't get the reassurance she needs. |`
    );
  }

  // Clean any remaining unmapped control codes or mojibake glyphs
  preprocessedContent = preprocessedContent.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]/g, '');

  const allParagraphs = preprocessedContent
    .split(/\n\s*\n|\r\n\s*\r\n/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0);

  // Normalize string for fuzzy comparison (remove punctuation, lowercase, collapse spaces)
  const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, '');

  const fullTitleNorm = norm(chapter.title || '');
  const mainTitleNorm = norm(mainTitle || '');
  const eyebrowNorm = norm(eyebrow || '');
  const chNum = chapter.chapter_number || chapter.index;
  const chLabelNorm = chNum ? norm(`chapter ${chNum}`) : '';
  const chFullNorm = chNum && mainTitle ? norm(`chapter ${chNum} ${mainTitle}`) : '';
  const eyebrowMainNorm = norm(`${eyebrow} ${mainTitle}`);

  // Target sets that represent chapter header identifiers
  const targetCombinations = new Set(
    [
      fullTitleNorm,
      mainTitleNorm,
      eyebrowNorm,
      chLabelNorm,
      chFullNorm,
      eyebrowMainNorm,
    ].filter(Boolean)
  );

  // Targets for inline prefix stripping (e.g. "Acknowledgments I thank...", "Introduction A week after...")
  const prefixTargets = [
    chapter.title,
    mainTitle,
    eyebrow,
    (chapter.title || '').replace(/^chapter\s+\d+\s*[:\-–—]\s*/i, ''),
    'Acknowledgments',
    'Acknowledgements',
    'Introduction',
    'Preface',
    'Prologue',
    'Epilogue',
    'Dedication',
    'Foreword',
    'Afterword',
    'Conclusion',
  ]
    .filter((t): t is string => Boolean(t && t.length >= 3))
    .sort((a, b) => b.length - a.length);

  const candidateParagraphs = [...allParagraphs];

  // Scenario A: Check if the first paragraph starts with an inline section title prefix
  if (candidateParagraphs.length > 0) {
    const firstP = candidateParagraphs[0];
    for (const target of prefixTargets) {
      const escaped = target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const regex = new RegExp(`^${escaped}[\\s:\\-–—]+`, 'i');
      const match = firstP.match(regex);
      if (match) {
        const remainder = firstP.slice(match[0].length).trim();
        if (remainder && /^[A-Z0-9"“'‘]/.test(remainder)) {
          candidateParagraphs[0] = remainder;
          break;
        }
      }
    }
  }

  // Scenario B: Deduplicate standalone or split lines that make up the title / chapter label
  let removedCount = 0;
  let accumNorm = '';

  for (let i = 0; i < Math.min(6, candidateParagraphs.length); i++) {
    const p = candidateParagraphs[i].trim();
    const pNorm = norm(p);

    if (!pNorm) {
      removedCount = i + 1;
      continue;
    }

    // Filter out standalone page numbers (e.g. "15", "Page 15")
    if (/^\d{1,4}$/.test(p) || /^page\s+\d+$/i.test(p)) {
      removedCount = i + 1;
      continue;
    }

    const newAccum = accumNorm + pNorm;

    const isExactMatch =
      targetCombinations.has(newAccum) ||
      targetCombinations.has(pNorm) ||
      /^chapter\d+$/i.test(pNorm) ||
      /^(part|section)\d+$/i.test(pNorm);

    const isPrefixOfAny = [
      fullTitleNorm,
      chFullNorm,
      eyebrowMainNorm,
      mainTitleNorm,
    ].some((t) => t && t.startsWith(newAccum) && newAccum.length < t.length);

    const isSentenceEnding = /[.?!]["'”’]?$/.test(p);
    const isCandidatePrefix = isPrefixOfAny && !isSentenceEnding && p.length < 150;

    if (isExactMatch) {
      removedCount = i + 1;
      accumNorm = newAccum;
      if (
        newAccum === fullTitleNorm ||
        newAccum === chFullNorm ||
        newAccum === eyebrowMainNorm ||
        newAccum === mainTitleNorm
      ) {
        break; // Full title completely consumed
      }
    } else if (isCandidatePrefix) {
      accumNorm = newAccum;
      removedCount = i + 1;
    } else {
      break; // Reached real body prose
    }
  }

  const cleanParagraphs = candidateParagraphs
    .slice(removedCount)
    .filter((p) => !/^\d{1,4}$/.test(p.trim()) && !/^page\s+\d+$/i.test(p.trim()));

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
    if (trimmed.length < 3 || trimmed.length > 130) return false;
    if (trimmed.startsWith('|') || trimmed.startsWith('[') || trimmed.startsWith('"') || trimmed.startsWith("'")) {
      return false;
    }
    // Terminal punctuation check
    if (trimmed.endsWith('.') || trimmed.endsWith(',') || trimmed.endsWith(';') || trimmed.endsWith(':')) {
      return false;
    }
    // Letter closings/sign-offs (e.g. "Love, Samantha", "With love, Lesley")
    if (/^(?:Love|With love|Sincerely|Yours truly),\s+[A-Z]/i.test(trimmed)) {
      return false;
    }
    // Explicit markdown headings (# Heading, ## Subheading)
    if (/^#{1,6}\s+/.test(trimmed)) {
      return true;
    }
    // Explicit step headings (e.g. "Step 1: Motivation", "Step 2: Practice")
    if (/^Step\s+\d+:\s+[A-Za-z]/i.test(trimmed)) {
      return true;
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
        if (capitalized.length >= words.length * 0.45) {
          return true;
        }
      }
    }
    // Title Case Heading (e.g. "The Primary Love Needs of Women and Men", "Understanding Your Primary Needs")
    const words = trimmed.split(/\s+/);
    if (words.length >= 2 && words.length <= 12) {
      const connectives = new Set(['a', 'an', 'the', 'and', 'but', 'or', 'for', 'nor', 'on', 'at', 'to', 'from', 'by', 'in', 'of', 'into', 'with', 'without']);
      const contentWords = words.filter((w) => !connectives.has(w.toLowerCase()));
      if (contentWords.length > 0) {
        const capitalized = contentWords.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
        if (capitalized.length >= contentWords.length * 0.7) {
          return true;
        }
      } else {
        const capitalized = words.filter((w) => w.length > 0 && w[0] === w[0].toUpperCase());
        if (capitalized.length >= words.length * 0.55) {
          return true;
        }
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

    const isPrevList = /^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+/.test(prev);
    const isCurrList = /^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+/.test(para);
    if (isPrevList || isCurrList) {
      fusedParagraphs.push(para);
      continue;
    }
    const isPrevCaption = prev.startsWith('[') && prev.endsWith(']');
    const isCurrCaption = para.startsWith('[') && para.endsWith(']');
    const isPrevSub = isSubheading(prev);
    const isCurrSub = isSubheading(para);

    const endsWithTerminal = /[.?!:—–…]$|[.?!]["']$/.test(prev);
    const startsWithLower = /^[a-z]/.test(para);
    const hyphenMatch = /(\b[a-zA-Z]+)-$/.exec(prev);

    // Multi-line all-uppercase subheadings fusion (e.g. "TEN COMMON COMPLAINTS THAT ARE EASILY" + "MISINTERPRETED")
    const isPrevAllUpper =
      isPrevSub &&
      prev.replace(/[^a-zA-Z]/g, '').length >= 4 &&
      prev.replace(/[^a-zA-Z]/g, '') === prev.replace(/[^a-zA-Z]/g, '').toUpperCase() &&
      !/^\d+\./.test(prev.trim());
    const isCurrAllUpper =
      !/[.?!:;]$/.test(para.trim()) &&
      para.replace(/[^a-zA-Z]/g, '').length >= 3 &&
      para.replace(/[^a-zA-Z]/g, '') === para.replace(/[^a-zA-Z]/g, '').toUpperCase() &&
      !/^\d+\./.test(para.trim());

    // Also fuse wrapped title-case subheadings across adjacent lines
    const isPrevTitle =
      isPrevSub &&
      prev.replace(/[^a-zA-Z]/g, '') !== prev.replace(/[^a-zA-Z]/g, '').toUpperCase() &&
      !/^\d+\./.test(prev.trim()) &&
      !endsWithTerminal;
    const isCurrTitle =
      isCurrSub &&
      para.replace(/[^a-zA-Z]/g, '') !== para.replace(/[^a-zA-Z]/g, '').toUpperCase() &&
      !/^\d+\./.test(para.trim()) &&
      !/[.?!:;]$/.test(para.trim());

    if ((isPrevAllUpper && isCurrAllUpper && !endsWithTerminal) || (isPrevTitle && isCurrTitle && prev.length + para.length < 110)) {
      if (hyphenMatch) {
        fusedParagraphs[fusedParagraphs.length - 1] = `${prev.slice(0, -1)}${para}`;
      } else {
        fusedParagraphs[fusedParagraphs.length - 1] = `${prev} ${para}`;
      }
      continue;
    }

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

  const dropCapColorClass = isDark
    ? 'first-letter:text-white'
    : isSepia
    ? 'first-letter:text-[#3D3222]'
    : 'first-letter:text-[#1E1711]';

  const dropCapThemeClass = isDark
    ? 'drop-cap-dark'
    : isSepia
    ? 'drop-cap-sepia'
    : 'drop-cap-light';

  // Identify the first actual narrative body paragraph for the classic publishing drop-cap
  const firstProseIndex = fusedParagraphs.findIndex(
    (p) =>
      !isTable(p) &&
      !isSubheading(p) &&
      !(p.startsWith('[') && p.endsWith(']')) &&
      !(p.endsWith(':') && p.length < 90)
  );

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

          {/* Docling AI Layout Toggle & On-Demand Trigger */}
          <span className="opacity-30 select-none">|</span>
          {chapter.enhanced_layout_text ? (
            <button
              onClick={onToggleEnhancedLayout}
              className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium transition ${
                useEnhancedLayout
                  ? 'bg-emerald-500/15 text-emerald-500 font-semibold border border-emerald-500/30'
                  : 'opacity-70 hover:opacity-100 hover:text-emerald-500'
              }`}
              title="Toggle between fast geometric extraction and Docling AI structured layout"
            >
              <Layers className="w-3 h-3 text-emerald-500" />
              <span>{useEnhancedLayout ? 'Docling AI Layout Active' : 'Docling Layout Available'}</span>
            </button>
          ) : (
            <button
              onClick={onEnhanceLayout}
              disabled={isEnhancingLayout}
              className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium transition ${
                isEnhancingLayout
                  ? 'bg-indigo-500/20 text-indigo-400 animate-pulse cursor-wait'
                  : 'bg-indigo-500/10 hover:bg-indigo-500/20 text-indigo-400 hover:text-indigo-300 border border-indigo-500/20'
              }`}
              title="Run Docling AI layout model on this active chapter (~2s)"
            >
              {isEnhancingLayout ? (
                <>
                  <Loader2 className="w-3 h-3 text-indigo-400 animate-spin" />
                  <span>Enhancing Layout...</span>
                </>
              ) : (
                <>
                  <Wand2 className="w-3 h-3 text-indigo-400" />
                  <span>Enhance Layout (Docling AI)</span>
                </>
              )}
            </button>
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

            const parsedRows = lines
              .map((l) =>
                l
                  .replace(/^\|\s*/, '')
                  .replace(/\s*\|$/, '')
                  .split(/\s*\|\s*/)
                  .filter((c) => c.length > 0)
              )
              .filter((r) => r.length > 0 && !r.every((c) => /^[-: ]+$/.test(c)));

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
                            ? 'text-white decoration-slate-400/60'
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
            const cleanHeading = para.replace(/^#{1,6}\s+/, '').trim();
            const isAllUpper =
              cleanHeading.replace(/[^a-zA-Z]/g, '').length >= 4 &&
              cleanHeading.replace(/[^a-zA-Z]/g, '') === cleanHeading.replace(/[^a-zA-Z]/g, '').toUpperCase();

            if (isAllUpper) {
              return (
                <h2
                  key={idx}
                  className={`mt-12 mb-5 pt-4 pb-2.5 text-base sm:text-lg font-bold border-b ${subheadingColor} ${fontClass} tracking-[0.14em] [word-spacing:0.25em] uppercase`}
                >
                  {cleanHeading}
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
                {cleanHeading}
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
            idx === Math.min(1, fusedParagraphs.length - 1);

          // Dedicated clean list item block (e.g. "1. Caring", "• Don't nag me", "2. Don't try to help...")
          const listMatch = para.trim().match(/^(\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+([\s\S]+)$/);
          if (listMatch) {
            const marker = listMatch[1];
            const content = listMatch[2];
            return (
              <div key={idx} className="flex items-baseline gap-3 sm:gap-4 my-2 sm:my-2.5 pl-1 sm:pl-3">
                <span className={`font-mono text-sm sm:text-base font-bold select-none flex-shrink-0 ${accentColor}`}>
                  {marker}
                </span>
                <p
                  style={{ lineHeight: settings.lineHeight }}
                  className="text-base sm:text-lg leading-relaxed flex-1 text-left [text-wrap:pretty]"
                >
                  {content}
                </p>
              </div>
            );
          }

          // Opening body paragraph classic editorial drop-cap accent
          const isDropCapPara = idx === firstProseIndex;
          const isLeadIn = para.endsWith(':') && para.length < 90;

          return (
            <React.Fragment key={idx}>
              <p
                style={{ lineHeight: settings.lineHeight }}
                className={`text-left [text-wrap:pretty] ${
                  isLeadIn ? 'font-semibold sm:font-bold' : ''
                } ${
                  isDropCapPara && !isLeadIn
                    ? `book-drop-cap ${dropCapThemeClass} first-letter:text-5xl sm:first-letter:text-6xl first-letter:font-serif first-letter:font-bold first-letter:float-left first-letter:mr-3 sm:first-letter:mr-3.5 first-letter:leading-[0.82] first-letter:mt-1 first-letter:uppercase ${dropCapColorClass}`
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
