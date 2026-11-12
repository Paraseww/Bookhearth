export interface BookMetadata {
  id?: string;
  book_id?: string;
  filename: string;
  title: string;
  author?: string;
  subtitle?: string;
  genre?: string;
  description?: string;
  one_sentence_description?: string;
  total_pages: number;
  total_chapters: number;
  file_size_mb?: number;
}

export interface Chapter {
  id: string;
  index?: number;
  chapter_number?: number;
  book_id?: string;
  title: string;
  start_page: number;
  end_page: number;
  word_count: number;
  estimated_listening_minutes?: number;
  preview_text: string;
  text?: string;
  clean_script?: string;
  cleaned_text?: string;
  enhanced_layout_text?: string;
  images?: string[];
  is_front_matter?: boolean;
  extraction_status?: 'queued' | 'extracting' | 'ready';
}

export interface BookStatusResponse {
  book_id: string;
  total_chapters: number;
  ready_chapters: number;
  is_complete: boolean;
  chapters_status: Record<string, 'queued' | 'extracting' | 'ready'>;
}

export interface VoiceInfo {
  id: string;
  name: string;
  gender: string;
  locale: string;
  style: string;
  description: string;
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
  account_summary?: string;
  connected_account?: string;
  auth_method?: 'account' | 'api_key';
}

export interface ModelConfigResponse {
  active_provider: string;
  active_model: string;
  active_base_url?: string;
  configured: boolean;
  providers: ModelProviderInfo[];
}

export interface StudySummary {
  quick_summary: string;
  key_takeaways: string[];
  discussion_question?: string;
}

export interface CharacterVoiceAssignment {
  character_name: string;
  gender: string;
  voice_id: string;
  voice_name: string;
  line_count?: number;
  sample_line?: string;
}

export interface DialogueSegment {
  speaker: string;
  gender?: string;
  text: string;
}

export interface CastMembersResponse {
  book_id: string;
  chapter_id: string;
  narrator_voice: string;
  total_segments: number;
  characters: CharacterVoiceAssignment[];
  segments?: DialogueSegment[];
}
