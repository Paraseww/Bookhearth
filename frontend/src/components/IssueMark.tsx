'use client';

import React, { useState } from 'react';
import { Check, Loader2, Sparkles, Undo2, Wand2 } from 'lucide-react';
import { ChapterFix, ChapterIssue } from '@/lib/types';
import { ISSUE_NAMES } from '@/lib/issues';

interface IssueMarkProps {
  text: string;
  /** An open problem (red underline) or an applied fix (green underline). */
  issue?: ChapterIssue;
  fix?: ChapterFix;
  isAiConfigured: boolean;
  isBusy: boolean;
  isDark: boolean;
  onFix?: (issue: ChapterIssue) => void;
  onUndo?: (fix: ChapterFix) => void;
  onConnectAi?: () => void;
}

/**
 * A marked spot in the chapter text. Hover, focus or tap opens a small popover
 * that says what is wrong and offers one action: Fix, Fix with AI, Connect AI
 * to fix this, or (for an applied fix) Undo.
 */
export const IssueMark: React.FC<IssueMarkProps> = ({
  text,
  issue,
  fix,
  isAiConfigured,
  isBusy,
  isDark,
  onFix,
  onUndo,
  onConnectAi,
}) => {
  const [open, setOpen] = useState(false);

  const underline = issue
    ? 'decoration-red-500 decoration-wavy underline underline-offset-4 decoration-[1.5px] bg-red-500/5'
    : 'decoration-emerald-500 decoration-dotted underline underline-offset-4 decoration-2';
  const panel = isDark
    ? 'bg-[#1B1F28] border-[#30363F] text-slate-100 shadow-black/40'
    : 'bg-white border-[#E2D8C6] text-[#2C241B] shadow-black/10';

  let title = '';
  let action: React.ReactNode = null;
  if (issue) {
    title = ISSUE_NAMES[issue.code] ?? 'Reading problem';
    const needsAi = issue.kind === 'ai';
    const label = isBusy ? 'Fixing…' : !needsAi ? 'Fix' : isAiConfigured ? 'Fix with AI' : 'Connect AI to fix this';
    const icon = isBusy ? (
      <Loader2 className="w-3.5 h-3.5 animate-spin" />
    ) : needsAi ? (
      <Sparkles className="w-3.5 h-3.5" />
    ) : (
      <Wand2 className="w-3.5 h-3.5" />
    );
    action = (
      <button
        type="button"
        disabled={isBusy}
        onClick={() => (needsAi && !isAiConfigured ? onConnectAi?.() : onFix?.(issue))}
        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-amber-500 text-black hover:bg-amber-400 disabled:opacity-60"
      >
        {icon}
        <span>{label}</span>
      </button>
    );
  } else if (fix) {
    title = fix.by === 'ai' ? 'Fixed by AI' : 'Fixed';
    action = (
      <button
        type="button"
        disabled={isBusy}
        onClick={() => onUndo?.(fix)}
        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold border border-current/30 opacity-80 hover:opacity-100 disabled:opacity-60"
      >
        {isBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Undo2 className="w-3.5 h-3.5" />}
        <span>Undo</span>
      </button>
    );
  }

  return (
    <span
      className="relative inline"
      {...(issue ? { 'data-issue-mark': issue.id } : {})}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <span
        role="button"
        tabIndex={0}
        aria-label={title}
        onClick={() => setOpen((v) => !v)}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
        className={`cursor-pointer rounded-sm ${underline} ${isBusy ? 'animate-pulse' : ''}`}
      >
        {text}
      </span>
      {open && (
        // Padding, not margin, above the panel: the pointer can move onto it without closing it.
        <span className="absolute left-0 top-full z-30 pt-1">
          <span
            role="dialog"
            className={`flex w-max max-w-[260px] flex-col gap-2 rounded-lg border p-3 text-left font-reader-sans text-xs not-italic shadow-lg ${panel}`}
          >
            <span className="flex items-center gap-1.5 font-semibold">
              {issue ? (
                <span className="h-2 w-2 rounded-full bg-red-500" />
              ) : (
                <Check className="w-3.5 h-3.5 text-emerald-500" />
              )}
              {title}
            </span>
            {action}
          </span>
        </span>
      )}
    </span>
  );
};
