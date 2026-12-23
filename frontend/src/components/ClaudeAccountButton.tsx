'use client';

import React from 'react';
import { User } from 'lucide-react';

interface ClaudeAccountButtonProps {
  onOpen: () => void;
  /** Only the round icon, no words beside it (the reader's top bar). */
  compact?: boolean;
}

/** Opens the Claude account window. Echo itself has no account: one reader per computer. */
export const ClaudeAccountButton: React.FC<ClaudeAccountButtonProps> = ({ onOpen, compact = false }) => (
  <button
    type="button"
    onClick={onOpen}
    aria-haspopup="dialog"
    aria-label="Claude account"
    title={compact ? 'Claude account' : undefined}
    className={`flex items-center gap-2 rounded-full border border-hairline bg-paper text-ink hover:bg-page text-xs font-medium transition ${compact ? 'p-0.5' : 'pl-1 pr-3 py-1'}`}
  >
    <span className="w-6 h-6 rounded-full border border-line text-ink flex items-center justify-center">
      <User className="w-3.5 h-3.5" aria-hidden="true" />
    </span>
    {!compact && <span className="hidden sm:inline">Claude account</span>}
  </button>
);
