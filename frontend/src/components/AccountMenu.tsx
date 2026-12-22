'use client';

import React, { useEffect, useRef, useState } from 'react';
import { LogOut, User } from 'lucide-react';
import type { AccountUser } from '@/lib/types';
import { initialOf } from '@/lib/account';

interface AccountMenuProps {
  user: AccountUser;
  onSignOut: () => void;
  onOpenClaudeSettings: () => void;
  /** Only the round photo or initial, no name beside it (the reader's top bar). */
  compact?: boolean;
}

/** Photo (or initial) and name; opens a small menu with Claude account and Sign out. */
export const AccountMenu: React.FC<AccountMenuProps> = ({ user, onSignOut, onOpenClaudeSettings, compact = false }) => {
  const [open, setOpen] = useState(false);
  const [photoFailed, setPhotoFailed] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const item =
    'w-full flex items-center gap-2 px-3 py-2 text-xs text-left text-ink hover:bg-page transition';

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account menu for ${user.name || user.email}`}
        title={compact ? user.name || user.email : undefined}
        className={`flex items-center gap-2 rounded-full border border-hairline bg-paper text-ink hover:bg-page text-xs font-medium transition ${compact ? 'p-0.5' : 'pl-1 pr-3 py-1'}`}
      >
        {user.picture && !photoFailed ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={user.picture}
            alt=""
            referrerPolicy="no-referrer"
            onError={() => setPhotoFailed(true)}
            className="w-6 h-6 rounded-full object-cover"
          />
        ) : (
          <span className="w-6 h-6 rounded-full border border-line text-ink flex items-center justify-center text-[11px] font-bold">
            {initialOf(user.name, user.email)}
          </span>
        )}
        {!compact && <span className="hidden sm:inline max-w-[8rem] truncate">{user.name || user.email}</span>}
      </button>
      {open && (
        <div
          role="menu"
          className="absolute right-0 mt-2 w-48 z-40 rounded border border-hairline bg-paper py-1 overflow-hidden"
        >
          <button
            type="button"
            role="menuitem"
            className={item}
            onClick={() => {
              setOpen(false);
              onOpenClaudeSettings();
            }}
          >
            <User className="w-3.5 h-3.5 text-muted" aria-hidden="true" />
            <span>Claude account</span>
          </button>
          <button
            type="button"
            role="menuitem"
            className={item}
            onClick={() => {
              setOpen(false);
              onSignOut();
            }}
          >
            <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Sign out of Echo</span>
          </button>
        </div>
      )}
    </div>
  );
};
