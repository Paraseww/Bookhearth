import {
  BookMetadata,
  Chapter,
  VoiceInfo,
  CastMembersResponse,
  ModelConfigResponse,
  StudySummary,
  BookStatusResponse,
} from './types';

// In browser, relative URL calls the same origin (http://localhost:8000)
const API_BASE = '';

export async function uploadPdf(file: File): Promise<{ success: boolean; book: BookMetadata; chapters: Chapter[] }> {
  const formData = new FormData();
  formData.append('file', file);

  const res = await fetch(`${API_BASE}/api/upload`, {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
    throw new Error(err.detail || 'Upload failed');
  }

  const data = await res.json();
  const book = data.book || {};
  if (!book.id && book.book_id) {
    book.id = book.book_id;
  }
  return {
    success: data.success,
    book: book,
    chapters: data.chapters || [],
  };
}

export async function refineMetadata(bookId: string): Promise<any> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/refine-metadata`, {
    method: 'POST',
  });
  if (!res.ok) throw new Error('Failed to refine metadata');
  return res.json();
}

export async function cleanScript(bookId: string, chapterId: string): Promise<{ clean_script: string; original_word_count: number; cleaned_word_count: number }> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/chapters/${chapterId}/clean-script`, {
    method: 'POST',
  });
  if (!res.ok) throw new Error('Failed to clean narration script');
  return res.json();
}

export async function getSummary(bookId: string, chapterId: string): Promise<StudySummary> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/chapters/${chapterId}/summary`, {
    method: 'POST',
  });
  if (!res.ok) throw new Error('Failed to generate summary');
  return res.json();
}

export async function getCastAssignment(bookId: string, chapterId: string): Promise<CastMembersResponse> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/chapters/${chapterId}/cast-assignment`);
  if (!res.ok) throw new Error('Failed to get cast assignments');
  return res.json();
}

export async function synthesizeChapter(
  bookId: string,
  chapterId: string,
  voice: string = 'en-US-ChristopherNeural',
  speed: number = 1.0
): Promise<{ audio_url: string; filename: string; cached: boolean; estimated_duration_seconds?: number }> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/chapters/${chapterId}/synthesize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ voice, speed, use_clean_script: true }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Synthesis failed' }));
    throw new Error(err.detail || 'Failed to synthesize chapter');
  }
  return res.json();
}

export async function cinematicSynthesize(
  bookId: string,
  chapterId: string,
  voiceOverrides: Record<string, string> = {},
  speed: number = 1.0,
  narratorVoice: string = 'en-US-ChristopherNeural'
): Promise<{ audio_url: string; filename: string; cached: boolean; characters_count: number; total_dialogue_turns: number }> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/chapters/${chapterId}/cinematic-synthesize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      narrator_voice: narratorVoice,
      voice_overrides: voiceOverrides,
      speed: speed,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Cinematic synthesis failed' }));
    throw new Error(err.detail || 'Failed to synthesize cinematic drama');
  }
  return res.json();
}

export async function getVoices(): Promise<VoiceInfo[]> {
  const res = await fetch(`${API_BASE}/api/voices`);
  if (!res.ok) throw new Error('Failed to fetch voices');
  const data = await res.json();
  return data.voices || [];
}

export async function getModelConfig(): Promise<ModelConfigResponse> {
  const res = await fetch(`${API_BASE}/api/llm/status`);
  if (!res.ok) throw new Error('Failed to fetch model configuration');
  return res.json();
}

export async function updateModelConfig(provider: string, model: string): Promise<ModelConfigResponse> {
  const res = await fetch(`${API_BASE}/api/settings/model`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, model }),
  });
  if (!res.ok) throw new Error('Failed to switch AI model');
  return res.json();
}

export async function verifyConnection(provider: string, model?: string): Promise<{ success: boolean; latency_ms?: number; message: string }> {
  const res = await fetch(`${API_BASE}/api/settings/verify`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, model }),
  });
  if (!res.ok) throw new Error('Connection test failed');
  return res.json();
}

export async function setApiKey(provider: string, apiKey: string): Promise<any> {
  const res = await fetch(`${API_BASE}/api/settings/api-key`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, api_key: apiKey }),
  });
  if (!res.ok) throw new Error('Failed to set API key');
  return res.json();
}

export async function connectAccount(
  provider: string,
  accountName?: string,
  authToken?: string
): Promise<{ success: boolean; status: ModelConfigResponse }> {
  const res = await fetch(`${API_BASE}/api/settings/account/connect`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, account_name: accountName, auth_token: authToken }),
  });
  if (!res.ok) throw new Error('Failed to connect account');
  return res.json();
}

export async function disconnectAccount(
  provider: string
): Promise<{ success: boolean; status: ModelConfigResponse }> {
  const res = await fetch(`${API_BASE}/api/settings/account/disconnect`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider }),
  });
  if (!res.ok) throw new Error('Failed to disconnect account');
  return res.json();
}

export async function enhanceChapterLayout(
  bookId: string,
  chapterId: string
): Promise<{ chapter_id: string; enhanced_layout_text: string; cached: boolean; engine: string }> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/chapters/${chapterId}/enhance-layout`, {
    method: 'POST',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to enhance chapter layout' }));
    throw new Error(err.detail || 'Failed to enhance chapter layout');
  }
  return res.json();
}

export async function getBookStatus(bookId: string): Promise<BookStatusResponse> {
  const res = await fetch(`${API_BASE}/api/books/${bookId}/status`);
  if (!res.ok) throw new Error('Failed to fetch book status');
  return res.json();
}

export function getAudioStreamUrl(filename: string): string {
  if (filename.startsWith('http://') || filename.startsWith('https://') || filename.startsWith('/api/')) {
    return filename;
  }
  return `/api/audio/${filename}`;
}
