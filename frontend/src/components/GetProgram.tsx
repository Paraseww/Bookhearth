'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { cancelAiProgram, getAiProgram, startAiProgram } from '@/lib/api';
import { AI_NAMES, downloadLine, downloadOffer, type AiId, type AiProgramState } from '@/lib/ai';
import { useAi } from '@/lib/useAi';
import { QUIET } from './AiSignIn';

interface GetProgramProps {
  id: AiId;
  ai: ReturnType<typeof useAi>;
  /** The look of the main button on this screen. */
  button: string;
}

/** The AI's program is not on this computer: one button gets it. The download goes on while the reader does other
 * things in Echo, and is shown again when they come back. */
export const GetProgram: React.FC<GetProgramProps> = ({ id, ai, button }) => {
  const [state, setState] = useState<AiProgramState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const { reload } = ai;

  const look = useCallback(() => getAiProgram(id).then(setState), [id]);
  useEffect(() => {
    look().catch(() => setError('Bookhearth could not check the download.'));
  }, [look]);

  const working = state?.phase === 'downloading' || state?.phase === 'checking';
  useEffect(() => {
    if (!working) return;
    const timer = window.setInterval(() => void look().catch(() => {}), 1000);
    return () => window.clearInterval(timer);
  }, [working, look]);

  // Finished: the card goes on to the sign-in.
  const ready = state?.phase === 'ready';
  useEffect(() => {
    if (ready) void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when it is ready
  }, [ready]);

  const ask = async (action: (ai: AiId) => Promise<AiProgramState>) => {
    setAsking(true);
    setError(null);
    try {
      setState(await action(id));
    } catch {
      setError('That did not work. Try again.');
    } finally {
      setAsking(false);
    }
  };

  const name = AI_NAMES[id];
  const problem = error ?? (state?.phase === 'failed' ? state.message : null);
  if (!state && !problem) return <p className="py-2.5 text-center text-sm text-muted">One moment…</p>;

  if (state && !state.can_download) {
    return (
      <div className="space-y-2 text-xs leading-relaxed text-muted">
        <p>
          The {name} program isn’t on this computer yet.{' '}
          {id === 'claude_code' && ai.claude && (
            <a href={ai.claude.install_url} target="_blank" rel="noopener noreferrer" className="text-ink underline">
              Get it from Anthropic
            </a>
          )}
        </p>
        <button type="button" onClick={reload} disabled={ai.busy !== null} className={QUIET}>
          {ai.busy === 'load' ? 'Checking…' : 'Check again'}
        </button>
      </div>
    );
  }

  if (state && working) {
    const share = state.total_bytes ? Math.round((100 * state.done_bytes) / state.total_bytes) : 0;
    return (
      <div className="space-y-2 text-xs text-muted">
        <div
          role="progressbar"
          aria-label={`Downloading ${name}`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={share}
          className="h-1.5 overflow-hidden rounded-full bg-hairline"
        >
          <div className="h-full rounded-full bg-accent transition-[width] duration-700" style={{ width: `${share}%` }} />
        </div>
        <div className="flex items-center justify-between gap-3">
          <span>{downloadLine(state)}</span>
          <button type="button" onClick={() => ask(cancelAiProgram)} disabled={asking} className={QUIET}>
            Cancel
          </button>
        </div>
      </div>
    );
  }

  if (ready) return <p className="py-2.5 text-center text-sm text-muted">One moment…</p>;

  return (
    <div className="space-y-2">
      {problem && (
        <p role="status" className="text-xs leading-relaxed">
          {problem}
        </p>
      )}
      {state && <p className="text-xs leading-relaxed text-muted">{downloadOffer(state)}</p>}
      <button type="button" onClick={() => ask(startAiProgram)} disabled={asking} className={button}>
        {asking ? 'One moment…' : `Download ${name}`}
      </button>
    </div>
  );
};
