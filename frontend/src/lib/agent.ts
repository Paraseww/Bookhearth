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

/**
 * Worth asking again soon: a step is running, or (``justFocused``: the reader just started the agent)
 * steps are still waiting to start. A failed step stops the chain, so nothing more will happen.
 */
export function agentBusy(state: AgentState | null, justFocused = false): boolean {
  if (!state) return false;
  const statuses = Object.values(state.steps).map((s) => s.status);
  if (statuses.includes('running')) return true;
  if (statuses.includes('failed')) return false;
  return justFocused && statuses.includes('waiting');
}

/** The layout or fix step finished between two polls: the reader should load the text again. */
export function textChanged(before: AgentState | null, after: AgentState | null): boolean {
  if (!before || !after) return false;
  return TEXT_STEPS.some((name) => after.steps[name]?.status === 'done' && before.steps[name]?.status !== 'done');
}
