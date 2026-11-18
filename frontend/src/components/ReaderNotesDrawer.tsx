'use client';

import React from 'react';
import { X, Sparkles, BookOpen, Stethoscope, Loader2, HelpCircle } from 'lucide-react';
import { StudySummary, Chapter } from '@/lib/types';
import { ReaderTheme } from './ReaderDisplayModal';
import { useEscapeKey } from '@/lib/hooks';

interface ReaderNotesDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: Chapter | null;
  summary: StudySummary | null;
  isLoadingSummary: boolean;
  onGenerateSummary: () => void;
  isLoadingScriptDoctor: boolean;
  onRunScriptDoctor: () => void;
  /** Summary and Script Doctor need AI; without it they show "Needs AI". */
  isAiConfigured?: boolean;
  theme: ReaderTheme;
}

export const ReaderNotesDrawer: React.FC<ReaderNotesDrawerProps> = ({
  isOpen,
  onClose,
  chapter,
  summary,
  isLoadingSummary,
  onGenerateSummary,
  isLoadingScriptDoctor,
  onRunScriptDoctor,
  isAiConfigured = false,
  theme,
}) => {
  useEscapeKey(isOpen, onClose);

  if (!isOpen) return null;

  const isDark = theme === 'dark';
  const isSepia = theme === 'sepia';

  const drawerBg = isDark
    ? 'bg-[#15171B] border-[#252A34] text-[#DDD7CE]'
    : isSepia
    ? 'bg-[#F1E8D2] border-[#DECFA9] text-[#3D3222]'
    : 'bg-[#F7F1E4] border-[#E3D7C3] text-[#2C2621]';

  const cardBg = isDark
    ? 'bg-[#1C2028] border-[#292F3B]'
    : isSepia
    ? 'bg-[#E7DDBD] border-[#D8C7A3]'
    : 'bg-[#EDE2CF] border-[#DCCEB5]';

  const buttonPrimary = isDark
    ? 'bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border-amber-500/40'
    : 'bg-[#C7A066]/30 hover:bg-[#C7A066]/40 text-[#5C3B14] border-[#B58D52]';

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-stretch justify-end bg-black/50 backdrop-blur-[2px] animate-in fade-in duration-150"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="notes-drawer-title"
        onClick={(e) => e.stopPropagation()}
        className={`w-full max-w-sm sm:max-w-md h-full border-l p-6 shadow-2xl flex flex-col overflow-y-auto transition-all ${drawerBg}`}
      >
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-black/10 dark:border-white/10 mb-4">
          <div className="flex items-center gap-2 min-w-0">
            <BookOpen className="w-5 h-5 text-amber-500 shrink-0" />
            <div className="min-w-0">
              <h3 id="notes-drawer-title" className="text-base font-bold tracking-tight">Echo Study Companion</h3>
              {chapter && <p className="text-xs opacity-60 truncate">{chapter.title}</p>}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close study companion"
            className="p-1.5 rounded-xl hover:bg-black/5 dark:hover:bg-white/10 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Action Buttons */}
        <div className="grid grid-cols-2 gap-2 mb-5">
          <button
            onClick={onGenerateSummary}
            disabled={isLoadingSummary}
            className={`p-2.5 rounded-xl border text-xs font-semibold flex items-center justify-center gap-1.5 transition disabled:opacity-50 ${buttonPrimary}`}
          >
            {isLoadingSummary ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            <span>{isLoadingSummary ? 'Summarizing...' : '2-Min Summary'}</span>
            {!isAiConfigured && <span className="ml-1 rounded px-1 py-px text-[9px] font-bold uppercase tracking-wide bg-amber-500/15 text-amber-500">Needs AI</span>}
          </button>

          <button
            onClick={onRunScriptDoctor}
            disabled={isLoadingScriptDoctor}
            className={`p-2.5 rounded-xl border text-xs font-semibold flex items-center justify-center gap-1.5 transition disabled:opacity-50 ${buttonPrimary}`}
          >
            {isLoadingScriptDoctor ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Stethoscope className="w-3.5 h-3.5" />
            )}
            <span>{isLoadingScriptDoctor ? 'Optimizing...' : 'Script Doctor'}</span>
            {!isAiConfigured && <span className="ml-1 rounded px-1 py-px text-[9px] font-bold uppercase tracking-wide bg-amber-500/15 text-amber-500">Needs AI</span>}
          </button>
        </div>

        {/* Summary Content */}
        {summary ? (
          <div className="space-y-4 text-xs">
            {/* Quick Summary */}
            <div className={`p-4 rounded-2xl border ${cardBg}`}>
              <span className="text-[11px] font-bold uppercase tracking-wider block mb-1.5 opacity-70">
                Executive Takeaway
              </span>
              <p className="leading-relaxed font-bookerly text-sm">
                {summary.quick_summary}
              </p>
            </div>

            {/* Key Takeaways */}
            {summary.key_takeaways && summary.key_takeaways.length > 0 && (
              <div className={`p-4 rounded-2xl border ${cardBg}`}>
                <span className="text-[11px] font-bold uppercase tracking-wider block mb-2 opacity-70">
                  Key Takeaways
                </span>
                <ul className="space-y-2 list-disc list-inside leading-relaxed">
                  {summary.key_takeaways.map((point, idx) => (
                    <li key={idx} className="font-bookerly">
                      {point}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Discussion Question */}
            {summary.discussion_question && (
              <div className={`p-4 rounded-2xl border italic ${cardBg}`}>
                <div className="flex items-center gap-1.5 font-bold not-italic mb-1 opacity-70">
                  <HelpCircle className="w-3.5 h-3.5 text-amber-500" />
                  <span>Reflection Question</span>
                </div>
                <p className="font-bookerly">&ldquo;{summary.discussion_question}&rdquo;</p>
              </div>
            )}
          </div>
        ) : (
          <div className="flex-1 flex flex-col items-center justify-center text-center p-6 opacity-60">
            <BookOpen className="w-10 h-10 mb-3" />
            <p className="text-xs max-w-xs leading-relaxed">
              Generate a 2-minute executive digest or run the Audio Script Doctor to prepare this
              chapter for seamless listening.
            </p>
          </div>
        )}
      </div>
    </div>
  );
};

