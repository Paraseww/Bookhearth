import type { AiState } from './ai';
import type { ShelfChapter } from './profileBooks';
import type { Word } from './readalong';
import type { BookReading } from './readingSync';
import type { AgentState } from './agent';
import type { AiId, AiProgramState } from './ai';
import type { BookCharacter } from './characters';
import type { PartInfo } from './listenStream.ts';
import type { Progress } from './achievements';
import type { Profile } from './profile';
import type {
  AiAccountStatus,
  BookDetailResponse,
  BookMetadata,
  BookStatusResponse,
  Chapter,
  ChapterFixResponse,
  ClaudeEngineStatus,
  AiLoginState,
  AiUsage,
  EnhancedLayoutResponse,
  ListenStartResponse,
  ModelConfigResponse,
  RefineMetadataResponse,
  StudySummary,
  SynthesizeResponse,
  UploadResponse,
  VoiceInfo,
} from './types';

/**
 * Base URL of the FastAPI backend.
 *
 * - `next dev` (port 3000): set NEXT_PUBLIC_API_BASE_URL=http://localhost:<backend port>
 *   (see frontend/.env.example), because the dev server does not proxy /api.
 * - Exported build served by FastAPI (e.g. :8090 here, :8080 by default): leave it empty so requests go
 *   to the same origin.
 */
const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? '').replace(/\/$/, '');

function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

/** Extracts a human-readable message from a FastAPI error body. */
function extractDetail(body: unknown): string | null {
  if (!body || typeof body !== 'object') return null;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    // FastAPI 422: [{loc: [...], msg: '...', type: '...'}]
    const msgs = detail
      .map((d) => {
        if (d && typeof d === 'object' && 'msg' in d) {
          const item = d as { msg?: unknown; loc?: unknown };
          const loc = Array.isArray(item.loc) ? item.loc.filter((l) => l !== 'body').join('.') : '';
          const msg = String(item.msg ?? '');
          return loc ? `${loc}: ${msg}` : msg;
        }
        return typeof d === 'string' ? d : '';
      })
      .filter(Boolean);
    return msgs.length ? msgs.join('; ') : null;
  }
  return null;
}

/** The exact message the backend sends (HTTP 409) when no AI is connected. */
export const AI_REQUIRED_DETAIL = 'Choose your AI to use Bookhearth.';

export function isAiRequiredError(status: number, detail: string | null): boolean {
  return status === 409 && detail === AI_REQUIRED_DETAIL;
}

let aiRequiredHandler: (() => void) | null = null;

/** Registers the function called when any request finds that the AI is no longer connected. */
export function setAiRequiredHandler(handler: (() => void) | null): void {
  aiRequiredHandler = handler;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), { ...init, credentials: 'include' });
  if (!res.ok) {
    let detail: string | null = null;
    try {
      detail = extractDetail(await res.json());
    } catch {
      // Non-JSON error body
    }
    if (isAiRequiredError(res.status, detail)) aiRequiredHandler?.();
    throw new Error(detail || res.statusText || `Request failed (${res.status})`);
  }
  return (await res.json()) as T;
}

function postJson<T>(path: string, body?: unknown): Promise<T> {
  if (body === undefined) {
    return request<T>(path, { method: 'POST' });
  }
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

type RawBook = Omit<BookMetadata, 'id' | 'book_id'> & { id?: string; book_id?: string };

/** Guarantees both `id` and `book_id` are set on a book from the backend. */
export function normalizeBook(raw: RawBook): BookMetadata {
  const id = raw.id ?? raw.book_id ?? '';
  return { ...raw, id, book_id: raw.book_id ?? id };
}

function bookPath(bookId: string, chapterId?: string): string {
  const base = `/api/books/${encodeURIComponent(bookId)}`;
  return chapterId ? `${base}/chapters/${encodeURIComponent(chapterId)}` : base;
}

/** An equation picture of a book (see lib/formulas.ts); the browser sends the session cookie. */
export function formulaUrl(bookId: string, name: string): string {
  return apiUrl(`${bookPath(bookId)}/formulas/${encodeURIComponent(name)}`);
}

export async function uploadPdf(file: File): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append('file', file);
  const data = await request<{ success: boolean; book: RawBook; chapters?: Chapter[] }>('/api/upload', {
    method: 'POST',
    body: formData,
  });
  return {
    success: data.success,
    book: normalizeBook(data.book),
    chapters: data.chapters || [],
  };
}

export async function listBooks(): Promise<BookMetadata[]> {
  const data = await request<RawBook[]>('/api/books');
  return Array.isArray(data) ? data.map(normalizeBook) : [];
}

