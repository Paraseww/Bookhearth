"""Test harness: isolates the suite from real .env files, real storage and the network.

Everything at module top runs before any ``app.*`` import, so the app never sees
the developer's real keys or writes into ``backend/storage``.
"""
import hashlib
import ipaddress
import os
import shutil
import socket
import tempfile

import pytest

# ---------------------------------------------------------------------------
# Process-wide isolation (must run before any app import)
# ---------------------------------------------------------------------------
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.dirname(_TESTS_DIR)
_REPO_ROOT = os.path.dirname(_BACKEND_DIR)

_SESSION_TMP = tempfile.mkdtemp(prefix="echo-tests-")

os.environ["ECHO_LOAD_DOTENV"] = "0"
# Never start the real Claude Code program (or use a real subscription) from tests.
os.environ["ECHO_DISABLE_CLAUDE_CODE"] = "1"
os.environ.pop("ECHO_CLAUDE_CLI", None)
# The same for OpenAI's Codex program (ChatGPT).
os.environ["ECHO_DISABLE_CODEX"] = "1"
os.environ["ECHO_DISABLE_GROK"] = "1"
os.environ["ECHO_DISABLE_GEMINI"] = "1"
os.environ.pop("ECHO_CODEX_CLI", None)
os.environ["ECHO_ENV_FILE"] = os.path.join(_SESSION_TMP, "session.env")
os.environ["ECHO_STORAGE_DIR"] = os.path.join(_SESSION_TMP, "storage")

_PROVIDER_IDS = ("gemini", "anthropic", "openai", "groq", "deepseek")
_PROVIDER_KEY_VARS = (
    "GEMINI_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GROQ_API_KEY",
    "DEEPSEEK_API_KEY",
)
_SCRUBBED_VARS = (
    ("AI_PROVIDER", "AI_MODEL", "AI_BASE_URL", "AI_API_KEY", "GOOGLE_API_KEY", "ECHO_CLAUDE_ACCOUNT",
     "ECHO_CLAUDE_CONFIG_DIR", "CLAUDE_CONFIG_DIR")
    + _PROVIDER_KEY_VARS
    + tuple(f"{pid.upper()}_ACCOUNT" for pid in _PROVIDER_IDS)
)
for _var in _SCRUBBED_VARS:
    os.environ.pop(_var, None)

from app.accounts import User  # noqa: E402  (pure module; safe after the env setup above)

TEST_USER = User(id="test-user", name="Test Reader")

# Guard the real .env files: hash bytes only, never print contents.
_REAL_ENV_FILES = (
    os.path.join(_REPO_ROOT, ".env"),
    os.path.join(_BACKEND_DIR, ".env"),
)


def _hash_file(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


_REAL_ENV_HASHES = {p: _hash_file(p) for p in _REAL_ENV_FILES}


def pytest_sessionfinish(session, exitstatus):
    changed = [p for p in _REAL_ENV_FILES if _hash_file(p) != _REAL_ENV_HASHES[p]]
    shutil.rmtree(_SESSION_TMP, ignore_errors=True)
    if changed:
        pytest.exit("REAL .env FILE MODIFIED BY TESTS", returncode=3)


# ---------------------------------------------------------------------------
# Autouse safety fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    monkeypatch.setenv("ECHO_ENV_FILE", str(env_file))
    return env_file


def _is_loopback(address):
    if isinstance(address, tuple) and address:
        host = address[0]
    else:
        # AF_UNIX paths and other non-IP families are local by definition.
        return True
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def no_network(monkeypatch, request):
    """Block outbound calls. Tests needing real behaviour re-patch locally."""
    import httpx

    from app.services import llm_service, tts_service
    from app.services.docling_service import DoclingService

    def _blocked(*args, **kwargs):
        raise RuntimeError("network disabled in tests")

    monkeypatch.setattr(llm_service.UniversalAIGateway, "_dispatch_completion", _blocked)

    # Real Kokoro voices (330 MB, slow) only in tests marked ``kokoro``.
    if request.node.get_closest_marker("kokoro") is None:
        def _no_voices(self):
            raise RuntimeError("real voices disabled in tests (mark the test with kokoro)")

        monkeypatch.setattr(tts_service.TTSService, "_load_speaker", _no_voices)

    # TestClient uses its own transport, so patching the real transports is safe.
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _blocked)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _blocked)

    # Last line of defence: refuse non-loopback socket connections.
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def _guarded_connect(self, address):
        if not _is_loopback(address):
            raise RuntimeError(f"network disabled in tests (socket connect to {address!r})")
        return real_connect(self, address)

    def _guarded_connect_ex(self, address):
        if not _is_loopback(address):
            raise RuntimeError(f"network disabled in tests (socket connect to {address!r})")
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded_connect_ex)

    monkeypatch.setattr(DoclingService, "prefetch_remaining_chapters", lambda self, *a, **k: None)

    def _no_converter(self, ocr=False):
        raise RuntimeError("docling conversion disabled in tests")

    monkeypatch.setattr(DoclingService, "_get_converter", _no_converter)


