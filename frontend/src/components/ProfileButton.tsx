'use client';

import React from 'react';
import { Avatar } from './Avatar';

export interface ProfileButtonProps {
  onOpen: () => void;
  avatar: string;
  /** The reader's name, or "Check your AI" when it cannot be used now. */
  label: string;
  /** The AI cannot be used now: the avatar carries a small mark. */
  trouble: boolean;
  /** Only the avatar, no words beside it (the reader's top bar). */
  compact?: boolean;
}

/** The reader's avatar: opens their profile. Echo itself has no account: one reader per computer. */
export const ProfileButton: React.FC<ProfileButtonProps> = ({ onOpen, avatar, label, trouble, compact = false }) => {
  const spoken = trouble ? 'Your profile. Check your AI' : 'Your profile';
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-haspopup="dialog"
      aria-label={spoken}
      title={compact ? spoken : undefined}
      className={`flex items-center gap-2 rounded-full border border-hairline bg-paper text-xs font-medium text-ink transition hover:bg-page ${compact ? 'p-0.5' : 'py-1 pl-1 pr-3'}`}
    >
      <span className="relative">
        <Avatar id={avatar} className="block h-7 w-7" />
        {trouble && <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-paper bg-accent" />}
      </span>
      {!compact && <span className="hidden max-w-[12rem] truncate sm:inline">{label}</span>}
    </button>
  );
};
