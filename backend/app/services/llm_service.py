import os
import re
import json
import time
import logging
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

from app.services.claude_code import MODEL_CHOICES as CLAUDE_CODE_MODELS
from app.services.claude_code import ACCOUNT_APP
from app.services.claude_code import ACCOUNTS as CLAUDE_ACCOUNTS
from app.services.claude_code import (AccountRefused, ClaudeCodeEngine, ClaudeCodeError, ContentFilterBlocked,  # noqa: F401
                                      UsageLimitReached, has_paid_plan)
from app.services.codex_engine import DEFAULT_MODEL as CHATGPT_MODEL
from app.services.codex_engine import MODEL_CHOICES as CHATGPT_MODELS
from app.services.codex_engine import NOT_SIGNED_IN as CHATGPT_NOT_SIGNED_IN
from app.services.codex_engine import CodexEngine, CodexError
from app.services.gemini_engine import DEFAULT_MODEL as GOOGLE_MODEL
from app.services.gemini_engine import MODEL_CHOICES as GOOGLE_MODELS
from app.services.gemini_engine import NOT_SIGNED_IN as GOOGLE_NOT_SIGNED_IN
from app.services.gemini_engine import GeminiEngine
from app.services.grok_engine import DEFAULT_MODEL as GROK_MODEL
from app.services.grok_engine import MODEL_CHOICES as GROK_MODELS
from app.services.grok_engine import NEEDS_PAID as GROK_NEEDS_PAID
from app.services.grok_engine import NOT_SIGNED_IN as GROK_NOT_SIGNED_IN
from app.services.grok_engine import GrokEngine

logger = logging.getLogger("ai_gateway")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROJECT_ROOT = os.path.dirname(BASE_DIR)


def env_file_path() -> str:
    """Path of the single writable .env file. Re-read on every call (never cached)."""
    return os.environ.get("ECHO_ENV_FILE") or os.path.join(PROJECT_ROOT, ".env")


def load_env_files() -> None:
    """Load the project .env, then the legacy backend/.env as a read-only fallback.

    Disabled entirely when ECHO_LOAD_DOTENV=0 (used by the test suite).
    """
    if os.environ.get("ECHO_LOAD_DOTENV", "1") == "0":
        return
    load_dotenv(env_file_path())
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)


load_env_files()


def add_usage(total: Dict[str, Any], usage: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Adds one call's usage into ``total`` (numbers are summed; ``calls`` counts the calls)."""
    total["calls"] = total.get("calls", 0) + 1
    for key, value in (usage or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total[key] = total.get(key, 0) + value
    return total


def _safe_json_parse(raw_text: str) -> Optional[Any]:
    """Safely extracts JSON from LLM output, parsing code fences or raw objects."""
    if not raw_text:
        return None
    raw = raw_text.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Strip code block fences
    cleaned = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.IGNORECASE)
    cleaned = re.sub(r'\s*```$', '', cleaned)
    try:
        return json.loads(cleaned.strip())
    except json.JSONDecodeError:
        pass

    # Extract first outer {...} match
    match = re.search(r'(\{[\s\S]*\})', raw)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    return None


# ==============================================================
# LLM output normalisation (models do not always follow the schema)
# ==============================================================

VALID_GENDERS = ("male", "female", "neutral")
NARRATOR = "narrator"


def _as_str(value: Any, default: str = "") -> str:
    """Coerces a JSON value into a plain string."""
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, list):
        parts = [_as_str(v) for v in value]
        return ", ".join(p for p in parts if p)
    return default


def _as_gender(value: Any) -> str:
    g = _as_str(value).lower()
    return g if g in VALID_GENDERS else "neutral"


def _narrator_segment(text: str) -> Dict[str, str]:
    return {"speaker": NARRATOR, "gender": "neutral", "text": text}


def _normalize_cast(data: Any, fallback_text: str = "") -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    """Returns (characters, segments) with only well-formed items.

    characters: [{name: str, gender: male|female|neutral}] (de-duplicated by name, case-insensitive)
    segments:   [{speaker: str, gender, text: str}] (falls back to one narrator segment)
    """
    raw_chars: Any = []
    raw_segs: Any = []
    if isinstance(data, dict):
        raw_chars = data.get("characters") or []
        raw_segs = data.get("segments") or []
    elif isinstance(data, list):
        raw_segs = data

    characters: List[Dict[str, str]] = []
    seen = set()
    if isinstance(raw_chars, list):
        for item in raw_chars:
            if isinstance(item, str):
                name, gender = item.strip(), "neutral"
            elif isinstance(item, dict):
                name, gender = _as_str(item.get("name")), _as_gender(item.get("gender"))
            else:
                continue
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            characters.append({"name": name, "gender": gender})

    segments: List[Dict[str, str]] = []
    if isinstance(raw_segs, list):
        for item in raw_segs:
            if not isinstance(item, dict):
                continue
            text = _as_str(item.get("text"))
            if not text:
                continue
            speaker = _as_str(item.get("speaker")) or NARRATOR
            segments.append({"speaker": speaker, "gender": _as_gender(item.get("gender")), "text": text})

    if not segments and fallback_text:
        segments = [_narrator_segment(fallback_text)]
    return characters, segments


def _normalize_summary(data: Any) -> Optional[Dict[str, Any]]:
    """Coerces summary output to {quick_summary: str, key_takeaways: [str], discussion_question: str}."""
    if not isinstance(data, dict):
        return None
    quick = _as_str(data.get("quick_summary"))
    if not quick:
        return None
    raw_takeaways = data.get("key_takeaways")
    if isinstance(raw_takeaways, list):
        takeaways = [_as_str(t) for t in raw_takeaways]
    elif isinstance(raw_takeaways, str):
        takeaways = [raw_takeaways]
    else:
        takeaways = []
    return {
        "quick_summary": quick,
        "key_takeaways": [t.strip() for t in takeaways if t and t.strip()],
        "discussion_question": _as_str(data.get("discussion_question")),
    }


METADATA_FIELDS = ("title", "subtitle", "author", "genre", "one_sentence_description")


def _normalize_metadata(data: Any, default_title: str, default_author: str) -> Optional[Dict[str, str]]:
    """Coerces metadata output to string fields only."""
    if not isinstance(data, dict) or "title" not in data:
        return None
    out = {field: _as_str(data.get(field)) for field in METADATA_FIELDS}
    out["title"] = out["title"] or default_title
    out["author"] = out["author"] or default_author
    out["genre"] = out["genre"] or "General"
    return out


# ==============================================================
# Model Providers Directory & opt-in Task Routing Matrix
# ==============================================================
# Model IDs checked against the vendors' model docs in Nov 2026.

# Providers with "auth": "cli" run through a program installed on this computer
# (the person signs in to that program with their own subscription). The others
# are API-key providers, configured through .env only.
CLAUDE_CODE = "claude_code"
CHATGPT = "chatgpt"
GROK = "grok"
GOOGLE = "google"  # Gemini on the person's own Google account ("gemini" below takes an API key)
PLAN_AIS = (CHATGPT, GROK, GOOGLE)

POPULAR_PROVIDERS: Dict[str, Dict[str, Any]] = {
    CLAUDE_CODE: {
        "name": "Claude",
        "vendor": "Your Claude subscription, through Claude Code",
        "category": "Sign in with your subscription",
        "auth": "cli",
        "default_base_url": "",
        # Sonnet by default: book tasks are many and plain, and it is gentle on plan limits.
        # "default" means whatever model Claude Code itself is set to.
        "default_model": "sonnet",
        "popular_models": list(CLAUDE_CODE_MODELS),
        "auth_url": "https://claude.com/product/claude-code",
        "env_var": None,
        "description": "Uses the Claude plan you already pay for. Sign in once; no API key needed."
    },
    CHATGPT: {
        "name": "ChatGPT",
        "vendor": "Your ChatGPT plan, through OpenAI's Codex",
        "category": "Sign in with your subscription",
        "auth": "cli",
        "default_base_url": "",
        "default_model": CHATGPT_MODEL,
        "popular_models": list(CHATGPT_MODELS),
        "auth_url": "https://chatgpt.com",
        "env_var": None,
        "description": "Uses the ChatGPT plan you already have. Sign in once; no API key needed."
    },
    GROK: {
        "name": "Grok",
        "vendor": "Your SuperGrok plan, through xAI's Grok program",
        "category": "Sign in with your subscription",
        "auth": "cli",
        "default_base_url": "",
        "default_model": GROK_MODEL,
        "popular_models": list(GROK_MODELS),
        "auth_url": "https://grok.com",
        "env_var": None,
        "description": "Uses the SuperGrok plan you already have. Sign in once; no API key needed."
    },
    GOOGLE: {
        "name": "Gemini",
        "vendor": "Your Google account, through Google's Antigravity program",
        "category": "Sign in with your subscription",
        "auth": "cli",
        "default_base_url": "",
        "default_model": GOOGLE_MODEL,
        "popular_models": list(GOOGLE_MODELS),
        "auth_url": "https://antigravity.google",
        "env_var": None,
        "description": "Uses your own Google account. Sign in once; no API key needed."
    },
    "gemini": {
        "name": "Google Gemini",
        "vendor": "Google AI Studio",
        "category": "Major Frontier Providers",
        "default_base_url": "https://generativelanguage.googleapis.com",
        "default_model": "gemini-3.8-flash",
        "popular_models": [
            "gemini-3.8-flash",
            "gemini-3.6-flash",
            "gemini-3.5-flash-lite"
        ],
        "auth_url": "https://aistudio.google.com/app/apikey",
        "env_var": "GEMINI_API_KEY",
        "description": "Next-gen speed & reasoning with sub-second latency via Google AI Studio"
    },
    "anthropic": {
        "name": "Claude",
        "vendor": "Anthropic",
        "category": "Major Frontier Providers",
        "default_base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-opus-5-5",
        "popular_models": [
            "claude-opus-5-5",
            "claude-sonnet-5-5",
            "claude-haiku-5-5"
        ],
        "auth_url": "https://console.anthropic.com/settings/keys",
        "env_var": "ANTHROPIC_API_KEY",
        "description": "Gold standard for dialogue, character nuance, and literary audio scripts"
    },
    "openai": {
        "name": "ChatGPT",
        "vendor": "OpenAI",
        "category": "Major Frontier Providers",
        "default_base_url": "https://api.openai.com/v1",
        "default_model": "gpt-6-luna",
        "popular_models": [
            "gpt-6-luna",
            "gpt-6.1-terra",
            "gpt-6.1-sol"
        ],
        "auth_url": "https://platform.openai.com/api-keys",
        "env_var": "OPENAI_API_KEY",
        "description": "Industry standard general-purpose intelligence and reasoning"
    },
    "groq": {
        "name": "Groq",
        "vendor": "Groq Cloud",
        "category": "High-Speed Inference",
        "default_base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "popular_models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
            "openai/gpt-oss-120b"
        ],
        "auth_url": "https://console.groq.com/keys",
        "env_var": "GROQ_API_KEY",
        "description": "Ultra-fast inference (500+ tokens/sec) for instantaneous script cleaning"
    },
    "deepseek": {
        "name": "DeepSeek",
        "vendor": "DeepSeek AI",
        "category": "Major Frontier Providers",
        "default_base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-flash",
        "popular_models": [
            "deepseek-flash",
            "deepseek-v4-pro"
        ],
        "auth_url": "https://platform.deepseek.com/api_keys",
        "env_var": "DEEPSEEK_API_KEY",
        "description": "Exceptional reasoning and language quality at fraction-of-a-cent pricing"
    }
}

