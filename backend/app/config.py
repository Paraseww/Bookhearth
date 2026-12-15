"""Process-wide configuration, read once from the environment at import time."""
import logging
import os
import secrets
import shutil
from typing import List, Optional

from app.services.llm_service import load_env_files

# Load .env before reading any settings below, so ECHO_* server settings can
# live in .env too. Idempotent; a no-op when ECHO_LOAD_DOTENV=0 (tests).
load_env_files()

# backend/ (the directory that contains the ``app`` package)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BASE_DIR)

STORAGE_DIR = os.environ.get("ECHO_STORAGE_DIR") or os.path.join(BASE_DIR, "storage")
UPLOAD_DIR = os.path.join(STORAGE_DIR, "uploads")
AUDIO_DIR = os.path.join(STORAGE_DIR, "audio")
# Listening in parts: each spoken unit cached losslessly, and each listening session's MP3 parts.
UNITS_DIR = os.path.join(AUDIO_DIR, "units")
SESSIONS_DIR = os.path.join(AUDIO_DIR, "sessions")
FRONTEND_OUT_DIR = os.path.join(PROJECT_ROOT, "frontend", "out")

# Docling's layout, table and OCR models (filled by scripts/download_models.py). When the folder
# holds them, PDFs are read without the internet; the desktop app ships this folder.
MODELS_DIR = os.environ.get("ECHO_MODELS_DIR") or os.path.join(BASE_DIR, "models")

# Kokoro voices (filled by scripts/download_models.py).
KOKORO_DIR = os.path.join(MODELS_DIR, "kokoro")


def espeak_path(models_dir: str = MODELS_DIR) -> Optional[str]:
    """espeak-ng, run as a separate program for words Kokoro doesn't know: ``ECHO_ESPEAK``, else the copy setup
    put in the models folder (Windows), else the system's ``espeak-ng``; None when there is none."""
    if os.environ.get("ECHO_ESPEAK"):
        return os.environ["ECHO_ESPEAK"]
    bundled = os.path.join(models_dir, "espeak-ng", "espeak-ng.exe")
    if os.path.isfile(bundled):
        return bundled
    return shutil.which("espeak-ng")


# Port the backend listens on. The dev scripts read the same setting.
PORT: int = int(os.environ.get("ECHO_PORT") or "8080")

# Google sign-in. Empty client id = sign-in not set up.
GOOGLE_CLIENT_ID: str = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET: str = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()

# Where the browser reaches the backend (the OAuth redirect goes here) and the frontend.
PUBLIC_URL: str = (os.environ.get("ECHO_PUBLIC_URL") or f"http://localhost:{PORT}").rstrip("/")
FRONTEND_URL: str = (os.environ.get("ECHO_FRONTEND_URL") or PUBLIC_URL).rstrip("/")
SECURE_COOKIES: bool = PUBLIC_URL.startswith("https://")

_session_secret = os.environ.get("ECHO_SESSION_SECRET", "").strip()
if not _session_secret:
    logging.getLogger("echo.config").warning(
        "ECHO_SESSION_SECRET is not set: using a random one, so the sign-in handshake only "
        "survives until the server restarts. Set it in .env."
    )
    _session_secret = secrets.token_urlsafe(32)
SESSION_SECRET: str = _session_secret

# The frontend dev server (:3000) and the backend's own port, on both loopback names.
_DEFAULT_CORS_ORIGINS = ",".join(
    f"http://{host}:{port}" for port in (3000, PORT) for host in ("localhost", "127.0.0.1")
)


def _parse_origins(raw: str) -> List[str]:
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]


CORS_ORIGINS: List[str] = _parse_origins(os.environ.get("ECHO_CORS_ORIGINS", _DEFAULT_CORS_ORIGINS))

MAX_UPLOAD_BYTES: int = int(os.environ.get("ECHO_MAX_UPLOAD_MB", "200")) * 1024 * 1024

TTS_CONCURRENCY: int = int(os.environ.get("ECHO_TTS_CONCURRENCY", "1"))  # Kokoro uses every CPU core itself

# Claude as a finder (the summary check in the agent's find step). Off by default: Claude works
# only on spots the free detectors caught. Set ECHO_SUMMARY_FINDER=1 to turn it on.
SUMMARY_FINDER: bool = (os.environ.get("ECHO_SUMMARY_FINDER") or "").strip().lower() in ("1", "true", "yes", "on")


def ensure_dirs() -> None:
    """Create the storage directories the app writes into."""
    for path in (UPLOAD_DIR, AUDIO_DIR):
        os.makedirs(path, exist_ok=True)
