'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Moon } from 'lucide-react';
import { useEscapeKey } from '@/lib/hooks';
import { SLEEP_CHOICES, sleepLabel } from '@/lib/sleepTimer';
import type { Sleep } from '@/lib/useSleepTimer';

/** The moon in the player: the sleep timer for this time only, and how long is left. */
export const SleepButton: React.FC<{ sleep: Sleep }> = ({ sleep }) => {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEscapeKey(open, () => setOpen(false));
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  }, [open]);

  const focus = 'outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';
  return (
    <div ref={box} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={sleep.left === null ? 'Sleep timer, off' : `Sleep timer, ${sleep.left} minutes left`}
        title="Sleep timer"
        className={`flex h-9 items-center gap-1 rounded-full px-2 text-ink hover:bg-page ${focus}`}
      >
        <Moon aria-hidden="true" className={`h-[18px] w-[18px] ${sleep.left === null ? '' : 'fill-current'}`} strokeWidth={1.5} />
        {sleep.left !== null && <span className="text-xs tabular-nums">{sleep.left} min</span>}
      </button>
      {open && (
        <div role="dialog" aria-label="Sleep timer" className="absolute bottom-full right-0 z-10 mb-2 w-40 rounded border border-line bg-paper p-1.5 text-ink">
          <p className="px-2.5 pb-1 pt-1 text-xs text-muted">Stop the voice after</p>
          {SLEEP_CHOICES.map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={sleep.minutes === m}
              onClick={() => {
                sleep.choose(m);
                setOpen(false);
              }}
              className={`flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-sm hover:bg-page ${focus} ${sleep.minutes === m ? 'font-semibold' : ''}`}
            >
              {sleepLabel(m)}
              {sleep.minutes === m && <span aria-hidden="true">✓</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