FALLBACK_PROVIDER = "gemini"

# Task-to-model mapping. Only used when ECHO_TASK_ROUTING=1; every model here
# must be listed in the provider's popular_models (enforced in resolve_model_for_task).
TASK_MODEL_ROUTING: Dict[str, Dict[str, str]] = {
    CLAUDE_CODE: {
        "default": "sonnet",
        "structure_detection": "haiku",
        "script_doctor": "sonnet",
        "voice_casting": "sonnet",
        "summary": "haiku",
    },
    CHATGPT: {"default": CHATGPT_MODEL},
    GROK: {"default": GROK_MODEL},
    GOOGLE: {"default": GOOGLE_MODEL},
    "gemini": {
        "default": "gemini-3.8-flash",
        "structure_detection": "gemini-3.5-flash-lite",
        "script_doctor": "gemini-3.8-flash",
        "voice_casting": "gemini-3.8-flash",
        "summary": "gemini-3.5-flash-lite",
    },
    "anthropic": {
        "default": "claude-opus-5-5",
        "structure_detection": "claude-haiku-5-5",
        "script_doctor": "claude-sonnet-5-5",
        "voice_casting": "claude-sonnet-5-5",
        "summary": "claude-haiku-5-5",
    },
    "openai": {
        "default": "gpt-6-luna",
        "structure_detection": "gpt-6-luna",
        "script_doctor": "gpt-6.1-terra",
        "voice_casting": "gpt-6.1-terra",
        "summary": "gpt-6-luna",
    },
    "groq": {
        "default": "llama-3.3-70b-versatile",
        "structure_detection": "llama-3.1-8b-instant",
        "script_doctor": "llama-3.3-70b-versatile",
        "voice_casting": "llama-3.3-70b-versatile",
        "summary": "llama-3.1-8b-instant",
    },
    "deepseek": {
        "default": "deepseek-flash",
        "structure_detection": "deepseek-flash",
        "script_doctor": "deepseek-flash",
        "voice_casting": "deepseek-v4-pro",
        "summary": "deepseek-flash",
    },
}


def is_cli_provider(provider_id: str) -> bool:
    return POPULAR_PROVIDERS.get(provider_id, {}).get("auth") == "cli"

# What ChatGPT (and Grok and Gemini, tested with the same lines) needs to be told besides the shared rules (rules.md), by task and start of the request. Kept apart from
# rules.md so Claude's work, and the chapters it already prepared, stay as they are. Measured 2026-12-23: without the
# first note it leaves "alternatives" empty, so no word fix counts as proven.
CHATGPT_NOTES: Tuple[Tuple[str, str, str], ...] = (
    ("fix", "Reply type: PROPOSE",
     'Always fill "alternatives" for a change: name the other words you considered for the spot, even ones you '
     "rejected (at least one). Never leave it empty."),
    ("guide", "",
     'In "characters", list one person once. When the story also calls them by a role or a family word ("the '
     'Director", "her father"), that is not another character: use their name, and say the role in the description.'),
    ("voices", "",
     'Words shouted, murmured or called out by a crowd or by several people together are "narrator": never make a '
     "crowd or a group a character. A single person who speaks is a character even when only their role is given "
     '("the official", "the page"). Before listing a new character, check the known characters: a shorter, longer or '
     "titled form of a known name is that same character when the story shows it. One person has one name in your "
     'whole answer, also when some lines call them by a role or a family word ("the Director", "her father").'),
)

CLAUDE_NEEDS_PAID = "Claude needs a paid plan, such as Pro or Max, to work in Bookhearth."
ACCOUNT_CHECK_S = 60.0  # an account that cannot be used is looked at again this often (it uses nothing)
REST_UNKNOWN_S = 30 * 60.0  # a reached limit that does not say when it resets: tried again after this long
CUSTOM_BASE_URL_NEEDS_KEY = "Provide the API key together with a custom base URL"
ACCOUNT_SIGN_IN_UNSUPPORTED = "Account sign-in is not supported; paste an API key"
OWN_CLAUDE_ONLY = "Sign in to your own Claude account."

# Chunk sizes (characters) for long chapters.
SCRIPT_CHUNK_CHARS = 8000
CAST_CHUNK_CHARS = 10000
SUMMARY_SINGLE_PASS_CHARS = 200000  # about 70,000 tokens: read whole, in one request (tested at 147,000 letters)
SUMMARY_MAP_CHUNK_CHARS = 75000
SUMMARY_WORDS_AROUND_BYTES = 4000  # room for the instructions, where an AI's program takes only so many bytes
LLM_PARALLELISM = 3
# Extraction repair: at most this many paragraphs per AI call, and a fixed paragraph may
# differ from the original by at most this share of its words (else it is rejected).
REPAIR_BATCH = 40
REPAIR_MAX_DRIFT = 0.15

# Shared HTTP client (connection pooling) and per-key Gemini SDK clients.
_HTTP_CLIENT = httpx.Client(timeout=60.0)
_GENAI_CLIENTS: Dict[str, Any] = {}
_GENAI_LOCK = threading.Lock()


def _get_genai_client(api_key: str):
    with _GENAI_LOCK:
        client = _GENAI_CLIENTS.get(api_key)
        if client is None:
            from google import genai
            client = genai.Client(api_key=api_key)
            _GENAI_CLIENTS[api_key] = client
        return client


def _normalize_url(url: Optional[str]) -> str:
    return (url or "").strip().rstrip("/").lower()


def _validate_base_url(url: str) -> None:
    """Allows https:// anywhere, and http:// only for localhost / 127.0.0.1."""
    parsed = urlparse(url.strip())
    if not parsed.netloc or not parsed.hostname:
        raise ValueError("Base URL must be an absolute http(s) URL")
    if parsed.scheme == "https":
        return
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
        return
    raise ValueError("Base URL must use https:// (http:// is only allowed for localhost)")


def _has_control_chars(value: str) -> bool:
    return any(ch in value for ch in ("\n", "\r", "\0"))


# ==============================================================
# Universal Multi-Provider AI Gateway
# ==============================================================

