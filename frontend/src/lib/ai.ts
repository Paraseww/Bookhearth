import type { ModelConfigResponse } from './types';

/** The AIs a reader can choose. Each works on the reader's own plan, through that company's own program. */
export type AiId = 'claude_code' | 'chatgpt' | 'google' | 'grok';
export const AI_IDS: readonly AiId[] = ['claude_code', 'chatgpt', 'google', 'grok'];

export interface AiStatus {
  installed: boolean;
  signed_in: boolean;
  active: boolean;
  /** Claude and Grok only: "free", "pro", "max"…, null when the account names none. */
  plan?: string | null;
  /** The company did not accept this account the last time. */
  refused?: boolean;
}

export const AI_NAMES: Record<AiId, string> = { claude_code: 'Claude', chatgpt: 'ChatGPT', google: 'Gemini', grok: 'Grok' };

/** The name of the AI in use, for buttons and messages. */
export function aiName(config: ModelConfigResponse | null): string {
  return config?.providers.find((p) => p.id === config.active_provider)?.name ?? 'your AI';
}

/** The words on the button that opens "Your AI". */
export function aiButtonLabel(config: ModelConfigResponse | null): string {
  return config && !config.configured ? 'Check your AI' : `Your AI: ${aiName(config)}`;
}

/** What a card offers: get the program, sign in, another account (a free Claude or Grok plan cannot be used), use this one,
 * or nothing (it is in use). */
export function cardState(s: AiStatus): 'missing' | 'sign-in' | 'free-plan' | 'refused' | 'use' | 'in-use' {
  if (!s.installed) return 'missing';
  if (!s.signed_in) return 'sign-in';
  if (s.plan !== undefined && ['', 'free'].includes((s.plan ?? '').toLowerCase())) return 'free-plan';
  if (s.refused) return 'refused';
  return s.active ? 'in-use' : 'use';
}

export const FREE_PLAN: Partial<Record<AiId, string>> = {
  claude_code: 'This Claude account has no paid plan. Claude needs one to work in Echo, such as Pro or Max.',
  grok: 'This Grok account has no paid plan. Grok needs SuperGrok or SuperGrok Heavy to work in Echo.',
};

/** What a reader should know before signing in. */
export const BEFORE_SIGN_IN: Partial<Record<AiId, string>> = {
  google:
    'Google may use what Echo sends, also text from your books, to improve its AI, and people at Google may read it. You can turn this off in the settings of Google’s Antigravity app.',
};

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
export const grokSignInLink = (value: string | null | undefined) =>
  httpsLink(value, (host) => host === 'accounts.x.ai' || host === 'auth.x.ai');
export const googleSignInLink = (value: string | null | undefined) => httpsLink(value, (host) => host === 'accounts.google.com');

/** The download of an AI's own program, for a reader who does not have it. */
export interface AiProgramState {
  /** Echo can get it for this computer. */
  can_download: boolean;
  phase: 'idle' | 'downloading' | 'checking' | 'ready' | 'failed';
  done_bytes: number;
  total_bytes: number;
  disk_bytes: number;
  seconds_left: number | null;
  message: string;
}

const tens = (bytes: number) => Math.round(bytes / 1e7) * 10;

export function downloadOffer(s: AiProgramState): string {
  const disk = s.disk_bytes > s.total_bytes ? ` It takes about ${tens(s.disk_bytes)} MB on your computer.` : '';
  return `One-time download, about ${tens(s.total_bytes)} MB.${disk}`;
}

export function downloadLine(s: AiProgramState): string {
  if (s.phase === 'checking') return 'Checking the download…';
  const far = `${Math.floor(s.done_bytes / 1e6)} of ${Math.floor(s.total_bytes / 1e6)} MB`;
  if (s.seconds_left === null) return far;
  const minutes = Math.ceil(s.seconds_left / 60);
  return `${far}, ${s.seconds_left < 55 ? 'less than a minute' : `about ${minutes} minute${minutes === 1 ? '' : 's'}`} left`;
}
