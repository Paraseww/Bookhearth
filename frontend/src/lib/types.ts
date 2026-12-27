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
  /** 'pdf' or 'epub'. EPUB page numbers are section numbers and are never shown. */
  format?: 'pdf' | 'epub';
  total_pages: number;
  total_chapters: number;
  /** How the chapters were found: 'bookmarks' | 'headings' | 'ai' | 'page-blocks'. */
  structure_method?: string | null;
  /** True once Claude has read the cover for the author (the backend does it once per book). */
  details_checked?: boolean;
}

/** 'front' = cover, contents, acknowledgments; 'chapter' = narrated; 'back' = index, notes. */
export type ChapterKind = 'front' | 'chapter' | 'back';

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
  kind?: ChapterKind | null;
  /** Some pages are scanned (no text inside): extraction reads them with OCR and takes longer. */
  needs_ocr?: boolean;
  /** Extraction problems found in the text, marked in the reader. */
  issues?: ChapterIssue[];
  /** Fixes applied to the text (can be undone). */
  fixes?: ChapterFix[];
  /** Much less text than the pages should hold: some text could not be read. */
  too_short?: boolean;
  /** EPUB books: the chapter's own HTML, cleaned on the server (no book CSS), one entry per block. */
  html_blocks?: string[] | null;
  /** PDF books: height (pt) of the book's small letters, so cut pictures match the reader's text size. */
  body_x_pt?: number | null;
}

export interface ChapterIssue {
  id: string;
  code: string;
  /** "free": fixed by rules, no AI. "ai": needs AI. */
  kind: 'free' | 'ai';
  block: number;
  /** The exact text the problem covers. */
  anchor: string;
  /** An AI fix is ready: applying it is instant. */
  prepared: boolean;
}

export interface ChapterFix {
  id: string;
  code: string;
  by: 'free' | 'ai';
  /** The start of the fixed text, used to place the "Fixed" mark. */
  anchor: string;
}

/** A chapter after fixes were applied, undone or prepared. */
export type ChapterFixResponse = Chapter & {
  fix_error?: string | null;
  /** Extract again: whether more text was found, and how ("plain" or "ocr"). */
  extract_improved?: boolean;
  extract_engine?: string | null;
};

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
  status: string; // 'connected' | 'needs_setup' | 'sign_in_required' | 'not_installed'
  configured: boolean;
  is_active: boolean;
  default_base_url: string;
  default_model: string;
  popular_models: string[];
  auth_url: string;
  description: string;
  account_summary?: string | null;
  connected_account?: string | null;
  /** 'cli' = sign in with a subscription; 'api_key' = key set in .env. */
  auth_method?: string | null;
  installed?: boolean | null;
  plan?: string | null;
}

/** State of a running sign-in (Claude, ChatGPT, Gemini or Grok). */
export interface AiLoginState {
  phase: 'idle' | 'starting' | 'waiting' | 'succeeded' | 'failed' | 'cancelled' | 'expired';
  flow_id?: string | null;
  authorization_url?: string | null;
  expires_at?: number | null;
  message: string;
  /** ChatGPT's code way only: the code to type on OpenAI's page. */
  user_code?: string | null;
}

/** ChatGPT, Gemini or Grok. */
export interface AiAccountStatus {
  installed: boolean;
  signed_in: boolean;
  /** It is the AI in use. */
  active: boolean;
  /** The company did not accept this account the last time. */
  refused?: boolean;
  /** Grok only. */
  plan?: string | null;
}

export interface AiUsage {
  today: { calls: number };
  week: { calls: number };
}

export interface ClaudeAccountInfo {
  signed_in: boolean;
  plan?: string | null;
  email?: string | null;
}

export type ClaudeAccountChoice = 'app';

export interface ClaudeEngineStatus {
  installed: boolean;
  /** The account the person chose, or null when none is chosen yet. */
  selected?: ClaudeAccountChoice | null;
  /** The chosen account is signed in. */
  signed_in: boolean;
  plan?: string | null;
  /** Email of the chosen account. */
  account?: string | null;
  via?: string | null;
  install_url: string;
  /** Claude is the AI engine in use. */
  active: boolean;
  /** Anthropic did not accept this account the last time. */
  refused?: boolean;
  system?: ClaudeAccountInfo;
  app: ClaudeAccountInfo;
}

export type AiProblemKind = 'missing' | 'signed-out' | 'unreachable' | 'no-plan' | 'refused' | 'limit';

export interface ModelConfigResponse {
  active_provider: string;
  active_model: string;
  active_base_url: string;
  configured: boolean;
  /** An AI was chosen here before: the reader's books stay open even when it cannot be used now. */
  set_up?: boolean;
  /** Why it cannot help now, and until when (Unix seconds) if that is known. */
  problem?: AiProblemKind | null;
  until?: number | null;
  providers: ModelProviderInfo[];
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

export interface EnhancedLayoutResponse {
  chapter_id: string;
  enhanced_layout_text: string;
  cached: boolean;
  engine: string;
  issues?: ChapterIssue[];
  fixes?: ChapterFix[];
  too_short?: boolean;
  /** EPUB books: the chapter's own HTML, cleaned on the server, one entry per block. */
  html_blocks?: string[] | null;
  /** PDF books: height (pt) of the book's small letters, so cut pictures match the reader's text size. */
  body_x_pt?: number | null;
}

export interface SynthesizeResponse {
  success: boolean;
  audio_url: string;
  /** When each word is spoken, for read-along highlighting. */
  words_url?: string | null;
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
  words_url?: string | null;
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

export interface ListenStartResponse {
  session_id: string;
  start_unit: number;
  unit_count: number;
  start_fraction: number;
  /** Character voices are on their way: nothing is read until they come. */
  waiting_for_voices?: boolean;
  /** Roughly how many seconds until the character voices are ready (while waiting). */
  voices_eta_s?: number | null;
}
