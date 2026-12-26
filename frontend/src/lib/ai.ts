import type { ModelConfigResponse } from './types';

/** The two AIs a reader can choose. Each works on the reader's own plan, through that company's own program. */
export type AiId = 'claude_code' | 'chatgpt';

export interface AiStatus {
  installed: boolean;
  signed_in: boolean;
  active: boolean;
  /** Claude only: "free", "pro", "max"…, null when the account names none. */
  plan?: string | null;
  /** The company did not accept this account the last time. */
  refused?: boolean;
}

export const AI_NAMES: Record<AiId, string> = { claude_code: 'Claude', chatgpt: 'ChatGPT' };

/** The name of the AI in use, for buttons and messages. */
export function aiName(config: ModelConfigResponse | null): string {
  return config?.providers.find((p) => p.id === config.active_provider)?.name ?? 'your AI';
}

/** The words on the button that opens "Your AI". */
export function aiButtonLabel(config: ModelConfigResponse | null): string {
  return config && !config.configured ? 'Check your AI' : `Your AI: ${aiName(config)}`;
}

/** What a card offers: get the program, sign in, another account (a free Claude plan cannot be used), use this one,
 * or nothing (it is in use). */
export function cardState(s: AiStatus): 'missing' | 'sign-in' | 'free-plan' | 'refused' | 'use' | 'in-use' {
  if (!s.installed) return 'missing';
  if (!s.signed_in) return 'sign-in';
  if (s.plan !== undefined && ['', 'free'].includes((s.plan ?? '').toLowerCase())) return 'free-plan';
  if (s.refused) return 'refused';
  return s.active ? 'in-use' : 'use';
}

export const FREE_CLAUDE = 'This Claude account has no paid plan. Claude needs one to work in Echo, such as Pro or Max.';

export const refusedText = (ai: AiId) => `${AI_NAMES[ai]} did not accept your account. Sign in again.`;

/** The config with a fresh answer to "is it connected?"; the same object when nothing changed, so nothing is drawn again. */
export function withAiState(config: ModelConfigResponse | null, now: { configured: boolean; set_up: boolean }): ModelConfigResponse | null {
  if (!config || (config.configured === now.configured && Boolean(config.set_up) === now.set_up)) return config;
  return { ...config, ...now };
}

/** "Today: 6 requests". */
export function requestsLine(calls: number): string {
  return calls ? `Today: ${calls} ${calls === 1 ? 'request' : 'requests'}` : 'Today: no requests yet';
}

function httpsLink(value: string | null | undefined, trusted: (host: string) => boolean): string | null {
  try {
    const url = new URL(value ?? '');
    return url.protocol === 'https:' && trusted(url.hostname.toLowerCase()) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

const CLAUDE_HOSTS = ['claude.com', 'claude.ai', 'console.anthropic.com', 'platform.claude.com', 'anthropic.com'];

/** Only ever link to the company's own sign-in pages. The backend applies the same rule first. */
export const claudeSignInLink = (value: string | null | undefined) =>
  httpsLink(value, (host) => CLAUDE_HOSTS.some((h) => host === h || host.endsWith(`.${h}`)));
export const chatgptSignInLink = (value: string | null | undefined) => httpsLink(value, (host) => host === 'auth.openai.com');