@pytest.fixture(autouse=True, scope="session")
def shared_test_gateway():
    """One test gateway for every user, also reachable as ``deps.llm_service`` (tests only), so
    tests can patch it. Production has no shared gateway; ``test_user_ai.py`` turns this off."""
    from app import deps
    from app.services.llm_service import UniversalAIGateway

    gateway = UniversalAIGateway()
    deps.user_ai.shared = gateway
    deps.llm_service = gateway
    yield gateway


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def signed_in():
    """Makes the AI gate (``require_ai``) pass, as if Claude were connected.

    ``client`` uses it, so most tests need nothing extra. A test module that checks the
    signed-out case overrides this fixture with a no-op.
    """
    from app.deps import require_ai, require_working_ai
    from app.main import app

    app.dependency_overrides[require_ai] = app.dependency_overrides[require_working_ai] = lambda: None
    yield
    app.dependency_overrides.pop(require_ai, None)
    app.dependency_overrides.pop(require_working_ai, None)


@pytest.fixture
def client(signed_in):
    from fastapi.testclient import TestClient

    from app.auth import current_user, owns_audio_file, owns_path_book
    from app.main import app

    app.dependency_overrides[current_user] = lambda: TEST_USER
    app.dependency_overrides[owns_path_book] = lambda: None
    app.dependency_overrides[owns_audio_file] = lambda: None
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(current_user, None)
        app.dependency_overrides.pop(owns_path_book, None)
        app.dependency_overrides.pop(owns_audio_file, None)


@pytest.fixture
def user_client(signed_in):
    """Factory: a client of the reader called ``name``. Each has their own books, AI and places in books."""
    from fastapi.testclient import TestClient

    from fastapi import Request
    from readers import READER_HEADER, add_reader

    from app import deps
    from app.accounts import User
    from app.auth import current_user
    from app.main import app

    def reader_of(request: Request):
        return User(request.headers[READER_HEADER], "")

    before = app.dependency_overrides.get(current_user)
    app.dependency_overrides[current_user] = reader_of
    made = []

    def make(name="reader@example.com"):
        c = TestClient(app, headers={READER_HEADER: add_reader(deps.accounts, name).id})
        c.__enter__()
        made.append(c)
        return c

    yield make
    for c in made:
        c.__exit__(None, None, None)
    if before is None:
        app.dependency_overrides.pop(current_user, None)
    else:
        app.dependency_overrides[current_user] = before


@pytest.fixture
def books_db():
    """The in-memory book store. Entries added during the test are removed afterwards."""
    from app.deps import store

    db = store.books
    before = set(db.keys())
    yield db
    for key in set(db.keys()) - before:
        db.pop(key, None)


@pytest.fixture
def sample_pdf(tmp_path):
    pytest.importorskip("pymupdf")
    from sample_pdf import make_sample_pdf

    path = tmp_path / "sample_book.pdf"
    make_sample_pdf(str(path))
    return str(path)



@pytest.fixture(autouse=True)
def _no_saved_summaries_between_tests():
    """Saved chapter summaries live in the shared cache folder: never let one test's summary answer another's."""
    import glob

    from app import deps
    yield
    for path in glob.glob(os.path.join(deps.docling_service.cache_dir, "*.summary.json")):
        os.remove(path)


@pytest.fixture(autouse=True)
def _agent_claude_starts_at_once(monkeypatch):
    """The app's agent waits 30 s before Claude steps (AGENT_DWELL_S); tests do not wait. Tests of the wait build
    their own agent."""
    from app import deps

    monkeypatch.setattr(deps.book_agent, "dwell_s", 0.0)