/** Removes a book and its files from the library (the backend answers 204 No Content). */
export async function deleteBook(bookId: string): Promise<void> {
  const res = await fetch(apiUrl(bookPath(bookId)), { method: 'DELETE', credentials: 'include' });
  if (!res.ok && res.status !== 404) {
    let detail: string | null = null;
    try {
      detail = extractDetail(await res.json());
    } catch {
      // Non-JSON error body
    }
    throw new Error(detail || res.statusText || `Request failed (${res.status})`);
  }
}

/** One chapter as the server has it now (for fields the book listing leaves out, like `body_x_pt`). */
export function getChapter(bookId: string, chapterId: string): Promise<Chapter> {
  return request<Chapter>(bookPath(bookId, chapterId));
}

export async function getBook(bookId: string): Promise<BookDetailResponse> {
  const data = await request<{ book: RawBook; chapters?: Chapter[] }>(bookPath(bookId));
  return { book: normalizeBook(data.book), chapters: data.chapters || [] };
}

export function refineMetadata(bookId: string): Promise<RefineMetadataResponse> {
  return postJson<RefineMetadataResponse>(`${bookPath(bookId)}/refine-metadata`);
}


export function getSummary(bookId: string, chapterId: string): Promise<StudySummary> {
  return postJson<StudySummary>(`${bookPath(bookId, chapterId)}/summary`);
}

/** The chapter's saved summary (no Claude), or null when none was made yet. */
export async function getSavedSummary(bookId: string, chapterId: string): Promise<StudySummary | null> {
  const res = await fetch(apiUrl(`${bookPath(bookId, chapterId)}/summary`), { credentials: 'include' });
  if (res.status === 404) return null;
  if (!res.ok) {
    let detail: string | null = null;
    try {
      detail = extractDetail(await res.json());
    } catch {
      // Non-JSON error body
    }
    throw new Error(detail || res.statusText || `Request failed (${res.status})`);
  }
  return (await res.json()) as StudySummary;
}

/** The narrator reads the saved summary and its key points. */
export function synthesizeSummary(bookId: string, chapterId: string, voice: string): Promise<SynthesizeResponse> {
  return postJson<SynthesizeResponse>(`${bookPath(bookId, chapterId)}/summary/synthesize`, { voice });
}


export async function getVoices(): Promise<VoiceInfo[]> {
  const data = await request<{ voices?: VoiceInfo[] }>('/api/voices');
  return data.voices || [];
}

/** `quick`: at once, without asking the AI itself (it may need seconds); an AI that was set up counts as connected. */
export function getModelConfig(quick = false): Promise<ModelConfigResponse> {
  return request<ModelConfigResponse>(`/api/llm/status${quick ? '?quick=true' : ''}`);
}

/** When each word of an audio file is spoken. */
export async function getAudioWords(wordsUrl: string): Promise<Word[]> {
  return (await request<{ words?: Word[] }>(wordsUrl)).words ?? [];
}

/** Is the AI in use connected? Cheap: asked every few seconds while Echo is on screen. */
export function getAiState(): Promise<AiState> {
  return request('/api/settings/ai/state');
}

export function updateModelConfig(provider: string, model: string): Promise<ModelConfigResponse> {
  return postJson<ModelConfigResponse>('/api/settings/model', { provider, model });
}

// --- Sign in with a Claude subscription (through the Claude Code program) ---
// Each write sends a JSON body: the backend refuses these calls without one.

const CLAUDE = '/api/settings/claude';

export function getClaudeStatus(refresh = false): Promise<ClaudeEngineStatus> {
  return request<ClaudeEngineStatus>(`${CLAUDE}${refresh ? '?refresh=true' : ''}`);
}

export function startClaudeLogin(): Promise<AiLoginState> {
  return postJson<AiLoginState>(`${CLAUDE}/login`, { confirm: true });
}

export function getClaudeLoginState(): Promise<AiLoginState> {
  return request<AiLoginState>(`${CLAUDE}/login`);
}

export function submitClaudeLoginCode(code: string): Promise<AiLoginState> {
  return postJson<AiLoginState>(`${CLAUDE}/login/code`, { code });
}

export function cancelClaudeLogin(): Promise<AiLoginState> {
  return postJson<AiLoginState>(`${CLAUDE}/login/cancel`, { confirm: true });
}

/** Signs out your own Claude account. */
/** `again`: only to sign in again, so the shelf stays open meanwhile. */
export function claudeLogout(again = false): Promise<ClaudeEngineStatus> {
  return postJson<ClaudeEngineStatus>(`${CLAUDE}/logout`, { confirm: true, again });
}

