'use client';

import React, { useLayoutEffect, useRef, useState } from 'react';
import { AI_NAMES, hintText, type AiHint, type AiId } from '@/lib/ai';
import { AiBubble, useSaysAi } from './AiBubble';
import { AiLogo } from './AiLogo';
import { Avatar } from './Avatar';

export interface ProfileButtonProps {
  onOpen: () => void;
  /** Opens the profile at "AI models". */
  onOpenAi: () => void;
  avatar: string;
  /** The reader's name. */
  label: string;
  /** The AI in use; null while Echo does not know it yet. */
  ai: AiId | null;
  /** The AI cannot help now: why, and what to do. */
  hint: AiHint | null;
  /** The profile is open over it: the bubble waits. */
  quiet: boolean;
  /** Only the avatar, no words beside it (the reader's top bar). */
  compact?: boolean;
}

/** The reader's avatar: opens their profile. On the shelf it also shows the AI in use, and says its name in a bubble. */
export const ProfileButton: React.FC<ProfileButtonProps> = ({ onOpen, onOpenAi, avatar, label, ai, hint, quiet, compact = false }) => {
  const [pointed, setPointed] = useState(false);
  const says = useSaysAi(compact || hint?.stays ? null : ai, hint, quiet);
  const logo = !compact && !hint && ai;
  const spoken = hint && ai ? `Your profile. ${hintText(hint, ai)}` : logo ? `Your profile. Using ${AI_NAMES[logo]}` : 'Your profile';
  const face = useRef<HTMLSpanElement>(null);
  const spot = useRef<HTMLDivElement>(null);
  const bubble = !compact && ai && !quiet && (pointed || says || hint?.stays);

  // The bubble's tip points at the animal, however long the reader's name is.
  useLayoutEffect(() => {
    if (!bubble) return;
    const point = () => {
      if (!face.current || !spot.current) return;
      const f = face.current.getBoundingClientRect();
      const right = spot.current.getBoundingClientRect().right;
      spot.current.style.setProperty('--tip', `${Math.round(right - (f.left + f.width / 2))}px`);
    };
    point();
    window.addEventListener('resize', point);
    return () => window.removeEventListener('resize', point);
  }, [bubble, label]);

  return (
    <div
      ref={spot}
      className="relative"
      onMouseEnter={() => setPointed(true)}
      onMouseLeave={() => setPointed(false)}
      onFocus={(e) => e.target.matches(':focus-visible') && setPointed(true)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setPointed(false)}
    >
      <button
        type="button"
        onClick={onOpen}
        aria-haspopup="dialog"
        aria-label={spoken}
        title={compact ? spoken : undefined}
        className={`flex items-center gap-2 rounded-full border border-hairline bg-paper text-xs font-semibold text-ink transition hover:bg-page ${compact ? 'p-0.5' : 'py-1 pl-1 pr-3'}`}
      >
        <span ref={face} className="relative">
          <Avatar id={avatar} className="block h-7 w-7" />
          {hint && <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-paper bg-accent" />}
          {logo && (
            <span className="absolute -bottom-1 -right-1.5 grid h-[17px] w-[17px] place-items-center rounded-full border border-hairline bg-paper">
              <AiLogo id={logo} className="h-[11px] w-[11px]" />
            </span>
          )}
        </span>
        {!compact && <span className="hidden max-w-[12rem] truncate sm:inline">{label}</span>}
      </button>
      {bubble && <AiBubble ai={ai} hint={hint} onOpen={onOpenAi} />}
    </div>
  );
};
