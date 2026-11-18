'use client';

import React, { useState } from 'react';
import { Sparkles, X } from 'lucide-react';
import { useEscapeKey } from '@/lib/hooks';

interface AiUploadPromptProps {
  open: boolean;
  onConnect: () => void;
  onContinue: (dontAskAgain: boolean) => void;
  onClose: () => void;
}

/** Shown once before uploading without AI: recommends connecting AI, never requires it. */
export const AiUploadPrompt: React.FC<AiUploadPromptProps> = ({ open, onConnect, onContinue, onClose }) => {
  const [dontAskAgain, setDontAskAgain] = useState(false);
  useEscapeKey(open, onClose);
  if (!open) return null;

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-in fade-in duration-200"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="ai-upload-title"
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-md rounded-3xl border border-[#252C3B] bg-gradient-to-b from-[#141923] to-[#0B0F17] p-6 text-slate-200 shadow-2xl"
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="absolute right-4 top-4 rounded-xl p-1.5 text-slate-400 hover:bg-white/5 hover:text-white"
        >
          <X className="h-4 w-4" />
        </button>
        <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl border border-amber-500/20 bg-amber-500/10 text-amber-400">
          <Sparkles className="h-5 w-5" />
        </div>
        <h3 id="ai-upload-title" className="text-base font-bold text-slate-100">
          Get the best reading quality
        </h3>
        <p className="mt-2 text-sm leading-relaxed text-slate-300">
          PDF text extraction sometimes garbles a chapter. With AI connected, Echo checks and repairs those chapters for
          you.
        </p>
        <div className="mt-5 flex flex-col gap-2 sm:flex-row">
          <button
            type="button"
            onClick={onConnect}
            className="flex-1 rounded-xl bg-amber-500 px-4 py-2.5 text-sm font-bold text-slate-950 hover:bg-amber-400"
          >
            Connect AI (recommended)
          </button>
          <button
            type="button"
            onClick={() => onContinue(dontAskAgain)}
            className="flex-1 rounded-xl border border-slate-700 bg-slate-800/80 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-700"
          >
            Continue without AI
          </button>
        </div>
        <label className="mt-4 inline-flex cursor-pointer items-center gap-2 text-xs text-slate-400">
          <input
            type="checkbox"
            checked={dontAskAgain}
            onChange={(e) => setDontAskAgain(e.target.checked)}
            className="accent-amber-500"
          />
          Don&apos;t ask again
        </label>
      </div>
    </div>
  );
};