/** Uses the account signed in from inside Echo for AI tasks. */
export function activateClaude(): Promise<ClaudeEngineStatus> {
  return postJson<ClaudeEngineStatus>(`${CLAUDE}/use`, { account: 'app' });
}

// --- Sign in with a ChatGPT, Grok or Google account (through that company's own program) ---

const planApi = (url: string) => ({
  status: (refresh = false) => request<AiAccountStatus>(`${url}${refresh ? '?refresh=true' : ''}`),
  /** Starts the sign-in; the program opens its page itself. `withCode` (ChatGPT): the reader types a short code there. */
  start: (withCode = false) => postJson<AiLoginState>(`${url}/login`, { confirm: true, device: withCode }),
  state: () => request<AiLoginState>(`${url}/login`),
  cancel: () => postJson<AiLoginState>(`${url}/login/cancel`, { confirm: true }),
  use: () => postJson<AiAccountStatus>(`${url}/use`, { confirm: true }),
  signOut: (again = false) => postJson<AiAccountStatus>(`${url}/logout`, { confirm: true, again }),
});

export const chatGptApi = planApi('/api/settings/chatgpt');
export const grokApi = planApi('/api/settings/grok');
export const googleApi = {
  ...planApi('/api/settings/google'),
  submitCode: (code: string) => postJson<AiLoginState>('/api/settings/google/login/code', { code }),
};

export function enhanceChapterLayout(bookId: string, chapterId: string): Promise<EnhancedLayoutResponse> {
  return postJson<EnhancedLayoutResponse>(`${bookPath(bookId, chapterId)}/enhance-layout`);
}

/** The reader opened this chapter: the agent prepares it and the next one. */
export function focusAgent(bookId: string, chapterId: string): Promise<AgentState> {
  return postJson<AgentState>(`${bookPath(bookId, chapterId)}/agent/focus`, {});
}

export function getAgentState(bookId: string, chapterId: string): Promise<AgentState> {
  return request<AgentState>(`${bookPath(bookId, chapterId)}/agent`);
}

export function getBookStatus(bookId: string): Promise<BookStatusResponse> {
  return request<BookStatusResponse>(`${bookPath(bookId)}/status`);
}

export function getAudioStreamUrl(filename: string): string {
  if (filename.startsWith('http://') || filename.startsWith('https://') || filename.startsWith('blob:')) {
    return filename;
  }
  if (filename.startsWith('/api/')) {
    return apiUrl(filename);
  }
  return apiUrl(`/api/audio/${encodeURIComponent(filename)}`);
}


/** Fixes chapter problems: chosen ones (`issueIds`) or all (`all`); AI ones only with `useAi`. */
export function applyFixes(
  bookId: string,
  chapterId: string,
  body: { issueIds?: string[]; all?: boolean; useAi?: boolean }
): Promise<ChapterFixResponse> {
  return postJson<ChapterFixResponse>(`${bookPath(bookId, chapterId)}/fixes`, {
    issue_ids: body.issueIds ?? [],
    all: Boolean(body.all),
    use_ai: Boolean(body.useAi),
  });
}


/** Asks AI for the chapter's fixes ahead of time (kept, not applied). */
export function prepareFixes(bookId: string, chapterId: string): Promise<ChapterFixResponse> {
  return postJson<ChapterFixResponse>(`${bookPath(bookId, chapterId)}/fixes/prepare`);
}

/** For a chapter with missing text: tries the other extraction methods (OCR can take minutes). */
export function extractAgain(bookId: string, chapterId: string): Promise<ChapterFixResponse> {
  return postJson<ChapterFixResponse>(`${bookPath(bookId, chapterId)}/extract-again`);
}

/** Merges the browser's copy of where the reader stopped (every book) with the account's; returns all of them. */
export async function syncReading(books: Record<string, BookReading>): Promise<Record<string, BookReading>> {
  const res = await request<{ books: Record<string, BookReading> }>('/api/reading/sync', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ books }),
  });
  return res.books ?? {};
}

