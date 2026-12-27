from pydantic import BaseModel, Field
from typing import Any, Dict, List, Literal, Optional

class Chapter(BaseModel):
    id: str
    index: int
    title: str
    start_page: int
    end_page: int
    word_count: int
    estimated_listening_minutes: float
    preview_text: str
    text: Optional[str] = None
    clean_script: Optional[str] = None
    enhanced_layout_text: Optional[str] = None
    chapter_number: Optional[int] = None
    images: Optional[List[str]] = Field(default_factory=list)
    extraction_status: str = "queued"  # "queued", "extracting", "ready"
    # "front" (cover, contents, acknowledgments), "chapter" (narrated) or "back" (index, notes)
    kind: str = "chapter"
    # Heading lines used to cut the extracted text exactly at the chapter's edges.
    start_marker: Optional[str] = None
    end_marker: Optional[str] = None
    # Some pages are scanned (no text inside), so extraction uses OCR and takes longer.
    needs_ocr: bool = False
    # Extraction problems found in the text (quality_check), fixes applied to it, and lost text.
    issues: List[Dict[str, Any]] = Field(default_factory=list)
    fixes: List[Dict[str, Any]] = Field(default_factory=list)
    too_short: bool = False
    # EPUB books: the chapter's own HTML, cleaned (no book CSS), one entry per block, for the reader.
    html_blocks: Optional[List[str]] = None
    # PDF books: the height (points) of the book's small letters on these pages, so pictures cut from
    # them show their letters at the reader's text size. None for EPUBs and scans.
    body_x_pt: Optional[float] = None

class BookMetadata(BaseModel):
    book_id: str
    filename: str
    title: str
    subtitle: Optional[str] = ""
    author: Optional[str] = "Unknown"
    genre: Optional[str] = "General"
    description: Optional[str] = ""
    total_pages: int
    total_chapters: int
    # How the chapters were found: "bookmarks", "headings", "ai" or "page-blocks"
    structure_method: Optional[str] = None
    # True once Claude has read the cover for the author (done once per book)
    details_checked: bool = False
    # "pdf" or "epub": where the chapters and their text come from
    format: str = "pdf"

class BookStatusResponse(BaseModel):
    book_id: str
    total_chapters: int
    ready_chapters: int
    is_complete: bool
    chapters_status: Dict[str, str]

class UploadResponse(BaseModel):
    success: bool
    book: BookMetadata
    chapters: List[Chapter]

class RefineMetadataResponse(BaseModel):
    title: str
    subtitle: Optional[str] = ""
    author: Optional[str] = "Unknown"
    genre: Optional[str] = "General"
    one_sentence_description: Optional[str] = ""
    ai_enhanced: bool = False
    provider: Optional[str] = None
    model: Optional[str] = None
    error: Optional[str] = None

class CleanScriptResponse(BaseModel):
    clean_script: str
    original_word_count: int
    cleaned_word_count: int
    ai_enhanced: bool = False
    provider: Optional[str] = None
    model: Optional[str] = None
    message: Optional[str] = None
    error: Optional[str] = None

class EnhancedLayoutResponse(BaseModel):
    chapter_id: str
    enhanced_layout_text: str
    cached: bool = False
    engine: str = "Docling Layout Engine"
    issues: List[Dict[str, Any]] = Field(default_factory=list)
    fixes: List[Dict[str, Any]] = Field(default_factory=list)
    too_short: bool = False
    # EPUB books: the chapter's own HTML, cleaned (no book CSS), one entry per block, for the reader.
    html_blocks: Optional[List[str]] = None
    # PDF books: the height (points) of the book's small letters on these pages, so pictures cut from
    # them show their letters at the reader's text size. None for EPUBs and scans.
    body_x_pt: Optional[float] = None

class AgentStepState(BaseModel):
    status: str  # "waiting", "running", "done" or "failed"
    error: Optional[str] = None

class PlanRest(BaseModel):
    """AI work waits for the reader's plan."""
    ai: str
    until: float  # Unix seconds
    known: bool  # the plan itself gave the time
    reason: str = "limit"  # or "account": it cannot be used (signed out, the paid plan ended); or "unreachable"

class AgentState(BaseModel):
    """The book agent's progress on one chapter (steps extract, find, fix, script, voices)."""
    steps: Dict[str, AgentStepState]
    rules_version: str
    resting: Optional[PlanRest] = None  # this chapter's AI work waits for the plan

