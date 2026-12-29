/** The book agent's progress on a chapter, as the reader polls it. */

export interface AgentStep {
  status: string; // waiting | running | done | failed
  error: string | null;
}

export interface AgentState {
  steps: Record<string, AgentStep>;
  rules_version: string;
  /** This chapter's AI work waits: the reader's plan is at its limit. */
  resting?: PlanRest | null;
}

export interface PlanRest {
  ai: string;
  until: number; // Unix seconds
  known: boolean; // the plan itself gave the time
  reason?: string; // "limit", or "account": it cannot be used (signed out, the paid plan ended)
}

/** "3:45 PM", "Monday, 3:45 PM" or "January 4, 3:45 PM". */
export function clockText(until: number, now: number = Date.now()): string {
  const at = new Date(until * 1000);
  const time = at.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
  if (at.toDateString() === new Date(now).toDateString()) return time;
  const near = at.getTime() - now < 6 * 24 * 3600 * 1000;
  return `${at.toLocaleDateString('en-US', near ? { weekday: 'long' } : { month: 'long', day: 'numeric' })}, ${time}`;
}

/** What the reader is told while AI work waits for the plan. */
export function restNote(rest: PlanRest | null | undefined, now: number = Date.now()): string | null {
  if (!rest) return null;
  if (rest.reason === 'unreachable') return `Bookhearth can’t reach ${rest.ai} right now. Check your internet. You can keep reading and listening.`;
  if (rest.reason === 'account')
    return `Bookhearth can’t use your ${rest.ai} account right now. Open your profile to check it. You can keep reading and listening.`;
  const when = rest.known ? `until ${clockText(rest.until, now)}` : 'for now';
  return `Your ${rest.ai} plan has reached its limit ${when}. You can keep reading and listening. Bookhearth prepares the rest by itself when the plan is ready again.`;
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
