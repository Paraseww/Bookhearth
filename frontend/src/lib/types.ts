// Mirrors backend/app/models.py. Keep these in sync with the Pydantic schemas.

export type ExtractionStatus = 'queued' | 'extracting' | 'ready';

export interface BookMetadata {
  /** Canonical id from the backend (16-char hex content hash). */
  book_id: string;
  /** Alias of book_id, guaranteed by normalizeBook() in api.ts. */
  id: string;
  filename: string;
  title: string;
  author?: string | null;
  subtitle?: string | null;
  genre?: string | null;
  description?: string | null;
  one_sentence_description?: string | null;
  total_pages: number;
  total_chapters: number;
}

export interface Chapter {
  id: string;
  index: number;
  title: string;
  start_page: number;
  end_page: number;
  word_count: number;
  estimated_listening_minutes: number;
  preview_text: string;
  text?: string | null;
  clean_script?: string | null;
  enhanced_layout_text?: string | null;
  chapter_number?: number | null;
  images?: string[] | null;
  extraction_status: ExtractionStatus;
}

export interface UploadResponse {
  success: boolean;
  book: BookMetadata;
  chapters: Chapter[];
}

export interface BookDetailResponse {
  book: BookMetadata;
  chapters: Chapter[];
}

export interface BookStatusResponse {
  book_id: string;
  total_chapters: number;
  ready_chapters: number;
  is_complete: boolean;
  chapters_status: Record<string, ExtractionStatus>;
}

export interface VoiceInfo {
  id: string;
  name: string;
  gender: string;
  locale: string;
  style?: string | null;
  description?: string | null;
}

export interface ModelProviderInfo {
  id: string;
  name: string;
  vendor: string;
  category: string;
  status: string; // 'connected' | 'needs_setup' | 'sign_in_required'
  configured: boolean;
  is_active: boolean;
  default_base_url: string;
  default_model: string;
  popular_models: string[];
  auth_url: string;
  description: string;
  account_summary?: string | null;
  connected_account?: string | null;
  auth_method?: string | null;
}

export interface ModelConfigResponse {
  active_provider: string;
  active_model: string;
  active_base_url: string;
  configured: boolean;
  providers: ModelProviderInfo[];
}

export interface VerifyConnectionResponse {
  success: boolean;
  latency_ms?: number | null;
  message: string;
  provider: string;
  model: string;
}

export interface ApiKeyResponse {
  success: boolean;
  configured: boolean;
  status: ModelConfigResponse;
}

export interface AccountResponse {
  success: boolean;
  status: ModelConfigResponse;
}

export interface StudySummary {
  quick_summary: string;
  key_takeaways: string[];
  discussion_question?: string | null;
  ai_enhanced?: boolean;
  provider?: string | null;
  model?: string | null;
  error?: string | null;
}

export interface RefineMetadataResponse {
  title: string;
  subtitle?: string | null;
  author?: string | null;
  genre?: string | null;
  one_sentence_description?: string | null;
  ai_enhanced: boolean;
  provider?: string | null;
  model?: string | null;
  error?: string | null;
}

export interface CleanScriptResponse {
  clean_script: string;
  original_word_count: number;
  cleaned_word_count: number;
  ai_enhanced: boolean;
  provider?: string | null;
  model?: string | null;
  message?: string | null;
  error?: string | null;
}

export interface EnhancedLayoutResponse {
  chapter_id: string;
  enhanced_layout_text: string;
  cached: boolean;
  engine: string;
}

export interface SynthesizeResponse {
  success: boolean;
  audio_url: string;
  filename: string;
  cached: boolean;
  voice: string;
  speed: number;
  file_size_bytes: number;
  estimated_duration_seconds: number;
  chapter_id: string;
  book_id: string;
  error?: string | null;
}

export interface CinematicSynthesizeResponse {
  success: boolean;
  audio_url: string;
  filename: string;
  cached: boolean;
  mode: string;
  speed: number;
  file_size_bytes: number;
  estimated_duration_seconds: number;
  chapter_id: string;
  book_id: string;
  character_voices: Record<string, string>;
  total_dialogue_turns: number;
  characters_count: number;
  error?: string | null;
}

export interface CharacterVoiceAssignment {
  character_name: string;
  gender: string;
  voice_id: string;
  voice_name: string;
}

export interface CastCharacterAssignment extends CharacterVoiceAssignment {
  line_count: number;
  sample_line?: string | null;
}

export interface DialogueSegment {
  speaker: string;
  gender?: string | null;
  text: string;
}

export interface CastAssignmentResponse {
  book_id: string;
  chapter_id: string;
  narrator_voice: string;
  total_segments: number;
  characters: CastCharacterAssignment[];
  segments: DialogueSegment[];
  available_voices: VoiceInfo[];
}