class FixRequest(BaseModel):
    issue_ids: List[str] = Field(default_factory=list)
    all: bool = False
    use_ai: bool = False

class ChapterSummaryResponse(BaseModel):
    quick_summary: str
    key_takeaways: List[str]
    discussion_question: Optional[str] = ""
    ai_enhanced: bool = False
    provider: Optional[str] = None
    model: Optional[str] = None
    error: Optional[str] = None

class CastCharacter(BaseModel):
    name: str
    gender: str = "neutral"

class DialogueSegment(BaseModel):
    speaker: str
    gender: Optional[str] = "neutral"
    text: str

class CastingResponse(BaseModel):
    characters: List[CastCharacter]
    segments: List[DialogueSegment]
    ai_enhanced: bool = False
    provider: Optional[str] = None
    model: Optional[str] = None
    error: Optional[str] = None

# ==============================================================
# OpenMaus-Style Multi-Provider Model Configuration Schemas
# ==============================================================

class ModelProviderInfo(BaseModel):
    id: str
    name: str
    vendor: str
    category: str
    status: str  # "needs_setup", "sign_in_required", "connected", "not_installed"
    configured: bool
    is_active: bool
    default_base_url: str
    default_model: str
    popular_models: List[str]
    auth_url: str
    description: str
    account_summary: Optional[str] = None
    connected_account: Optional[str] = None
    auth_method: Optional[str] = "api_key"  # "api_key" or "cli" (subscription sign-in)
    installed: Optional[bool] = None  # "cli" providers: is the program on this computer
    plan: Optional[str] = None  # "cli" providers: the subscription plan, when signed in

class ModelConfigResponse(BaseModel):
    active_provider: str
    active_model: str
    active_base_url: str
    configured: bool
    set_up: bool = False  # an AI was chosen here: the reader's books stay open even when it cannot be used
    problem: Optional[str] = None  # why it cannot help now (``UniversalAIGateway.problem``)
    until: Optional[float] = None
    providers: List[ModelProviderInfo]

class ClaudeAccountInfo(BaseModel):
    signed_in: bool = False
    plan: Optional[str] = None
    email: Optional[str] = None

class ClaudeEngineStatus(BaseModel):
    """Claude Code on this computer: is it installed, which account is chosen, who is signed in."""
    installed: bool
    # The account the person chose: "system" (already on this computer), "app" (signed in
    # from inside the app) or None (not chosen yet).
    selected: Optional[str] = None
    signed_in: bool  # the chosen account is signed in
    plan: Optional[str] = None
    account: Optional[str] = None  # email of the chosen account
    via: Optional[str] = None
    install_url: str
    active: bool = False  # Claude is the AI engine in use
    refused: bool = False  # the company did not accept this account the last time
    system: ClaudeAccountInfo = Field(default_factory=ClaudeAccountInfo)
    app: ClaudeAccountInfo = Field(default_factory=ClaudeAccountInfo)

class ClaudeUseRequest(BaseModel):
    account: str = Field(..., pattern="^(system|app)$")

class ClaudeLoginState(BaseModel):
    phase: str  # idle | starting | waiting | succeeded | failed | cancelled | expired
    flow_id: Optional[str] = None
    authorization_url: Optional[str] = None
    expires_at: Optional[float] = None
    message: str = ""

class LoginCodeRequest(BaseModel):
    code: str = Field(..., min_length=8, max_length=1024)

class AiAccountStatus(BaseModel):
    """An AI's program on this computer: is it there, is the reader signed in, is it the AI in use."""
    installed: bool
    signed_in: bool
    active: bool = False
    refused: bool = False  # the company did not accept this account the last time

class GrokStatus(AiAccountStatus):
    plan: Optional[str] = None  # "Free" cannot be used

class ChatGptLoginRequest(BaseModel):
    confirm: bool
    device: bool = False  # type a short code on OpenAI's page (when the browser can't come back to Echo)

class ChatGptLoginState(ClaudeLoginState):
    user_code: Optional[str] = None

class ConfirmRequest(BaseModel):
    confirm: bool

class SignOutRequest(ConfirmRequest):
    again: bool = False  # only to sign in again: the reader's books stay open

class AiProgramRequest(ConfirmRequest):
    ai: Literal["claude_code", "chatgpt", "grok", "google"]

