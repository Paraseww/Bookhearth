'use client';

import React from 'react';
import { User } from 'lucide-react';

interface YourAiButtonProps {
  onOpen: () => void;
  /** "Your AI: Claude", or "Check your AI" when it cannot be used now. */
  label: string;
  /** Only the round icon, no words beside it (the reader's top bar). */
  compact?: boolean;
}

/** Opens the "Your AI" window. Echo itself has no account: one reader per computer. */
export const YourAiButton: React.FC<YourAiButtonProps> = ({ onOpen, label, compact = false }) => (
  <button
    type="button"
    onClick={onOpen}
    aria-haspopup="dialog"
    aria-label={label}
    title={compact ? label : undefined}
    className={`flex items-center gap-2 rounded-full border border-hairline bg-paper text-ink hover:bg-page text-xs font-medium transition ${compact ? 'p-0.5' : 'pl-1 pr-3 py-1'}`}
  >
    <span className="w-6 h-6 rounded-full border border-line text-ink flex items-center justify-center">
      <User className="w-3.5 h-3.5" aria-hidden="true" />
    </span>
    {!compact && <span className="hidden sm:inline">{label}</span>}
  </button>
);
