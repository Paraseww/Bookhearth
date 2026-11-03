'use client';

import React, { useState } from 'react';
import {
  Headphones,
  Theater,
  Stethoscope,
  BookMarked,
  Sparkles,
  Loader2,
  Check,
  X,
  FileText,
  HelpCircle,
  Copy,
} from 'lucide-react';
import { Chapter, StudySummary } from '@/lib/types';
import { cleanScript, getSummary } from '@/lib/api';

interface ReaderViewProps {
  chapter: Chapter | null;
  bookId: string;
  onPlayNarrator: (chapter: Chapter) => void;
  onPlayCinematic: (chapter: Chapter) => void;
  onOpenVoiceStudio: () => void;
  onChapterUpdated: (updatedChapter: Chapter) => void;
  isSynthesizing: boolean;
}

export const ReaderView: React.FC<ReaderViewProps> = ({
  chapter,
  bookId,
  onPlayNarrator,
  onPlayCinematic,
  onOpenVoiceStudio,
  onChapterUpdated,
  isSynthesizing,
}) => {
  const [activeTab, setActiveTab] = useState<'original' | 'cleaned'>('original');
  const [isRunningScriptDoctor, setIsRunningScriptDoctor] = useState(false);
  const [isRunningSummary, setIsRunningSummary] = useState(false);
  const [summaryData, setSummaryData] = useState<StudySummary | null>(null);
  const [copied, setCopied] = useState(false);

  if (!chapter) {
    return (
      <div className="rounded-3xl bg-gradient-to-b from-[#131722] to-[#0e121b] border border-slate-800/90 p-12 text-center h-[750px] flex flex-col items-center justify-center shadow-xl">
        <div className="w-16 h-16 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400 mb-4">
          <FileText className="w-8 h-8" />
        </div>
        <h3 className="text-lg font-bold text-slate-200">Select a section to read & listen</h3>
        <p className="text-xs text-slate-400 max-w-sm mt-2">
          Choose any chapter from the playlist on the left to inspect text, optimize with AI Script
          Doctor, or generate full-cast drama.
        </p>
      </div>
    );
  }

  const cleanedTextContent = chapter.clean_script || chapter.cleaned_text;

  const handleRunScriptDoctor = async () => {
    setIsRunningScriptDoctor(true);
    try {
      const res = await cleanScript(bookId, chapter.id);
      const updated = {
        ...chapter,
        clean_script: res.clean_script,
        cleaned_text: res.clean_script,
      };
      onChapterUpdated(updated);
      setActiveTab('cleaned');
    } catch (err: any) {
      alert(err.message || 'Script Doctor failed to optimize chapter.');
    } finally {
      setIsRunningScriptDoctor(false);
    }
  };

  const handleRunSummary = async () => {
    setIsRunningSummary(true);
    try {
      const res = await getSummary(bookId, chapter.id);
      setSummaryData(res);
    } catch (err: any) {
      alert(err.message || 'Study Companion failed to generate summary.');
    } finally {
      setIsRunningSummary(false);
    }
  };

  const handleCopyText = () => {
    const textToCopy =
      activeTab === 'cleaned' && cleanedTextContent
        ? cleanedTextContent
        : chapter.text || chapter.preview_text;
    navigator.clipboard.writeText(textToCopy);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const rawText =
    activeTab === 'cleaned' && cleanedTextContent
      ? cleanedTextContent
      : chapter.text || chapter.preview_text || '';

  const currentText = rawText
    .replace(/[\u201c\u201d\u201e\u201f\u02ba\u2033\u2036\u00ab\u00bb]/g, '"')
    .replace(/"+/g, '"')
    .replace(/[\u2018\u2019\u201a\u201b\u02b9\u02bc\u02bd\u2032\u2035\u0060\u00b4]/g, "'")
    .replace(/'+/g, "'");

  return (
    <div className="rounded-3xl bg-gradient-to-b from-[#131722] to-[#0e121b] border border-slate-800/90 p-6 shadow-xl flex flex-col h-[750px]">
      {/* Top Section Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between border-b border-slate-800/80 pb-4 mb-4 gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-[10px] uppercase font-bold tracking-wider text-purple-400 bg-purple-500/10 px-2 py-0.5 rounded-full border border-purple-500/20">
              Active Section
            </span>
            <span className="text-xs text-slate-400">
              p. {chapter.start_page}
              {chapter.end_page !== chapter.start_page ? `-${chapter.end_page}` : ''} •{' '}
              {chapter.word_count?.toLocaleString()} words
            </span>
          </div>

          <h3 className="text-lg sm:text-xl font-bold text-white mt-1">{chapter.title}</h3>
        </div>

        {/* Action Toolbar */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Narrator Play */}
          <button
            onClick={() => onPlayNarrator(chapter)}
            disabled={isSynthesizing}
            className="px-3.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center gap-1.5 shadow-md shadow-emerald-600/20 transition disabled:opacity-50"
            title="Synthesize and listen with single narrator"
          >
            <Headphones className="w-3.5 h-3.5" />
            <span>Listen</span>
          </button>

          {/* Full-Cast Drama Play */}
          <button
            onClick={() => onPlayCinematic(chapter)}
            disabled={isSynthesizing}
            className="px-3.5 py-1.5 rounded-xl bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-500 hover:to-pink-500 text-white text-xs font-semibold flex items-center gap-1.5 shadow-md shadow-pink-600/20 transition disabled:opacity-50"
            title="Synthesize full-cast drama with character voices"
          >
            <Theater className="w-3.5 h-3.5" />
            <span>Full-Cast Drama</span>
          </button>

          {/* Script Doctor */}
          <button
            onClick={handleRunScriptDoctor}
            disabled={isRunningScriptDoctor}
            className="px-3 py-1.5 rounded-xl bg-indigo-600/80 hover:bg-indigo-600 text-indigo-100 text-xs font-semibold flex items-center gap-1.5 border border-indigo-500/40 transition disabled:opacity-50"
            title="Strip citations [14], resolve abbreviations, and optimize for human speech"
          >
            {isRunningScriptDoctor ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-300" />
            ) : (
              <Stethoscope className="w-3.5 h-3.5" />
            )}
            <span>Script Doctor</span>
          </button>

          {/* Study Companion Summary */}
          <button
            onClick={handleRunSummary}
            disabled={isRunningSummary}
            className="px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white text-xs font-semibold flex items-center gap-1.5 border border-slate-700 transition disabled:opacity-50"
            title="Generate executive 2-minute summary and key takeaways"
          >
            {isRunningSummary ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-slate-400" />
            ) : (
              <BookMarked className="w-3.5 h-3.5" />
            )}
            <span>Summary</span>
          </button>

          {/* Open Cast Studio */}
          <button
            onClick={onOpenVoiceStudio}
            className="px-3 py-1.5 rounded-xl bg-pink-950/40 hover:bg-pink-900/50 text-pink-300 text-xs font-semibold flex items-center gap-1.5 border border-pink-800/60 transition"
            title="Open Character Casting Studio and configure voice actors"
          >
            <Theater className="w-3.5 h-3.5 text-pink-400" />
            <span>Voice Studio</span>
          </button>
        </div>
      </div>

      {/* Study Companion Summary Card */}
      {summaryData && (
        <div className="mb-4 p-4 rounded-2xl bg-purple-950/30 border border-purple-800/60 text-xs text-purple-200 shadow-inner relative animate-in fade-in duration-200">
          <button
            onClick={() => setSummaryData(null)}
            className="absolute top-3 right-3 text-purple-400 hover:text-white p-1"
          >
            <X className="w-3.5 h-3.5" />
          </button>

          <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-purple-300 mb-2">
            <Sparkles className="w-3.5 h-3.5 text-purple-400" />
            <span>Study Companion: Executive Summary</span>
          </div>

          <p className="leading-relaxed text-slate-200 mb-3">{summaryData.quick_summary}</p>

          {summaryData.key_takeaways && summaryData.key_takeaways.length > 0 && (
            <div className="mb-3">
              <span className="font-semibold text-purple-300 block mb-1.5">Key Takeaways:</span>
              <ul className="space-y-1 list-disc list-inside text-slate-300">
                {summaryData.key_takeaways.map((point, idx) => (
                  <li key={idx}>{point}</li>
                ))}
              </ul>
            </div>
          )}

          {summaryData.discussion_question && (
            <div className="pt-2 border-t border-purple-900/60 text-[11px] text-purple-300/80 italic flex items-start gap-1.5">
              <HelpCircle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-purple-400" />
              <span>Discussion Question: {summaryData.discussion_question}</span>
            </div>
          )}
        </div>
      )}

      {/* Text Tabs & Copy Button */}
      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800 text-xs">
          <button
            onClick={() => setActiveTab('original')}
            className={`px-3 py-1 rounded-lg font-medium transition ${
              activeTab === 'original'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Original Text
          </button>
          <button
            onClick={() => setActiveTab('cleaned')}
            className={`px-3 py-1 rounded-lg font-medium transition flex items-center gap-1 ${
              activeTab === 'cleaned'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <span>AI Script Doctor</span>
            {cleanedTextContent && (
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
            )}
          </button>
        </div>

        <button
          onClick={handleCopyText}
          className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200 px-2 py-1 rounded-lg hover:bg-slate-800/80 transition"
          title="Copy text to clipboard"
        >
          {copied ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
          <span>{copied ? 'Copied' : 'Copy'}</span>
        </button>
      </div>

      {/* Text Area */}
      <div className="flex-1 overflow-hidden relative rounded-2xl border border-slate-800/80 bg-slate-950/70">
        <textarea
          readOnly
          value={currentText}
          className="w-full h-full p-4 bg-transparent text-slate-300 font-mono text-xs sm:text-sm leading-relaxed resize-none focus:outline-none"
        />
      </div>
    </div>
  );
};