class AiProgramState(BaseModel):
    """The download of an AI's own program, for a reader who does not have it."""
    can_download: bool  # Echo has a tested version for this computer
    phase: Literal["idle", "downloading", "checking", "ready", "failed"]
    done_bytes: int
    total_bytes: int
    disk_bytes: int
    seconds_left: Optional[int] = None
    message: str = ""

class AiState(BaseModel):
    configured: bool
    set_up: bool
    problem: Optional[str] = None
    until: Optional[float] = None

class ConnectAccountRequest(BaseModel):
    provider: str
    account_name: Optional[str] = None
    auth_token: Optional[str] = None

class DisconnectAccountRequest(BaseModel):
    provider: str

class UpdateModelConfigRequest(BaseModel):
    provider: str
    model: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None

class VerifyConnectionRequest(BaseModel):
    provider: str
    model: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None

class VerifyConnectionResponse(BaseModel):
    success: bool
    latency_ms: Optional[float] = None
    message: str
    provider: str
    model: str

# Legacy compatibility schemas
class ApiKeyRequest(BaseModel):
    api_key: str
    provider: Optional[str] = "gemini"

class ProviderChangeRequest(BaseModel):
    provider: str

# ==============================================================
# Neural Voice Synthesis Schemas (Chunk 3)
# ==============================================================

class VoiceInfo(BaseModel):
    id: str
    name: str
    gender: str
    locale: str
    style: Optional[str] = ""
    description: Optional[str] = ""

class VoicesResponse(BaseModel):
    voices: List[VoiceInfo]
    default_voice: str

class SynthesizeRequest(BaseModel):
    voice: Optional[str] = "af_heart"
    speed: Optional[float] = Field(1.0, ge=0.5, le=2.0)
    use_clean_script: Optional[bool] = True

class SynthesizeResponse(BaseModel):
    success: bool
    audio_url: str
    # Word timings for read-along highlighting.
    words_url: Optional[str] = None
    filename: str
    cached: bool
    voice: str
    speed: float
    file_size_bytes: int
    estimated_duration_seconds: float
    chapter_id: str
    book_id: str
    error: Optional[str] = None

# ==============================================================
# Cinematic Multi-Voice Drama Schemas (Chunk 5)
# ==============================================================

class CharacterVoiceAssignment(BaseModel):
    character_name: str
    gender: str
    voice_id: str
    voice_name: str

class CastCharacterAssignment(CharacterVoiceAssignment):
    line_count: int = 0
    sample_line: Optional[str] = None

class CastAssignmentResponse(BaseModel):
    book_id: str
    chapter_id: str
    narrator_voice: str
    total_segments: int
    characters: List[CastCharacterAssignment]
    segments: List[DialogueSegment]
    available_voices: List[VoiceInfo]

class CinematicSynthesizeRequest(BaseModel):
    narrator_voice: Optional[str] = "af_heart"
    speed: Optional[float] = Field(1.0, ge=0.5, le=2.0)
    voice_overrides: Optional[Dict[str, str]] = None  # character_name -> voice_id

class CinematicSynthesizeResponse(BaseModel):
    success: bool
    audio_url: str
    words_url: Optional[str] = None
    filename: str
    cached: bool
    mode: str = "cinematic"
    speed: float
    file_size_bytes: int
    estimated_duration_seconds: float
    chapter_id: str
    book_id: str
    character_voices: Dict[str, str]
    total_dialogue_turns: int
    characters_count: int
    error: Optional[str] = None




class ListenRequest(BaseModel):
    voice: Optional[str] = None
    mode: Literal["narrator", "cinematic"] = "narrator"  # ignored since 2026-12-17: quotes follow the reader's character-voices setting
    voice_overrides: Dict[str, str] = Field(default_factory=dict)
    from_snippet: str = ""
    from_fraction: float = 0
    # The words to start at inside that paragraph, from the word where the voice stopped (resume there).
    from_sentence: str = Field(default="", max_length=200)
    next_chapter_id: Optional[str] = None


class ListenResponse(BaseModel):
    session_id: str
    start_unit: int
    unit_count: int
    start_fraction: float
    # Character voices are on their way: nothing is read until they come (the reader says so meanwhile).
    waiting_for_voices: bool = False
    # Roughly how many seconds until they are ready, while waiting (shown as "about 2 more minutes").
    voices_eta_s: Optional[int] = None


class PartInfo(BaseModel):
    n: int
    audio_url: str
    words: List[List[Any]]
    start_ms: int
    duration_ms: int
    last: bool