class UniversalAIGateway:
    """
    Universal Model Gateway supporting frontier APIs, high-speed inference
    providers (Groq), and OpenAI-compatible endpoints.
    """

    def __init__(
        self,
        env_file: Optional[str] = None,
        claude_code: Optional[ClaudeCodeEngine] = None,
        *,
        codex: Optional[CodexEngine] = None,
        grok: Optional[GrokEngine] = None,
        google: Optional[GeminiEngine] = None,
        saved: Optional[Dict[str, Any]] = None,
        save: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self._env_file = env_file
        self.claude_code = claude_code or ClaudeCodeEngine()
        self.codex = codex or CodexEngine()
        self.grok = grok or GrokEngine()
        self.google = google or GeminiEngine()
        # provider -> (until, the plan gave that time, "limit" or "account"): its AI work waits
        self._rests: Dict[str, Tuple[float, bool, str]] = {}
        # provider -> "signed-out" or "refused": its last answer was "not this account", so it is never called connected
        self._refused: Dict[str, str] = {}
        self._set_up = False  # an AI was chosen here and not signed out since: the reader keeps their books
        self.settled_sign_ins: set = set()  # sign-ins already followed by a choice (routers/settings.py)
        # Per-user mode (``save`` given): one person's own Claude, ChatGPT, Grok or Gemini only. Nothing is read from
        # or written to the shared .env; the choice lives in that person's account record.
        self._save = save
        self.api_keys: Dict[str, str] = {}
        self.connected_accounts: Dict[str, str] = {}
        self.auth_methods: Dict[str, str] = {}
        if save is not None:
            saved = saved or {}
            info = POPULAR_PROVIDERS[CLAUDE_CODE]
            self.active_provider_id = CLAUDE_CODE
            model = (saved.get("model") or "").strip()
            self._claude_model = model if model in info["popular_models"] else info["default_model"]
            self.active_model = self._claude_model
            self.active_base_url = ""
            if saved.get("provider") in PLAN_AIS:  # only ever saved when the person chose it
                self.active_provider_id = saved["provider"]
                self.active_model = POPULAR_PROVIDERS[self.active_provider_id]["default_model"]
            if saved.get("claude_account") == ACCOUNT_APP:
                self.claude_code.select_account(ACCOUNT_APP)
            self._set_up = bool(saved.get("set_up", self.active_provider_id != CLAUDE_CODE or self.claude_code.account))
            return
        # Which Claude account the person chose ("system" or "app"); never guessed.
        saved_account = os.getenv("ECHO_CLAUDE_ACCOUNT", "").strip().lower()
        if self.claude_code.account is None and saved_account in CLAUDE_ACCOUNTS:
            self.claude_code.select_account(saved_account)
        # Active provider & model
        self.active_provider_id = os.getenv("AI_PROVIDER", FALLBACK_PROVIDER).lower().strip()
        if self.active_provider_id not in POPULAR_PROVIDERS:
            logger.warning(f"Unknown AI_PROVIDER '{self.active_provider_id}', using '{FALLBACK_PROVIDER}'")
            self.active_provider_id = FALLBACK_PROVIDER

        default_info = POPULAR_PROVIDERS[self.active_provider_id]
        self.active_model = os.getenv("AI_MODEL", default_info["default_model"]).strip()
        self.active_base_url = os.getenv("AI_BASE_URL", default_info["default_base_url"]).strip()

        # API keys per provider; account names are display labels only.
        self._load_keys_from_env()

    @property
    def per_user(self) -> bool:
        """True for one person's own gateway (choices saved to their account, not .env)."""
        return self._save is not None

    @staticmethod
    def _is_valid_key(key: Optional[str]) -> bool:
        """Strict validation rejecting empty, truncated, mock, or placeholder keys."""
        if not key or not isinstance(key, str):
            return False
        k = key.strip()
        if len(k) <= 8 or _has_control_chars(k):
            return False
        lower_k = k.lower()
        if any(bad in lower_k for bad in ["mock", "dummy", "test_mock", "your_", "placeholder", "xxx"]):
            return False
        return True

    def _load_keys_from_env(self):
        for pid, pdata in POPULAR_PROVIDERS.items():
            env_name = pdata.get("env_var")
            if env_name:
                key_val = os.getenv(env_name, "").strip()
                if self._is_valid_key(key_val):
                    self.api_keys[pid] = key_val
                    self.auth_methods[pid] = "api_key"

            # *_ACCOUNT is only a display label; it never authenticates anything.
            acc_val = os.getenv(f"{pid.upper()}_ACCOUNT", "").strip()
            if acc_val:
                self.connected_accounts[pid] = acc_val

        custom_key = os.getenv("AI_API_KEY", "").strip()
        if self._is_valid_key(custom_key):
            self.api_keys[self.active_provider_id] = custom_key

    @property
    def model_name(self) -> str:
        return self.active_model

    @staticmethod
    def _require_provider(provider: Optional[str]) -> str:
        pid = (provider or "").lower().strip()
        if pid not in POPULAR_PROVIDERS:
            raise ValueError(f"Unsupported provider '{provider}'")
        return pid

    def _allowed_base_url(self, pid: str) -> str:
        """The only base URL a stored key for ``pid`` may be sent to."""
        if pid == self.active_provider_id and self.active_base_url:
            return self.active_base_url
        return POPULAR_PROVIDERS[pid]["default_base_url"]

    def _base_url_allowed(self, pid: str, url: str) -> bool:
        """True if a stored key for ``pid`` may be sent to ``url`` (vendor default or the trusted active URL)."""
        target = _normalize_url(url)
        return target in (
            _normalize_url(POPULAR_PROVIDERS[pid]["default_base_url"]),
            _normalize_url(self._allowed_base_url(pid)),
        )

    def resolve_model_for_task(self, task: str = "default", provider_id: Optional[str] = None) -> str:
        """
        Returns the model to use for ``task``.

        The user's chosen model always wins. Per-task routing is opt-in
        (ECHO_TASK_ROUTING=1), only applies when the user kept the provider's
        default model, and only ever routes to that provider's popular_models.
        """
        pid = (provider_id or self.active_provider_id).lower().strip()
        pinfo = POPULAR_PROVIDERS.get(pid, POPULAR_PROVIDERS[FALLBACK_PROVIDER])
        default_model = pinfo["default_model"]
        chosen = self.active_model if (pid == self.active_provider_id and self.active_model) else default_model

        if os.environ.get("ECHO_TASK_ROUTING") != "1" or chosen != default_model:
            return chosen

        routed = TASK_MODEL_ROUTING.get(pid, {}).get(task)
        if routed and routed in pinfo["popular_models"]:
            logger.info(f"[Model Router] Routed task '{task}' on '{pid}' -> {routed}")
            return routed
        return chosen

    def is_configured(self) -> bool:
        return self.provider_ready(self.active_provider_id)

    def resting(self) -> Optional[Dict[str, Any]]:
        """``{ai, until, known, reason}`` while AI work must wait: the plan in use is at its limit (``known``: the plan
        itself gave the time), or the account cannot be used (signed out, the paid plan ended)."""
        pid = self.active_provider_id
        until, known, reason = self._rests.get(pid, (0.0, False, "limit"))
        if until <= time.time():
            if not self.per_user or self.is_configured():
                return None
            until, known, reason = self._rests[pid] = (
                time.time() + ACCOUNT_CHECK_S, False, "unreachable" if self.problem()[0] == "unreachable" else "account")
        return {"ai": self.ai_name, "until": until, "known": known, "reason": reason}

    def refused(self, provider_id: str) -> bool:
        """The company did not accept this account the last time, though its sign-in is still on the computer."""
        return provider_id in self._refused

    def works(self) -> bool:
        """What the reader is told: the AI in use is connected. (``is_configured``: it can at least be tried.)"""
        return self.is_configured() and not self.refused(self.active_provider_id)

    def problem(self) -> Tuple[Optional[str], Optional[float]]:
        """Why the AI in use cannot help now, so that the reader gets the right hint, and until when if that is known:
        "missing" (the program), "signed-out", "unreachable" (nobody could be asked), "no-plan", "refused", "limit"."""
        pid = self.active_provider_id
        if not is_cli_provider(pid):
            return (None if self.works() else "signed-out"), None
        engine = self._cli_engine(pid)
        if not engine.is_installed():
            return "missing", None
        if not engine.status()["signed_in"]:
            return ("unreachable" if engine.unsure else "signed-out"), None
        if not engine.is_ready():
            return "no-plan", None
        if pid in self._refused:
            return self._refused[pid], None
        until, known, reason = self._rests.get(pid, (0.0, False, ""))
        if reason == "limit" and until > time.time():
            return "limit", until if known else None
        full = getattr(engine, "full_until", None)
        return ("limit", full) if full and full > time.time() else (None, None)

    def keep_books_open(self) -> None:
        """Signed out only to sign in again: the shelf stays open meanwhile."""
        self._set_up = True
        self._persist_to_env(self.active_provider_id)

    def may_use_echo(self) -> bool:
        """An AI works, or one was set up here and not signed out since: when a plan ends, the reader keeps reading
        and listening to their books."""
        return self._set_up or self.is_configured()

    def provider_ready(self, provider_id: str) -> bool:
        """True when ``provider_id`` can answer: signed in (subscription) or has a key."""
        if is_cli_provider(provider_id):
            return self._cli_engine(provider_id).is_ready()
        return self._is_valid_key(self.get_api_key(provider_id))

    def _cli_engine(self, provider_id: str) -> Union[ClaudeCodeEngine, CodexEngine]:
        """The program that answers for a subscription provider."""
        return {CHATGPT: self.codex, GROK: self.grok, GOOGLE: self.google}.get(provider_id, self.claude_code)

    def _last_cli_usage(self) -> Optional[Dict[str, Any]]:
        """Usage of this thread's last call on the subscription in use (None for a key provider)."""
        pid = self.active_provider_id
        return self._cli_engine(pid).last_usage if is_cli_provider(pid) else None

    @property
    def ai_name(self) -> str:
        """The AI in use, as people know it ("Claude", "ChatGPT", "Grok", "Gemini")."""
        return POPULAR_PROVIDERS[self.active_provider_id]["name"]

    def use_chatgpt(self) -> Dict[str, Any]:
        """Makes the person's own ChatGPT plan the AI in use. The others stay signed in, just unused."""
        if not self.codex.status(force=True)["signed_in"]:
            raise CodexError(CHATGPT_NOT_SIGNED_IN)
        return self._use(CHATGPT)

    def use_grok(self) -> Dict[str, Any]:
        """Makes the person's own Grok plan the AI in use: a paid one, as for Claude."""
        status = self.grok.status(force=True)
        if not status["signed_in"]:
            raise CodexError(GROK_NOT_SIGNED_IN)
        if not has_paid_plan(status["plan"]):
            raise CodexError(GROK_NEEDS_PAID)
        return self._use(GROK)

    def use_google(self) -> Dict[str, Any]:
        """Makes Gemini, on the person's own Google account (free or paid), the AI in use."""
        if not self.google.status(force=True)["signed_in"]:
            raise CodexError(GOOGLE_NOT_SIGNED_IN)
        return self._use(GOOGLE)

    def _use(self, provider_id: str) -> Dict[str, Any]:
        self._refused.pop(provider_id, None)
        self._rests.pop(provider_id, None)  # chosen (again): it may be another account by now
        self._set_up = True
        return self.update_model_config(provider=provider_id)

    def use_claude_subscription(self, account: str) -> Dict[str, Any]:
        """Makes the chosen, signed-in Claude account the active AI engine.

        ``account`` is "system" (the sign-in already on this computer) or "app"
        (a sign-in made from inside the app).
        """
        if account not in CLAUDE_ACCOUNTS:
            raise ValueError("Choose which Claude account to use")
        if self._save is not None and account != ACCOUNT_APP:
            raise ValueError(OWN_CLAUDE_ONLY)
        status = self.claude_code.account_status(account, force=True)
        if not status["signed_in"]:
            raise ClaudeCodeError("That Claude account is not signed in.")
        if not has_paid_plan(status["plan"]):
            raise ClaudeCodeError(CLAUDE_NEEDS_PAID)
        self._refused.pop(CLAUDE_CODE, None)
        self._rests.pop(CLAUDE_CODE, None)  # chosen (again): it may be another account by now
        self._set_up = True
        self.claude_code.select_account(account)
        self._persist_to_env(CLAUDE_CODE, claude_account=account)
        keep_model = self.active_model if self.active_provider_id == CLAUDE_CODE else getattr(self, "_claude_model", None)
        return self.update_model_config(provider=CLAUDE_CODE, model=keep_model)

    def forget_claude_account(self) -> None:
        """Stops using the chosen Claude account. Signs nothing out."""
        self.claude_code.select_account(None)
        if self.active_provider_id == CLAUDE_CODE:
            self._set_up = False
        self._persist_to_env(self.active_provider_id if self.per_user else CLAUDE_CODE, claude_account="")

    def sign_out(self, provider_id: str) -> None:
        """Signs ChatGPT, Grok or Gemini out of Echo (Claude: ``forget_claude_account``)."""
        self._cli_engine(provider_id).logout()
        if self.active_provider_id == provider_id and self.per_user:
            self._set_up = False
            self._persist_to_env(provider_id)

    def get_api_key(self, provider_id: str) -> str:
        return self.api_keys.get(provider_id, "").strip()

    def set_api_key(self, api_key: str, provider_id: Optional[str] = None):
        pid = self._require_provider(provider_id or self.active_provider_id)
        key = (api_key or "").strip()
        if _has_control_chars(key):
            raise ValueError("API key must not contain line breaks")
        if not self._is_valid_key(key):
            raise ValueError("API key looks invalid (empty, too short, or a placeholder)")
        self._persist_to_env(pid, api_key=key)
        self.api_keys[pid] = key
        self.auth_methods[pid] = "api_key"

    def connect_account(self, provider_id: str, account_name: Optional[str] = None, auth_token: Optional[str] = None) -> Dict[str, Any]:
        """Stores an API key (``auth_token``) with an optional display label (``account_name``)."""
        pid = self._require_provider(provider_id)
        token = (auth_token or "").strip()
        if not self._is_valid_key(token):
            raise ValueError(ACCOUNT_SIGN_IN_UNSUPPORTED)
        label = (account_name or "").strip()
        if _has_control_chars(label):
            raise ValueError("Account name must not contain line breaks")

        self._persist_to_env(pid, account=label or None, api_key=token)
        self.api_keys[pid] = token
        self.auth_methods[pid] = "api_key"
        if label:
            self.connected_accounts[pid] = label
        return self.get_status()

    def disconnect_account(self, provider_id: str) -> Dict[str, Any]:
        """Removes the account label for a provider."""
        pid = provider_id.lower().strip()
        self.connected_accounts.pop(pid, None)
        self._remove_account_from_env(pid)
        return self.get_status()

    def set_provider(self, provider_id: str) -> bool:
        pid = provider_id.lower().strip()
        if pid in POPULAR_PROVIDERS:
            self.active_provider_id = pid
            info = POPULAR_PROVIDERS[pid]
            self.active_model = info["default_model"]
            self.active_base_url = info["default_base_url"]
            self._persist_to_env(pid, provider=pid, model=self.active_model, base_url=self.active_base_url)
            return True
        return False

    def update_model_config(self, provider: str, model: Optional[str] = None, api_key: Optional[str] = None, base_url: Optional[str] = None) -> Dict[str, Any]:
        """Switches provider/model. Raises ValueError for invalid input (mapped to HTTP 400)."""
        pid = self._require_provider(provider)
        info = POPULAR_PROVIDERS[pid]

        key = api_key.strip() if api_key is not None else None
        if key is not None and _has_control_chars(key):
            raise ValueError("API key must not contain line breaks")

        new_model = (model or "").strip() or info["default_model"]
        if _has_control_chars(new_model):
            raise ValueError("Model name must not contain line breaks")

        if is_cli_provider(pid):
            if key or (base_url and base_url.strip()):
                raise ValueError(f"{info['name']} uses your subscription sign-in; it takes no API key or base URL")
            if new_model not in info["popular_models"]:
                raise ValueError(f"Unsupported model '{new_model}' for {info['name']}")
            new_base_url = ""
        elif base_url and base_url.strip():
            new_base_url = base_url.strip()
            _validate_base_url(new_base_url)
            if not key and not self._base_url_allowed(pid, new_base_url):
                raise ValueError(CUSTOM_BASE_URL_NEEDS_KEY)
        else:
            new_base_url = info["default_base_url"]

        persist_kwargs: Dict[str, Any] = {
            "provider": pid,
            "model": new_model,
            "base_url": new_base_url,
        }
        if key is not None:
            persist_kwargs["api_key"] = key
        self._persist_to_env(pid, **persist_kwargs)

        self.active_provider_id = pid
        self.active_model = new_model
        self.active_base_url = new_base_url
        if key is not None:
            self.api_keys[pid] = key
            self.auth_methods[pid] = "api_key"

        return self.get_status()

    def _env_path(self) -> str:
        return self._env_file or env_file_path()

    @staticmethod
    def _validate_env_value(key: str, value: str) -> None:
        if _has_control_chars(value):
            raise ValueError(f"Invalid characters in value for {key}")

    def _write_env_lines(self, path: str, lines: List[str]) -> None:
        """Atomically replace the .env file at path with lines."""
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        tmp = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=directory, delete=False, prefix=".env.", suffix=".tmp"
        )
        try:
            with tmp:
                tmp.writelines(lines)
            os.replace(tmp.name, path)
        except BaseException:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass
            raise
        if os.name == "posix":
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass

    @staticmethod
    def _read_env_lines(path: str) -> List[str]:
        if not os.path.exists(path):
            return []
        with open(path, "r", encoding="utf-8") as f:
            return f.readlines()

    @staticmethod
    def _line_key(line: str) -> Optional[str]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            return None
        key = stripped.split("=", 1)[0].strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        return key or None

    def _persist_to_env(self, provider_id: str, **kwargs):
        """Update KEY=value lines in the single writable .env file, preserving everything else.

        In per-user mode the choice goes to ``save`` instead (never to .env)."""
        if self._save is not None:
            if not is_cli_provider(provider_id) or kwargs.get("api_key") or kwargs.get("account"):
                raise ValueError(OWN_CLAUDE_ONLY)
            account = kwargs["claude_account"] if "claude_account" in kwargs else self.claude_code.account
            if provider_id == CLAUDE_CODE and kwargs.get("model"):
                self._claude_model = kwargs["model"]
            # "model" is Claude's, also while another AI is in use, so going back to Claude finds it unchanged.
            self._save({"provider": kwargs.get("provider", self.active_provider_id),
                        "claude_account": account or None, "model": self._claude_model or None, "set_up": self._set_up})
            return
        updates: Dict[str, str] = {}
        if "provider" in kwargs:
            updates["AI_PROVIDER"] = kwargs["provider"]
        if "model" in kwargs:
            updates["AI_MODEL"] = kwargs["model"]
        if "base_url" in kwargs:
            updates["AI_BASE_URL"] = kwargs["base_url"]
        if "account" in kwargs and kwargs["account"]:
            updates[f"{provider_id.upper()}_ACCOUNT"] = kwargs["account"]
        if "claude_account" in kwargs:
            updates["ECHO_CLAUDE_ACCOUNT"] = kwargs["claude_account"] or ""
        if "api_key" in kwargs and kwargs["api_key"] is not None:
            env_var = POPULAR_PROVIDERS.get(provider_id, {}).get("env_var")
            if env_var:
                updates[env_var] = kwargs["api_key"]

        if not updates:
            return
        for k, v in updates.items():
            self._validate_env_value(k, str(v))

        path = self._env_path()
        lines = self._read_env_lines(path)
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"

        remaining = dict(updates)
        new_lines: List[str] = []
        for line in lines:
            key = self._line_key(line)
            if key is not None and key in updates:
                if key in remaining:
                    new_lines.append(f"{key}={remaining.pop(key)}\n")
                # drop duplicate occurrences of an updated key
                continue
            new_lines.append(line)
        for k, v in remaining.items():
            new_lines.append(f"{k}={v}\n")

        try:
            self._write_env_lines(path, new_lines)
        except OSError as e:
            logger.error(f"Error persisting .env to {path}: {e}")

    def _remove_account_from_env(self, provider_id: str):
        target_var = f"{provider_id.upper()}_ACCOUNT"
        path = self._env_path()
        if not os.path.exists(path):
            return
        lines = self._read_env_lines(path)
        new_lines = [line for line in lines if self._line_key(line) != target_var]
        if new_lines != lines:
            try:
                self._write_env_lines(path, new_lines)
            except OSError as e:
                logger.error(f"Error removing {target_var} from {path}: {e}")

    def get_status(self, quick: bool = False) -> Dict[str, Any]:
        """``quick``: for the first screen. Asking the AI programs takes seconds (Gemini's 7), so an AI that was set up
        here is taken as connected; the reader's page asks how it really is right afterwards."""
        quick = quick and self._set_up
        provider_list = []
        for pid, pdata in POPULAR_PROVIDERS.items():
            is_active = (pid == self.active_provider_id)
            if is_cli_provider(pid):
                provider_list.append(self._cli_provider_status(pid, pdata, is_active, quick))
                continue

            has_key = self._is_valid_key(self.get_api_key(pid))
            # The account label is only shown alongside a real key.
            label = self.connected_accounts.get(pid) if has_key else None

            if has_key:
                status = "connected"
                auth_method = "account" if label else "api_key"
                summary = label or "1 key connected"
                account_summary = f"{summary} · Active" if is_active else summary
            elif pid in ["gemini", "anthropic"]:
                status = "sign_in_required"
                auth_method = "api_key"
                account_summary = "Sign-in required"
            else:
                status = "needs_setup"
                auth_method = "api_key"
                account_summary = "Needs setup"

            provider_list.append({
                "id": pid,
                "name": pdata["name"],
                "vendor": pdata["vendor"],
                "category": pdata["category"],
                "status": status,
                "configured": has_key,
                "is_active": is_active,
                "default_base_url": pdata["default_base_url"],
                "default_model": pdata["default_model"],
                "popular_models": pdata["popular_models"],
                "auth_url": pdata["auth_url"],
                "description": pdata["description"],
                "account_summary": account_summary,
                "connected_account": label,
                "auth_method": auth_method
            })

        problem, until = (None, None) if quick else self.problem()
        return {
            "active_provider": self.active_provider_id,
            "active_model": self.active_model,
            "active_base_url": self.active_base_url,
            "configured": quick or self.works(),
            "set_up": self.may_use_echo(),
            "problem": problem,
            "until": until,
            "model": self.active_model,
            "providers": provider_list,
            "available_providers": provider_list
        }

    def _cli_provider_status(self, pid: str, pdata: Dict[str, Any], is_active: bool, quick: bool = False) -> Dict[str, Any]:
        program = self._cli_engine(pid)
        engine = {"installed": program.is_installed(), "signed_in": is_active} if quick else program.status()
        plan = (engine.get("plan") or "").strip()
        plan_label = f"{plan.capitalize()} plan" if plan else "Signed in"
        if engine["signed_in"]:
            status, summary = "connected", plan_label + (" · Active" if is_active else "")
        elif engine["installed"]:
            status = "sign_in_required"
            summary = "Sign-in required" if engine.get("selected") or pid != CLAUDE_CODE else "Choose an account"
        else:
            status = "not_installed"
            summary = "Claude Code is not installed" if pid == CLAUDE_CODE else f"The {pdata['name']} program is not installed"
        return {
            "id": pid,
            "name": pdata["name"],
            "vendor": pdata["vendor"],
            "category": pdata["category"],
            "status": status,
            "configured": engine["signed_in"],
            "is_active": is_active,
            "default_base_url": "",
            "default_model": pdata["default_model"],
            "popular_models": pdata["popular_models"],
            "auth_url": pdata["auth_url"],
            "description": pdata["description"],
            "account_summary": summary,
            "connected_account": engine.get("account") if engine["signed_in"] else None,
            "auth_method": "cli",
            "installed": engine["installed"],
            "plan": plan or None,
        }

    # ==============================================================
    # Universal Model Dispatcher (HTTP / SDK)
    # ==============================================================

    def verify_connection(self, provider: str, model: Optional[str] = None, api_key: Optional[str] = None, base_url: Optional[str] = None) -> Dict[str, Any]:
        """Health-checks a provider. Raises ValueError for an unknown provider or malformed base URL."""
        pid = self._require_provider(provider)
        if self.per_user and not is_cli_provider(pid):
            raise ValueError(OWN_CLAUDE_ONLY)
        pname = POPULAR_PROVIDERS[pid]["name"]
        target_model = (model or "").strip() or (
            self.active_model if pid == self.active_provider_id else POPULAR_PROVIDERS[pid]["default_model"]
        )
        explicit_key = (api_key or "").strip() or None

        def _fail(message: str, latency: Optional[float] = None) -> Dict[str, Any]:
            return {"success": False, "latency_ms": latency, "message": message, "provider": pid, "model": target_model}

        if is_cli_provider(pid):
            if explicit_key or (base_url and base_url.strip()):
                return _fail(f"{pname} uses your subscription sign-in; it takes no API key or base URL.")
            engine = self._cli_engine(pid)
            if not engine.is_installed():
                return _fail("Claude Code is not installed on this computer." if pid == CLAUDE_CODE else engine.NOT_INSTALLED)
            if not engine.status(force=True)["signed_in"]:
                return _fail("No signed-in Claude account is chosen. Choose one in AI settings." if pid == CLAUDE_CODE
                             else engine.NOT_SIGNED_IN)
            t0 = time.time()
            try:
                self._dispatch_completion(pid, target_model, "", "", "You are a health check assistant.",
                                          "Respond with the single word 'OK'.")
            except Exception as e:
                return _fail(f"Connection failed: {e}", round((time.time() - t0) * 1000.0, 1))
            elapsed = round((time.time() - t0) * 1000.0, 1)
            return {"success": True, "latency_ms": elapsed, "provider": pid, "model": target_model,
                    "message": f"{pname} answered in {elapsed}ms."}

        if base_url and base_url.strip():
            target_base_url = base_url.strip()
            _validate_base_url(target_base_url)
            # A stored key is never sent to a caller-supplied host.
            if explicit_key is None and not self._base_url_allowed(pid, target_base_url):
                return _fail(CUSTOM_BASE_URL_NEEDS_KEY)
        else:
            target_base_url = self._allowed_base_url(pid)

        target_key = explicit_key or self.get_api_key(pid)
        if not self._is_valid_key(target_key):
            return _fail(f"Authentication credential is missing or invalid for {pname}. Paste your API key to connect.")

        t0 = time.time()
        try:
            self._dispatch_completion(
                provider_id=pid,
                model=target_model,
                api_key=target_key,
                base_url=target_base_url,
                system_prompt="You are a health check assistant.",
                user_prompt="Respond with the single word 'OK'."
            )
        except Exception as e:
            elapsed = round((time.time() - t0) * 1000.0, 1)
            return _fail(f"Connection failed: {e}", elapsed)

        elapsed = round((time.time() - t0) * 1000.0, 1)
        return {
            "success": True,
            "latency_ms": elapsed,
            "message": f"Successfully connected to {pid} ({target_model}) in {elapsed}ms.",
            "provider": pid,
            "model": target_model
        }

    def _dispatch_completion(
        self,
        provider_id: str,
        model: str,
        api_key: str,
        base_url: str,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
        images: Optional[List[bytes]] = None,
    ) -> str:
        """Dispatches completion request across Claude Code, Gemini, Anthropic, or OpenAI-compatible endpoints."""

        # 0. The person's own Claude, ChatGPT, Grok or Gemini plan, through that company's own program
        if is_cli_provider(provider_id):
            try:
                answer = self._cli_engine(provider_id).complete(system_prompt, user_prompt, model=model,
                                                                json_mode=json_mode, images=images)
            except UsageLimitReached as e:
                known = e.resets_at is not None and e.resets_at > time.time()
                self._rests[provider_id] = (e.resets_at if known else time.time() + REST_UNKNOWN_S, known, "limit")
                raise
            except AccountRefused as e:
                self._refused[provider_id] = "signed-out" if "not signed in" in str(e) else "refused"
                self._rests[provider_id] = (time.time() + REST_UNKNOWN_S, False, "account")
                raise
            except (ClaudeCodeError, CodexError) as e:
                # Words Echo does not know: look at the account itself (the plan may have just ended).
                engine = self._cli_engine(provider_id)
                engine._forget_status()
                if engine.is_installed() and not engine.is_ready() and not engine.unsure:
                    self._refused[provider_id] = "refused"
                    self._rests[provider_id] = (time.time() + REST_UNKNOWN_S, False, "account")
                    raise AccountRefused(str(e)) from e
                raise
            self._rests.pop(provider_id, None)
            self._refused.pop(provider_id, None)
            return answer
        if images:
            raise ValueError("Page images need Claude, ChatGPT, Grok or Gemini.")

        # 1. Google Gemini via google-genai SDK
        if provider_id == "gemini":
            from google.genai import types
            client = _get_genai_client(api_key)
            full_prompt = f"{system_prompt}\n\n{user_prompt}".strip()
            cfg = types.GenerateContentConfig(response_mime_type="application/json") if json_mode else None
            response = client.models.generate_content(
                model=model,
                contents=full_prompt,
                config=cfg
            )
            return response.text.strip() if response.text else ""

        # 2. Anthropic Claude API (no temperature: newer models reject it)
        elif provider_id == "anthropic":
            url = f"{base_url.rstrip('/')}/messages"
            headers = {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json"
            }
            body = {
                "model": model,
                "max_tokens": 4096,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            }
            resp = _HTTP_CLIENT.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
            return "".join(
                block.get("text", "") for block in data.get("content", []) if block.get("type") == "text"
            ).strip()

        # 3. OpenAI-compatible REST (OpenAI, Groq, DeepSeek)
        else:
            url = f"{base_url.rstrip('/')}/chat/completions"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ]
            body: Dict[str, Any] = {
                "model": model,
                "messages": messages,
            }
            # OpenAI's current models are reasoning models that only accept the default temperature.
            if provider_id != "openai":
                body["temperature"] = 0.2
            if json_mode and provider_id in ["openai", "groq", "deepseek"]:
                body["response_format"] = {"type": "json_object"}

            resp = _HTTP_CLIENT.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
            return (data["choices"][0]["message"].get("content") or "").strip()

    def _complete(self, model: str, system_prompt: str, user_prompt: str, json_mode: bool = False,
                  images: Optional[List[bytes]] = None) -> str:
        """Dispatches to the active provider with its stored key and allowed base URL."""
        pid = self.active_provider_id
        extra = {"images": images} if images else {}
        return self._dispatch_completion(
            provider_id=pid,
            model=model,
            api_key=self.get_api_key(pid),
            base_url=self.active_base_url,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_mode=json_mode,
            **extra,
        )

    # ==============================================================
    # Chapter guide and summary check (Claude, ChatGPT, Grok or Gemini; never asked to copy the book's text)
    # ==============================================================

    def _ask(self, task: str, system_prompt: str, user_prompt: str,
             images: Optional[List[bytes]] = None) -> Tuple[str, Dict[str, Any]]:
        """One JSON-reply call with its usage (read in this thread, so parallel calls do not mix)."""
        if self.active_provider_id in PLAN_AIS:
            notes = [note for name, start, note in CHATGPT_NOTES if name == task and user_prompt.startswith(start)]
            system_prompt = "\n\n".join([system_prompt, *notes])
        raw = self._complete(self.resolve_model_for_task(task), system_prompt, user_prompt,
                             json_mode=True, images=images)
        return raw, dict(self._last_cli_usage() or {})

    @staticmethod
    def _read_guide(raw: str, ai_name: str = "Claude") -> Dict[str, Any]:
        data = _safe_json_parse(raw)
        summary = data.get("summary") if isinstance(data, dict) else None
        if not isinstance(summary, str) or not summary.strip():
            raise RuntimeError(f"{ai_name}'s summary of the chapter could not be read.")

        def words(key: str) -> List[str]:
            value = data.get(key)
            return [str(w).strip() for w in value if str(w).strip()] if isinstance(value, list) else []

        from app.services.dialogue.cast import clean_characters

        return {"summary": summary.strip(), "names": words("names"), "terms": words("terms"),
                "characters": clean_characters(data.get("characters"))}

    def make_guide(self, title: str, pages: List[int], pictures: Optional[List[bytes]] = None,
                   text: Optional[str] = None, source: str = "pdf",
                   part: Optional[Tuple[int, int]] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """``({"summary", "names", "terms", "characters"}, usage)`` for these chapter pages, shown as ``pictures``
        (one JPEG per page) or as the PDF's raw ``text``. ``source="book"`` is an EPUB chapter's own
        text (``pages`` is a section number then, so it is not named; ``part`` is ``(i, n)``)."""
        from app.agent.rules import rules_for

        span = f"{pages[0]} to {pages[-1]}" if len(pages) > 1 else str(pages[0])
        if pictures:
            user = f'These pictures are pages {span} of the chapter "{title}". Write the guide.'
        elif source == "book":
            where = f" (part {part[0]} of {part[1]})" if part else ""
            user = f'This is the text of the chapter "{title}"{where}. Write the guide.\n\n{text or ""}'
        else:
            user = f'This is the raw text of pages {span} of the chapter "{title}". Write the guide.\n\n{text or ""}'
        raw, usage = self._ask("guide", rules_for("guide"), user, images=pictures or None)
        return self._read_guide(raw, self.ai_name), usage

    def cast_quotes(self, title: str, known: List[Dict[str, str]], quotes: List[Any], summary: str = "",
                    characters: Sequence[Dict[str, str]] = (),
                    free_voices: Optional[Dict[str, List[Dict[str, str]]]] = None
                    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """``(answer, usage)``: who speaks each numbered quote (``{"characters", "quotes": [{"q", "speaker"}]}``).
        Claude sees each quote with its context and the chapter's summary, and answers only names; it never
        retypes the book."""
        from app.agent.rules import rules_for
        from app.services.dialogue.step import quotes_prompt

        raw, usage = self._ask("voices", rules_for("voices"), quotes_prompt(title, known, quotes, summary, characters, free_voices))
        data = _safe_json_parse(raw)
        if not isinstance(data, dict) or not isinstance(data.get("quotes"), list):
            from app.services.dialogue.step import UnreadableAnswer

            ends = f"{(raw or '')[:300]!r} ... {(raw or '')[-200:]!r}"
            raise UnreadableAnswer(f"{self.ai_name}'s answer about who speaks could not be read ({len(raw or '')} "
                                   f"characters): {ends}")
        return data, usage

    def choose_voice(self, title: str, character: Dict[str, str], reason: str,
                     free_voices: Optional[Dict[str, List[Dict[str, str]]]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """``({"voice": id}, usage)``: Claude chooses again for one character whose first choice broke a guard."""
        from app.agent.rules import rules_for

        who = f"{character['name']} ({character['gender']})"
        if character.get("description"):
            who += f": {character['description']}"
        text = "\n".join([
            f'Chapter: "{title}". One character still needs a voice: {who}.',
            f"Your earlier choice could not be used: {reason}",
            f"Free voices: {json.dumps(free_voices or {}, ensure_ascii=False)}",
            "Choose the free voice of their gender that suits them best: their age first, then their manner.",
            'Reply with JSON only: {"voice": "<id>"}',
        ])
        raw, usage = self._ask("voices", rules_for("voices"), text)
        data = _safe_json_parse(raw)
        return (data if isinstance(data, dict) else {}), usage

    def join_guides(self, title: str, parts: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """One guide from the guides of a long chapter's parts, in order (a short text-only call)."""
        from app.agent.rules import rules_for

        lines = [f'These are guides of the parts of one chapter, "{title}", in order. '
                 "Join them into one guide of the whole chapter."]
        for n, part in enumerate(parts, 1):
            lines.append(f"Part {n}: {part['summary']} Names: {', '.join(part['names'])}. "
                         f"Terms: {', '.join(part['terms'])}.")
        raw, usage = self._ask("guide", rules_for("guide"), "\n".join(lines))
        return self._read_guide(raw, self.ai_name), usage

    def check_against_guide(self, guide: Dict[str, Any], piece: str
                            ) -> Tuple[Optional[List[Dict[str, Any]]], Dict[str, Any]]:
        """``(items, usage)``: Claude's ``[{"quote", "reason", "kind"}]`` for one piece of the chapter
        text, read against the guide. ``items`` is None when the reply could not be read."""
        from app.agent.rules import rules_for

        user = (f"Summary of the chapter: {guide['summary']}\n"
                f"Names: {', '.join(guide.get('names') or [])}\nTerms: {', '.join(guide.get('terms') or [])}\n"
                + (f"The chapter before: {guide['previous']}\n" if guide.get("previous") else "")
                + f"\nPIECE:\n{piece}")
        raw, usage = self._ask("summary_check", rules_for("find"), user)
        data = _safe_json_parse(raw)
        if data is None:
            found = re.search(r"\[[\s\S]*\]", raw or "")
            try:
                data = json.loads(found.group(0)) if found else None
            except ValueError:
                data = None
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), None)
        if not isinstance(data, list):
            return None, usage
        return [d for d in data if isinstance(d, dict)], usage

    # ==============================================================
    # Fixing: propose, blind check, picture fallback (JSON replies; never asked to copy the book)
    # ==============================================================

    @staticmethod
    def _guide_text(guide: Dict[str, Any]) -> str:
        return (f"Summary of the chapter: {guide.get('summary', '')}\n"
                f"Names: {', '.join(guide.get('names') or [])}\nTerms: {', '.join(guide.get('terms') or [])}\n"
                + (f"The chapter before: {guide['previous']}\n" if guide.get("previous") else ""))

    def _fix_reply(self, user: str, images: Optional[List[bytes]] = None
                   ) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any], bool]:
        """``(reply dict or None, usage, blocked)``. Usage-limit and sign-in errors are raised."""
        from app.agent.rules import rules_for

        try:
            raw, usage = self._ask("fix", rules_for("fix"), user, images=images)
        except ContentFilterBlocked:
            # Whatever usage the blocked call left in this thread; empty if the engine recorded none.
            blocked_usage = self._last_cli_usage()
            return None, dict(blocked_usage or {}), True
        data = _safe_json_parse(raw)
        return (data if isinstance(data, dict) else None), usage, False

    def propose(self, spot: Dict[str, Any], context_before: str, context_after: str, guide: Dict[str, Any],
                suspect: str = "") -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """``({wrong, right, proof, alternatives, sure}, usage)`` for one spot. A reply that cannot be
        read (or a blocked one) comes back with ``sure`` False and no ``right`` (``blocked`` True if blocked)."""
        user = (f"Reply type: PROPOSE.\n{self._guide_text(guide)}\nWhy it was marked: {spot.get('reason', '')}\n"
                f"Text before: {context_before}\nSUSPECT: {suspect}\nText after: {context_after}")
        data, usage, blocked = self._fix_reply(user)
        alts = data.get("alternatives") if data else None
        out: Dict[str, Any] = {
            "wrong": str(data.get("wrong") or "") if data else "",
            "right": str(data.get("right") or "") if data else "",
            "proof": str(data.get("proof") or "") if data else "",
            "alternatives": [str(a) for a in alts] if isinstance(alts, list) else [],
            "sure": bool(data and data.get("sure") is True),
        }
        if data is None:
            out["sure"] = False
        if blocked:
            out["blocked"] = True
        return out, usage

    def blind_check(self, sentence_with_blank: str, guide: Dict[str, Any]
                    ) -> Tuple[Optional[str], Dict[str, Any], str]:
        """``(word or None, usage, status)``: the word Claude puts in the blank (it never sees the
        proposal). ``status`` is ``"answered"``, ``"unclear"`` (could not tell or unreadable) or ``"blocked"``."""
        user = f"Reply type: BLIND.\n{self._guide_text(guide)}\nSENTENCE: {sentence_with_blank}"
        data, usage, blocked = self._fix_reply(user)
        word = data.get("word") if data else None
        word = (word.strip() or None) if isinstance(word, str) else None
        return word, usage, "blocked" if blocked else ("answered" if word else "unclear")

    def from_picture(self, spot_text: str, images: List[bytes], guide: Dict[str, Any]
                     ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """``({wrong, right, sure, unclear}, usage)`` from the real page picture(s) of the spot.
        Unreadable or blocked replies come back ``unclear`` (``blocked`` True if blocked)."""
        user = (f"Reply type: PICTURE.\n{self._guide_text(guide)}\n"
                f"TEXT around the mistake: {spot_text}\nThe pictures show it on the page.")
        data, usage, blocked = self._fix_reply(user, images=images)
        out = {"wrong": str((data or {}).get("wrong") or ""), "right": str((data or {}).get("right") or ""),
               "sure": bool(data and data.get("sure") is True),
               "unclear": bool(data is None or data.get("unclear") is True)}
        if blocked:
            out["blocked"] = True
        return out, usage

    def _fix_list_reply(self, user: str, images: Optional[List[bytes]] = None
                        ) -> Tuple[Optional[Dict[str, Dict[str, Any]]], Dict[str, Any], bool]:
        """``({id: answer dict} or None, usage, blocked)`` for a reply that is a list of answers with ids."""
        from app.agent.rules import rules_for

        try:
            raw, usage = self._ask("fix", rules_for("fix"), user, images=images)
        except ContentFilterBlocked:
            blocked_usage = self._last_cli_usage()
            return None, dict(blocked_usage or {}), True
        data = _safe_json_parse(raw)
        if data is None:
            found = re.search(r"\[[\s\S]*\]", raw or "")
            try:
                data = json.loads(found.group(0)) if found else None
            except ValueError:
                data = None
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), None)
        if not isinstance(data, list):
            return None, usage, False
        return {str(d["id"]): d for d in data if isinstance(d, dict) and d.get("id") is not None}, usage, False

    def propose_batch(self, items: List[Dict[str, Any]], guide: Dict[str, Any]
                      ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """``({id: {wrong, right, proof, alternatives, sure}}, usage)`` for up to a dozen spots in one call
        (``items`` are ``{id, reason, before, suspect, after}``). A spot Claude did not answer (or an
        unreadable or blocked reply) comes back ``sure`` False with no ``right`` (``blocked`` True if blocked)."""
        lines = [f"Reply type: PROPOSE_BATCH.\n{self._guide_text(guide)}\nSPOTS:"]
        for it in items:
            lines.append(f"[{it['id']}] Why it was marked: {it.get('reason', '')}\nText before: {it.get('before', '')}\n"
                         f"SUSPECT: {it.get('suspect', '')}\nText after: {it.get('after', '')}")
        data, usage, blocked = self._fix_list_reply("\n".join(lines))
        out: Dict[str, Dict[str, Any]] = {}
        for it in items:
            d = (data or {}).get(str(it["id"]))
            alts = d.get("alternatives") if d else None
            out[str(it["id"])] = {
                "wrong": str(d.get("wrong") or "") if d else "", "right": str(d.get("right") or "") if d else "",
                "proof": str(d.get("proof") or "") if d else "",
                "alternatives": [str(a) for a in alts] if isinstance(alts, list) else [],
                "sure": bool(d and d.get("sure") is True),
                **({"blocked": True} if blocked else {}),
            }
        return out, usage

    def from_picture_batch(self, items: List[Dict[str, Any]], images: List[bytes], guide: Dict[str, Any]
                           ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """``({id: {wrong, right, sure, unclear}}, usage)``: one call with a page's picture(s) and all its
        spots (``items`` are ``{id, text}``). Unknown ids in the reply are ignored; a spot with no
        answer (or an unreadable or blocked reply) is ``unclear`` (``blocked`` True if blocked)."""
        lines = [f"Reply type: PICTURE_BATCH.\n{self._guide_text(guide)}\nSPOTS (the pictures show them on the page):"]
        lines += [f"[{it['id']}] {it.get('text', '')}" for it in items]
        data, usage, blocked = self._fix_list_reply("\n".join(lines), images=images)
        out: Dict[str, Dict[str, Any]] = {}
        for it in items:
            d = (data or {}).get(str(it["id"]))
            out[str(it["id"])] = {
                "wrong": _unmark((d or {}).get("wrong")), "right": _unmark((d or {}).get("right")),
                "sure": bool(d and d.get("sure") is True), "unclear": bool(d is None or d.get("unclear") is True),
                **({"blocked": True} if blocked else {}),
            }
        return out, usage

    def _not_configured_error(self) -> str:
        pid = self.active_provider_id
        if pid in PLAN_AIS:
            return f"{self.ai_name} is not connected. Open your profile and sign in."
        if is_cli_provider(pid):
            return "Claude is not connected. Open your profile and sign in."
        name = POPULAR_PROVIDERS.get(pid, {}).get("name", pid)
        return f"{name} is not configured. Open your profile and sign in."

    # ==============================================================
    # Pillar 1: Metadata Detective
    # ==============================================================

    def refine_book_metadata(self, cover_text: str, default_title: str = "Unknown", default_author: str = "Unknown") -> Dict[str, Any]:
        pid = self.active_provider_id
        routed_model = self.resolve_model_for_task("structure_detection", pid)

        def _fallback(description: str, error: str) -> Dict[str, Any]:
            return {
                "title": default_title,
                "subtitle": "",
                "author": default_author,
                "genre": "General",
                "one_sentence_description": description,
                "ai_enhanced": False,
                "provider": pid,
                "model": routed_model,
                "error": error
            }

        if not self.is_configured():
            return _fallback(
                "Configure an API key in Settings to analyze cover metadata with AI.",
                self._not_configured_error(),
            )

        sys_prompt = "You are an expert library cataloger. Output ONLY valid JSON."
        user_prompt = f"""Inspect this cover and title page text:
---
{cover_text[:4000]}
---
Return ONLY valid JSON with this exact schema:
{{
  "title": "Exact Main Book Title",
  "subtitle": "Subtitle if present (or empty string)",
  "author": "Real Author Name(s) with credentials like Ph.D. if mentioned",
  "genre": "Estimated Book Genre (e.g. Relationships, Science, Fiction, Business)",
  "one_sentence_description": "A punchy 1-sentence summary of what this book is about."
}}"""

        try:
            raw = self._complete(routed_model, sys_prompt, user_prompt, json_mode=True)
        except Exception as e:
            logger.error(f"Metadata refinement failed ({e})")
            return _fallback("", str(e))

        data = _normalize_metadata(_safe_json_parse(raw), default_title, default_author)
        if data is None:
            return _fallback("", "Failed to parse structured JSON from model.")
        data.update({"ai_enhanced": True, "provider": pid, "model": routed_model, "error": None})
        return data

    # ==============================================================
    # Pillar 2: Audio Script Doctor (with Smart Chunking)
    # ==============================================================

    @staticmethod
    def _split_oversized(paragraph: str, max_chunk_chars: int) -> List[str]:
        """Splits one over-long paragraph at sentence (then word) boundaries."""
        pieces: List[str] = []
        current = ""
        for sentence in re.split(r'(?<=[.!?])\s+', paragraph):
            while len(sentence) > max_chunk_chars:
                cut = sentence.rfind(" ", 0, max_chunk_chars)
                cut = cut if cut > 0 else max_chunk_chars
                if current:
                    pieces.append(current)
                    current = ""
                pieces.append(sentence[:cut].strip())
                sentence = sentence[cut:].strip()
            if current and len(current) + len(sentence) + 1 > max_chunk_chars:
                pieces.append(current)
                current = sentence
            else:
                current = f"{current} {sentence}" if current else sentence
        if current:
            pieces.append(current)
        return [p for p in pieces if p]

    def _chunk_text(self, text: str, max_chunk_chars: int = SCRIPT_CHUNK_CHARS) -> List[str]:
        if len(text) <= max_chunk_chars:
            return [text]

        paragraphs: List[str] = []
        for p in text.split("\n\n"):
            if len(p) > max_chunk_chars:
                paragraphs.extend(self._split_oversized(p, max_chunk_chars))
            else:
                paragraphs.append(p)

        chunks: List[str] = []
        current_chunk: List[str] = []
        current_len = 0

        for p in paragraphs:
            p_len = len(p)
            if current_len + p_len + 2 > max_chunk_chars and current_chunk:
                chunks.append("\n\n".join(current_chunk))
                current_chunk = [p]
                current_len = p_len
            else:
                current_chunk.append(p)
                current_len += p_len + 2

        if current_chunk:
            chunks.append("\n\n".join(current_chunk))

        return chunks

    @staticmethod
    def _map_ordered(fn, items: List[Any]) -> List[Any]:
        """Runs fn over items (up to LLM_PARALLELISM at a time), preserving order."""
        if len(items) <= 1:
            return [fn(item) for item in items]
        with ThreadPoolExecutor(max_workers=min(LLM_PARALLELISM, len(items))) as pool:
            return list(pool.map(fn, items))

    def repair_blocks(
        self,
        blocks: List[str],
        context: List[Tuple[str, str]],
        title: str,
        codes: List[List[str]],
    ) -> Dict[str, Any]:
        """Fixes extraction problems in ``blocks`` (paragraphs), never the author's words.

        ``context[i]`` is the (previous, next) paragraph of ``blocks[i]``, shown
        read-only; ``codes[i]`` the problems found in it. Returns ``blocks``
        (same length and order; originals kept where a fix was missing or
        rejected), ``changed`` and ``error``.
        """
        from app.services.quality_check import NAMES

        if not self.is_configured():
            return {"blocks": list(blocks), "changed": 0, "error": self._not_configured_error()}
        model = self.resolve_model_for_task("script_doctor")
        system = "You repair text extracted from a PDF. You never rewrite the author's words."
        rules = (
            "RULES:\n"
            "1. Return every <<<Bn>>> block, in order, each starting with its own <<<Bn>>> line, and nothing else.\n"
            "2. Keep every word of the block in the same order. Add or remove nothing.\n"
            "3. Broken characters: replace them only when the intended character is certain "
            "(cafÃ© -> café); otherwise leave them.\n"
            "4. Words run together / missing space: add the missing space (fromVenus -> from Venus).\n"
            "5. Do not change spelling, grammar, punctuation or style beyond these fixes."
        )

        def _repair(batch: List[int]) -> Tuple[Dict[int, str], Optional[str]]:
            parts = [f"CHAPTER: {title}", ""]
            for n, i in enumerate(batch, 1):
                before, after = context[i]
                problems = ", ".join(NAMES.get(c, c) for c in codes[i])
                if before:
                    parts.append(f"(context, do not return) before B{n}: {before}")
                parts.append(f"Problems in B{n}: {problems}")
                parts.append(f"<<<B{n}>>>\n{blocks[i]}\n<<<END B{n}>>>")
                if after:
                    parts.append(f"(context, do not return) after B{n}: {after}")
                parts.append("")
            parts.append(rules)
            try:
                reply = self._complete(model, system, "\n".join(parts), json_mode=False)
            except Exception as e:
                logger.error(f"Block repair failed: {e}")
                return {}, str(e)
            pieces = re.split(r"^<<<B(\d+)>>>[ \t]*$", reply, flags=re.M)
            found = {}
            for number, body in zip(pieces[1::2], pieces[2::2], strict=False):
                found[int(number)] = re.sub(r"<<<END B\d+>>>", "", body).strip()
            if sorted(found) != list(range(1, len(batch) + 1)):
                return {}, "The AI answer did not match the paragraphs sent; nothing was changed."
            return {i: found[n] for n, i in enumerate(batch, 1)}, None

        indices = list(range(len(blocks)))
        batches = [indices[k:k + REPAIR_BATCH] for k in range(0, len(indices), REPAIR_BATCH)]
        out, changed, errors = list(blocks), 0, []
        for fixed, error in self._map_ordered(_repair, batches):
            if error:
                errors.append(error)
            for i, text in fixed.items():
                words, new_words = len(blocks[i].split()), len(text.split())
                if not text or abs(new_words - words) > REPAIR_MAX_DRIFT * max(1, words):
                    errors.append("A fix changed too many words and was not used.")
                    continue
                if text != blocks[i]:
                    out[i] = text
                    changed += 1
        return {"blocks": out, "changed": changed, "error": "; ".join(dict.fromkeys(errors)) or None}

    def _most_letters(self, text: str) -> int:
        """How many letters of ``text`` fit in one message to the AI in use. Google's program counts bytes: a curly
        quote is 3, and so is every Hindi letter."""
        most = getattr(self._cli_engine(self.active_provider_id), "max_message_bytes", None) if is_cli_provider(self.active_provider_id) else None
        size = len(text.encode("utf-8"))
        if most is None or size <= most - SUMMARY_WORDS_AROUND_BYTES:
            return max(len(text), SUMMARY_SINGLE_PASS_CHARS)
        return int((most - SUMMARY_WORDS_AROUND_BYTES) * len(text) / size * 0.8)  # some parts hold more bytes than others

    def summarize_chapter(self, chapter_title: str, chapter_text: str) -> Dict[str, Any]:
        pid = self.active_provider_id
        routed_model = self.resolve_model_for_task("summary", pid)

        def _fallback(error: str) -> Dict[str, Any]:
            return {
                "quick_summary": "",
                "key_takeaways": [],
                "discussion_question": "",
                "ai_enhanced": False,
                "provider": pid,
                "model": routed_model,
                "error": error
            }

        if not self.is_configured():
            return _fallback(self._not_configured_error())

        source_text = chapter_text
        source_label = "TEXT"
        most = self._most_letters(chapter_text)
        if len(chapter_text) > min(SUMMARY_SINGLE_PASS_CHARS, most):
            # Map step: condense each part into plain-text notes so nothing is cut off.
            parts = self._chunk_text(chapter_text, max_chunk_chars=min(SUMMARY_MAP_CHUNK_CHARS, most))
            notes_sys = "You are a meticulous note taker. Output plain text only, no JSON."

            def _notes(indexed: Tuple[int, str]) -> Optional[str]:
                idx, part = indexed
                prompt = (
                    f"CHAPTER: {chapter_title} (part {idx + 1} of {len(parts)})\n\n"
                    f"TEXT:\n{part}\n\n"
                    "Write concise notes covering every key idea, event and argument in this part."
                )
                try:
                    return self._complete(routed_model, notes_sys, prompt, json_mode=False).strip() or None
                except Exception as e:
                    logger.error(f"Summary map step failed for part {idx + 1}: {e}")
                    return None

            notes = [n for n in self._map_ordered(_notes, list(enumerate(parts))) if n]
            if not notes:
                return _fallback("Failed to summarize any part of this chapter.")
            source_text = "\n\n".join(notes)
            source_label = "NOTES (condensed from the full chapter, in order)"

        sys_prompt = "You are a master study coach. Output ONLY valid JSON."
        user_prompt = f"""Analyze this chapter:
CHAPTER: {chapter_title}
{source_label}:
{source_text}

Return valid JSON with this schema:
{{
  "quick_summary": "An engaging summary in 2-3 short paragraphs, about 250 words (never more than 300), written to be read aloud, covering the main idea, how the chapter develops it and how it ends.",
  "key_takeaways": [
    "First crucial insight, one sentence of at most 20 words",
    "Second crucial insight, one sentence of at most 20 words",
    "Third crucial insight, one sentence of at most 20 words"
  ],
  "discussion_question": "One thought-provoking question to test comprehension."
}}"""

        try:
            raw = self._complete(routed_model, sys_prompt, user_prompt, json_mode=True)
        except Exception as e:
            logger.error(f"Summarize failed: {e}")
            return _fallback(str(e))

        data = _normalize_summary(_safe_json_parse(raw))
        if data is None:
            return _fallback("Failed to parse JSON summary from model.")
        data.update({"ai_enhanced": True, "provider": pid, "model": routed_model, "error": None})
        return data

    def shorten_summary(self, chapter_title: str, summary: str, target_words: int) -> Optional[str]:
        """A summary that came back far too long, rewritten whole at about `target_words`; None when that fails."""
        if not self.is_configured():
            return None
        routed_model = self.resolve_model_for_task("summary", self.active_provider_id)
        sys_prompt = "You are a careful editor. Output plain text only, no JSON, no headings."
        user_prompt = (
            f"CHAPTER: {chapter_title}\n\nSUMMARY:\n{summary}\n\n"
            f"Rewrite this summary in about {target_words} words, in 2-3 short paragraphs to be read aloud. "
            "Keep the main ideas and keep the ending: say how the chapter ends or concludes. Add nothing new."
        )
        try:
            text = self._complete(routed_model, sys_prompt, user_prompt, json_mode=False).strip()
        except Exception as e:
            logger.error(f"Shortening the summary failed: {e}")
            return None
        return text or None

    # ==============================================================
    # Pillar 3: Casting Director
    # ==============================================================

def _unmark(value: Any) -> str:
    """A picture answer's text without the ``>> ... <<`` that marks the spot, which Claude sometimes copies."""
    text = str(value or "").strip()
    if text.startswith(">>") and text.endswith("<<"):
        text = text[2:-2].strip()
    return text
