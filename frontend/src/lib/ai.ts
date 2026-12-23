import type { ModelConfigResponse } from './types';

/** The two AIs a reader can choose. Each works on the reader's own plan, through that company's own program. */
export type AiId = 'claude_code' | 'chatgpt';

export interface AiStatus {
  installed: boolean;
  signed_in: boolean;
  active: boolean;
}

export const AI_NAMES: Record<AiId, string> = { claude_code: 'Claude', chatgpt: 'ChatGPT' };

/** The name of the AI in use, for buttons and messages. */
export function aiName(config: ModelConfigResponse | null): string {
  return config?.providers.find((p) => p.id === config.active_provider)?.name ?? 'your AI';
}

/** What a card offers: get the program, sign in, use this one, or nothing (it is in use). */
export function cardState(s: AiStatus): 'missing' | 'sign-in' | 'use' | 'in-use' {
  if (!s.installed) return 'missing';
  if (!s.signed_in) return 'sign-in';
  return s.active ? 'in-use' : 'use';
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