/** Saves one book's copy on the account; returns the merged copy. */
export async function putReading(bookId: string, data: BookReading): Promise<BookReading> {
  return request<BookReading>(`/api/reading/${encodeURIComponent(bookId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

/** Starts a listening session: the chapter made in parts from the paragraph at `from_snippet`. */
export function startListening(
  bookId: string,
  chapterId: string,
  body: {
    voice?: string;
    mode: 'narrator' | 'cinematic';
    voice_overrides: Record<string, string>;
    from_snippet: string;
    from_fraction: number;
    next_chapter_id?: string | null;
  },
): Promise<ListenStartResponse> {
  return postJson<ListenStartResponse>(`${bookPath(bookId, chapterId)}/listen`, body);
}

/** One part of a session: null when it is not made yet (ask again); an error with status 404 when the session is gone. */
export async function getPart(sessionId: string, n: number, heardMs: number): Promise<PartInfo | null> {
  const res = await fetch(
    apiUrl(`/api/listen/${encodeURIComponent(sessionId)}/parts/${n}?heard_ms=${Math.max(0, Math.round(heardMs))}`),
    { credentials: 'include' },
  );
  if (res.status === 204) return null;
  if (!res.ok) throw Object.assign(new Error(res.statusText || `Request failed (${res.status})`), { status: res.status });
  return (await res.json()) as PartInfo;
}

/** The bytes of one part's MP3. */
export async function fetchPartAudio(audioUrl: string): Promise<ArrayBuffer> {
  const res = await fetch(apiUrl(audioUrl), { credentials: 'include' });
  if (!res.ok) throw Object.assign(new Error(`Request failed (${res.status})`), { status: res.status });
  return res.arrayBuffer();
}

const PROGRAM = '/api/settings/ai/program';

/** Is Echo getting this AI's own program, and how far is it? */
export function getAiProgram(ai: AiId): Promise<AiProgramState> {
  return request<AiProgramState>(`${PROGRAM}?ai=${ai}`);
}

export function startAiProgram(ai: AiId): Promise<AiProgramState> {
  return postJson<AiProgramState>(`${PROGRAM}/start`, { ai, confirm: true });
}

export function cancelAiProgram(ai: AiId): Promise<AiProgramState> {
  return postJson<AiProgramState>(`${PROGRAM}/cancel`, { ai, confirm: true });
}

/** How much Echo used one AI for this reader. */
export async function getAiUsage(ai: AiId): Promise<AiUsage> {
  return request<AiUsage>(`/api/settings/ai/usage?ai=${ai}`);
}

export async function getProfile(): Promise<Profile> {
  return request<Profile>('/api/profile');
}

export async function saveProfile(change: { name?: string; avatar?: string }): Promise<Profile> {
  return request<Profile>('/api/profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(change),
  });
}

/** The chapters of every book on the shelf (names and lengths), without opening the books. */
export async function getShelfChapters(): Promise<Record<string, ShelfChapter[]>> {
  return request<Record<string, ShelfChapter[]>>('/api/profile/chapters');
}

export async function setFavourite(bookId: string, on: boolean): Promise<Profile> {
  return request<Profile>(`/api/profile/favourites/${encodeURIComponent(bookId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ on }),
  });
}

export async function getAchievements(): Promise<Progress[]> {
  return (await request<{ achievements: Progress[] }>('/api/profile/achievements')).achievements;
}

/** These were shown to the reader. */
export async function seeAchievements(ids: string[]): Promise<Profile> {
  return request<Profile>('/api/profile/achievements/seen', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  });
}

/** The voice played for this long since the last time. Also sent while the window closes. */
export async function addListened(seconds: number): Promise<Profile> {
  return request<Profile>('/api/profile/listened', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ seconds }),
    keepalive: true,
  });
}

/** The space the saved voices take, in bytes. */
export async function getSavedVoices(): Promise<{ bytes: number }> {
  return request<{ bytes: number }>('/api/storage/voices');
}

/** Clears them; the answer is what is left. */
export async function clearSavedVoices(): Promise<{ bytes: number }> {
  return request<{ bytes: number }>('/api/storage/voices', { method: 'DELETE' });
}

/** The reader's Echo choices: prepare chapters automatically, character voices. */
export interface EchoChoices {
  ai_auto: boolean;
  character_voices: boolean;
}

export async function getEchoChoices(): Promise<EchoChoices> {
  return request<EchoChoices>('/api/settings/echo');
}

export async function saveEchoChoices(changes: Partial<EchoChoices>): Promise<EchoChoices> {
  return request<EchoChoices>('/api/settings/echo', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(changes),
  });
}

/** Prepare this chapter with the AI in use now (summary and character voices), even in "only when I ask". */
export async function prepareChapter(bookId: string, chapterId: string): Promise<AgentState> {
  return postJson<AgentState>(`${bookPath(bookId, chapterId)}/agent/prepare`, {});
}

/** The book's characters with a voice of their own, most heard first. */
export async function getBookCharacters(bookId: string): Promise<BookCharacter[]> {
  return request<BookCharacter[]>(`/api/books/${encodeURIComponent(bookId)}/characters`);
}
