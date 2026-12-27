import React, { useEffect, useRef, useState } from 'react';
import { AI_NAMES, hintText, type AiHint, type AiId } from '@/lib/ai';
import { AiLogo } from './AiLogo';

const SAID_KEY = 'echo_ai_said';
const SHOWN_MS = 5000;
const SHOWN_HINT_MS = 9000; // a sentence to read
/** The passing problem already told since Echo started. */
let told = '';

function isNew(ai: AiId, hint: AiHint | null): boolean {
  if (hint) {
    const what = hintText(hint, ai);
    if (told === what) return false;
    told = what;
    return true;
  }
  told = '';
  try {
    if (localStorage.getItem(SAID_KEY) === ai) return false;
    localStorage.setItem(SAID_KEY, ai);
    return true;
  } catch {
    return false; // it cannot be remembered: better never than every time
  }
}

/** True for a few seconds when there is something new to say: another AI than before, or a problem that passes. */
export function useSaysAi(ai: AiId | null, hint: AiHint | null, quiet: boolean): boolean {
  const [says, setSays] = useState(false);
  const words = ai && hint ? hintText(hint, ai) : '';
  const latest = useRef(hint);
  latest.current = hint;
  useEffect(() => {
    if (!ai || quiet || !isNew(ai, latest.current)) return;
    setSays(true);
    const timer = window.setTimeout(() => setSays(false), words ? SHOWN_HINT_MS : SHOWN_MS);
    return () => {
      window.clearTimeout(timer);
      setSays(false);
    };
  }, [ai, words, quiet]);
  return says;
}

/** What the reader's animal says about the AI in use (user picked the speech bubble, 2026-12-27). */
export const AiBubble: React.FC<{ ai: AiId; hint: AiHint | null; onOpen: () => void }> = ({ ai, hint, onOpen }) => (
  // The space above the bubble belongs to it, so the pointer can go from the animal to the bubble.
  <div className="echo-bubble absolute right-1.5 top-full z-20 pt-2.5">
    <button
      type="button"
      onClick={onOpen}
      className={`relative flex items-center w-max max-w-[17rem] gap-2.5 rounded-xl border bg-paper px-3 py-2 text-left text-[13px] leading-snug text-ink outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] ${hint ? 'border-accent' : 'border-line'}`}
    >
      <span aria-hidden="true" className={`echo-bubble-tip absolute -top-[6.5px] h-[11px] w-[11px] rotate-45 border-l border-t bg-paper ${hint ? 'border-accent' : 'border-line'}`} />
      <AiLogo id={ai} className="h-[18px] w-[18px] shrink-0" />
      <span>
        {hint ? hint.before : 'I’m using '}
        <b className="font-semibold">{AI_NAMES[ai]}</b>
        {hint?.after}
      </span>
    </button>
  </div>
);
