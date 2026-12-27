import React, { useEffect, useState } from 'react';
import { AI_NAMES, type AiId } from '@/lib/ai';
import { AiLogo } from './AiLogo';

const SAID_KEY = 'echo_ai_said';
const SHOWN_MS = 5000;

/** True for a few seconds when this AI was not named here yet: the first time, and after the reader changed it. */
export function useSaysAi(ai: AiId | null, quiet: boolean): boolean {
  const [says, setSays] = useState(false);
  useEffect(() => {
    if (!ai || quiet) return;
    try {
      if (localStorage.getItem(SAID_KEY) === ai) return;
      localStorage.setItem(SAID_KEY, ai);
    } catch {
      return; // it cannot be remembered: better never than every time
    }
    setSays(true);
    const timer = window.setTimeout(() => setSays(false), SHOWN_MS);
    return () => {
      window.clearTimeout(timer);
      setSays(false);
    };
  }, [ai, quiet]);
  return says;
}

/** What the reader's animal says about the AI in use (user picked the speech bubble, 2026-12-27). */
export const AiBubble: React.FC<{ ai: AiId; trouble: boolean; onOpen: () => void }> = ({ ai, trouble, onOpen }) => (
  // The space above the bubble belongs to it, so the pointer can go from the animal to the bubble.
  <div className="echo-bubble absolute right-1.5 top-full z-20 pt-2.5">
    <button
      type="button"
      onClick={onOpen}
      className={`relative flex items-center gap-2 whitespace-nowrap rounded-xl border bg-paper px-3 py-2 text-left text-[13px] leading-snug text-ink outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] ${trouble ? 'border-accent' : 'border-line'}`}
    >
      <span aria-hidden="true" className={`echo-bubble-tip absolute -top-[6.5px] h-[11px] w-[11px] rotate-45 border-l border-t bg-paper ${trouble ? 'border-accent' : 'border-line'}`} />
      <AiLogo id={ai} className="h-[18px] w-[18px] shrink-0" />
      {trouble ? (
        <span>
          I can’t use <b className="font-semibold">{AI_NAMES[ai]}</b> now. Please check it.
        </span>
      ) : (
        <span>
          I’m using <b className="font-semibold">{AI_NAMES[ai]}</b>
        </span>
      )}
    </button>
  </div>
);
