/** The book agent's progress on a chapter, as the reader polls it. */

export interface AgentStep {
  status: string; // waiting | running | done | failed
  error: string | null;
}

export interface AgentState {
  steps: Record<string, AgentStep>;
  rules_version: string;
}

/** Steps whose work changes the chapter text the reader shows. */
const TEXT_STEPS = ['layout', 'fix'];

export const POLL_RUNNING_MS = 3000;
export const POLL_WAITING_MS = 10000;

/**
 * When to ask again, in ms (``null``: stop). Fast while a step runs; slowly while steps still wait
 * (the agent may be busy with another chapter, or between two steps); never after a failure, which
 * stops the chain, or once every step is done.
 */
export function pollDelay(state: AgentState | null): number | null {
  if (!state) return null;
  const statuses = Object.values(state.steps).map((s) => s.status);
  if (statuses.includes('running')) return POLL_RUNNING_MS;
  if (statuses.includes('failed')) return null;
  return statuses.includes('waiting') ? POLL_WAITING_MS : null;
}

/** The layout or fix step finished between two polls: the reader should load the text again. */
export function textChanged(before: AgentState | null, after: AgentState | null): boolean {
  if (!before || !after) return false;
  return TEXT_STEPS.some((name) => after.steps[name]?.status === 'done' && before.steps[name]?.status !== 'done');
}
