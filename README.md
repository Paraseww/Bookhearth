# Echo: PDF to audiobook

Echo turns PDF books into audiobooks on your own machine. You upload a PDF, Echo splits it into chapters, and you listen in a reader that highlights the text. Speech is made on your own computer by the [Kokoro](https://github.com/hexgrad/kokoro) voice model (Female or Male narrator), so listening needs no internet; `backend/scripts/download_models.py` sets the voices up once. An optional LLM provider adds a few extras: better chapter detection, a cleaned-up narration script, chapter summaries, and a "cinematic" mode with a separate voice for each character.

It is a local, single-user app. **There is no authentication, so do not expose it to a network** (see [Security](#security)).

## Architecture

```
frontend/   Next.js 15 + React 19 + Tailwind, built as a static export (frontend/out)
backend/    FastAPI app (Python 3.12)
  app/main.py        app setup: CORS, router wiring, serves frontend/out at "/"
  app/config.py      process settings (ECHO_* environment variables)
  app/deps.py        service singletons + shared book/chapter lookups
  app/store.py       book library backed by a JSON manifest
  app/routers/       books (upload, chapters, layout), audio (voices, synthesis, files),
                     cinematic (cast + multi-voice synthesis), ai (LLM tasks),
                     settings (provider, model, keys)
  app/services/      pdf_service (chapter extraction), docling_service (layout -> Markdown),
                     tts_service (Kokoro voices), cinematic_service, llm_service (multi-provider
                     gateway), structure_agent (LLM table-of-contents detection)
  tests/             pytest suite (fully offline, see "Tests")
scripts/    dev.sh (Linux/macOS/WSL) and dev.ps1 (Windows)
```

**Two ways to run it:**

- **Unified mode:** FastAPI on `http://localhost:8080` serves the API, the docs at `/docs`, and the exported frontend from `frontend/out`. Run `build` again after you change the frontend.
- **Dev mode:** two servers. The FastAPI backend runs on `:8080` with `--reload`, and `next dev` runs on `:3000` with hot reload. The browser calls the API at `NEXT_PUBLIC_API_BASE_URL=http://localhost:8080`, which the dev scripts set for you.

**Storage** (`backend/storage/`, or `ECHO_STORAGE_DIR`):

| Path | Contents |
|---|---|
| `uploads/<id>.pdf` | uploaded PDFs; `<id>` is the first 16 hex characters of the file's SHA-256, so re-uploading the same file reuses the same book |
| `library.json` | manifest of books and chapters, so the library survives restarts without re-parsing |
| `audio/` | synthesized MP3s (content-addressed cache) |
| `images/` | images extracted from PDFs, served at `/api/storage/images` |
| `docling_cache/` | per-chapter Markdown produced by Docling |

The storage folder is never cleaned up automatically. Delete files from it by hand if it grows too large.

## Prerequisites

- Python 3.12
- Node.js 20 or newer (CI uses 22)
- Several GB of free disk space. `docling` pulls in PyTorch, and setup downloads the Docling models (about 570 MB) and makes the Kokoro voices (about 330 MB) into `backend/models`.

## Setup

Linux, macOS or WSL:

```bash
scripts/dev.sh setup              # creates backend/.venv, pip install, models and voices, npm ci
scripts/dev.sh setup --cpu-torch  # same, but installs the CPU-only PyTorch build first (recommended on Linux without a GPU)
cp .env.example .env              # optional: only needed to change server settings
```

Windows (PowerShell):

```powershell
scripts\dev.ps1 setup             # add -CpuTorch to install the CPU-only PyTorch build first
Copy-Item .env.example .env
```

If PowerShell blocks scripts, use `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\dev.ps1 <command>`. The `start_*.bat` files already do this.

Manual setup, if you prefer: create a venv in `backend/.venv`, then run `pip install -r backend/requirements-dev.txt` (or `requirements.txt` for runtime only), `python backend/scripts/download_models.py` and `npm ci` in `frontend/`.

Setup needs the internet once. After that only Claude does: PDFs are read with the models in `backend/models` (set `ECHO_MODELS_DIR` to keep them elsewhere), and the fonts ship with the frontend. Without that folder, Docling downloads its models the first time it reads a PDF.

## Running

| Task | Linux/macOS/WSL | Windows |
|---|---|---|
| Backend / unified server on :8080 | `scripts/dev.sh backend` | `scripts\dev.ps1 backend` or `start_echo.bat` |
| Frontend dev server on :3000 | `scripts/dev.sh frontend` | `scripts\dev.ps1 frontend` or `start_frontend.bat` |
| Export the frontend for unified mode | `scripts/dev.sh build` | `scripts\dev.ps1 build` |
| Backend tests | `scripts/dev.sh test` | `scripts\dev.ps1 test` |
| Lint and typecheck (ruff, eslint, tsc) | `scripts/dev.sh lint` | `scripts\dev.ps1 lint` |

- **Unified mode:** run `build` once, then `backend`, and open http://localhost:8080.
- **Dev mode:** run `backend` and `frontend` in two terminals, and open http://localhost:3000. For Google sign-in to come back to :3000, start the backend with `ECHO_FRONTEND_URL=http://localhost:3000` set (the `backend` command is shared with unified mode, so it is not set for you).
- **Open Echo at the `ECHO_PUBLIC_URL` host** (`localhost` by default, not `127.0.0.1`), or Google sign-in fails.

The backend binds to `127.0.0.1`. On WSL, when Node is installed only on Windows, `dev.sh` runs npm through `cmd.exe`.

`start_echo.bat`, `start_backend.bat` and `start_echo.ps1` are thin wrappers for `dev.ps1 backend`. `start_frontend.bat` wraps `dev.ps1 frontend`.

**Frontend API URL:** `frontend/.env.example` documents `NEXT_PUBLIC_API_BASE_URL`. To run `next dev` without the scripts, copy that file to `frontend/.env.development.local`. Do not set the variable in `frontend/.env` or `.env.local`, because `next build` would bake it into the static export. The export must call its own origin.

## Connecting AI: sign in with Claude

AI features (chapter checks, narration scripts, character voices, summaries) use your own
Claude subscription through [Claude Code](https://claude.com/product/claude-code), Anthropic's
own program. There is no API key to copy.

1. Install Claude Code on the computer that runs the backend. On Windows it may be installed
   in Windows itself or inside WSL; the backend finds it in either place.
2. In the app, open **AI Intelligence** and choose the account to use:
   - **The account on this computer**: the one Claude Code is already signed in to (the one
     your terminal uses). Echo shows it but does not use it until you choose it.
   - **A different account**: click **Sign in**, pick the account on the Claude page that
     opens, and paste the code it shows into the app. Claude Code keeps this sign-in in a
     folder of its own (`~/.echo-audiobook/claude`, or `ECHO_CLAUDE_CONFIG_DIR`), so signing
     in or out here never changes the account your terminal uses.

   You can switch between the two at any time with **Switch account**.

How it works, and why:

- The backend only starts the unmodified `claude` program (`claude -p` for tasks,
  `claude auth login` to sign in). Sign-in completes on Anthropic's page, and the sign-in
  token stays inside Claude Code. The app never reads or stores it.
- Anthropic allows a person to sign in to the unmodified Claude Code program with their own
  subscription. It does not allow apps to offer their own claude.ai login or to handle those
  tokens, so this app does neither.
- AI tasks count toward your Claude plan's usage limits. The default model is Sonnet; change
  it in the same dialog.
- If you distribute this app to other people, read Anthropic's
  [Claude Code legal and compliance page](https://code.claude.com/docs/en/legal-and-compliance) first.

Without a sign-in the app still works: chapters are found by rules, and narration uses one voice.

API-key providers (Gemini, Anthropic API, OpenAI, Groq, DeepSeek) can still be set in `.env`
(see the table below), but the app no longer has a screen for pasting keys.

## Configuration

All variables are documented in [`.env.example`](.env.example). The app reads `.env` in the repo root, then falls back to the legacy `backend/.env` without ever writing to it.

**AI settings**, read from `.env` or from the environment:

| Variable | Meaning |
|---|---|
| `AI_PROVIDER` | Active provider: `claude_code` (your Claude subscription; set by signing in), `gemini` (default when unset), `anthropic`, `openai`, `groq` or `deepseek`. |
| `ECHO_CLAUDE_CLI` | Full path to the Claude Code program, if it is not on `PATH` (or in WSL on Windows). |
| `ECHO_CLAUDE_ACCOUNT` | The Claude account you chose in the app: `system` (already on this computer) or `app` (signed in from Echo). Empty means none chosen. |
| `ECHO_CLAUDE_CONFIG_DIR` | Folder where Claude Code keeps the sign-in made from Echo (default `~/.echo-audiobook/claude`; not used when Claude Code runs in WSL). |
| `ECHO_DISABLE_CLAUDE_CODE` | `1` never starts Claude Code (the test suite uses this). |
| `AI_MODEL` | Model ID. Defaults to the provider's default model (table below). |
| `AI_BASE_URL` | Overrides the provider's API URL. Stored keys are sent only to the vendor default URL or to this URL. |
| `AI_API_KEY` | Key for the active provider. Takes precedence over that provider's own key variable. |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY` | Provider keys. Placeholder values such as `your_...` count as "no key". |
| `<PROVIDER>_ACCOUNT` | Display label only. It never authenticates anything. |
| `ECHO_TASK_ROUTING` | `1` lets individual tasks (structure detection, summaries, and so on) use another of the provider's listed models, but only while `AI_MODEL` is the provider's default. Off by default. |

Default models: `gemini-3.8-flash`, `claude-opus-5-5` (Anthropic; `claude-sonnet-5-5` and `claude-haiku-5-5` are also listed), `gpt-6-luna`, `llama-3.3-70b-versatile` (Groq) and `deepseek-flash`. Older IDs are retired, including `gemini-1.5`/`2.0`, `claude-3-5-*`, `gpt-4o`, `mixtral` and `deepseek-chat`. If your `.env` still has one in `AI_MODEL`, change it, or pick a model in the app.

**Server settings** can go in `.env` or the shell environment (the shell wins). The exceptions are `ECHO_ENV_FILE` and `ECHO_LOAD_DOTENV`: they control which `.env` is loaded, so they must be set in the shell.

| Variable | Default | Meaning |
|---|---|---|
| `ECHO_ENV_FILE` | `<repo>/.env` | File that keys and settings are loaded from and saved to. |
| `ECHO_LOAD_DOTENV` | `1` | `0` disables loading `.env` files completely. The tests use this. |
| `ECHO_STORAGE_DIR` | `backend/storage` | Root of the storage layout above. |
| `ECHO_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:8080,http://127.0.0.1:8080` | Comma-separated list of allowed browser origins. |
| `ECHO_PORT` | `8080` | Port the backend listens on. The dev scripts and the default allowed origins follow it. Change it when 8080 is taken (Docker and Kubernetes labs often use it). |
| `GOOGLE_CLIENT_ID` | empty | Google OAuth client id. Empty means sign-in is not set up. |
| `GOOGLE_CLIENT_SECRET` | empty | Google OAuth client secret. |
| `ECHO_SESSION_SECRET` | random per start | Signs the short sign-in handshake. Set it so a restart does not break sign-ins in progress. |
| `ECHO_PUBLIC_URL` | `http://localhost:<ECHO_PORT>` | Where browsers reach the backend; Google redirects to `<this>/api/auth/google/callback`. An `https` URL turns on secure cookies. |
| `ECHO_FRONTEND_URL` | `ECHO_PUBLIC_URL` | Where people land after signing in. |
| `ECHO_MAX_UPLOAD_MB` | `200` | Upload size limit. |
| `ECHO_TTS_CONCURRENCY` | `1` | Speech jobs at a time (Kokoro already uses every CPU core). |
| `ECHO_ESPEAK` | system `espeak-ng` | The espeak-ng program used to pronounce unknown words (run as a separate program). |

**Playback speed:** speech is always recorded at normal speed; the UI changes speed in the browser with `playbackRate`. The synthesize endpoints still accept a `speed` value (0.5 to 2.0), which only keeps separate cached files.

## Tests

```bash
scripts/dev.sh test                 # or: backend/.venv/bin/python -m pytest backend/tests
scripts/dev.sh test -k upload -x    # extra arguments go to pytest
```

The suite is isolated from your real setup. `backend/tests/conftest.py` does the following before any app import:

- sets `ECHO_LOAD_DOTENV=0`
- points `ECHO_ENV_FILE` and `ECHO_STORAGE_DIR` at a temporary directory
- removes all provider key variables from the environment
- blocks network access (LLM calls, httpx and non-loopback sockets) and the real Kokoro voices
- disables Docling conversion and prefetch

It also hashes the real `.env` and `backend/.env` and fails the session if either changes. Tests never make paid API calls and never write to `backend/storage`.

`pymupdf`, `pytest` and `ruff` are dev-only dependencies (`backend/requirements-dev.txt`). `pymupdf` is used only to generate sample PDFs.

## CI

`.github/workflows/ci.yml` runs on every push and pull request:

- **backend:** Python 3.12. Installs the CPU build of PyTorch, then `requirements-dev.txt` (so the real Docling and docling-parse are exercised), then runs `ruff check backend` and `pytest`.
- **frontend:** Node 22. Runs `npm ci`, `npm run lint`, `npm run typecheck` and `npm run build`.

The suite also passes without Docling installed. The one docling-parse test skips itself, and everything else uses the pypdfium2 fallback. So if the Docling or PyTorch install ever becomes a problem in CI, you can drop it from the CI install.

## Security

- **Sign-in with Google is required.** Every book belongs to the account that uploaded it; other accounts get "Book not found" for its chapters, fixes and audio. Books made before accounts existed go to the first person who signs in. The scripts bind to `127.0.0.1`; keep it that way unless you set up `ECHO_PUBLIC_URL` and HTTPS.
- **CORS** allows only the localhost origins listed above, unless you set `ECHO_CORS_ORIGINS`.
- **API keys are stored in plain text** in `.env` (or `ECHO_ENV_FILE`) when you save them in the app. `.env` is git-ignored. Protect the file with filesystem permissions, and never commit it.
- Saved keys are never returned to the browser. They are sent only to the provider's default API URL or to the `AI_BASE_URL` you configured.

## Known limitations

- Uploads from older versions were stored as `<md5>.pdf` and are not migrated into `library.json`, so they do not show up in the library. Upload those PDFs again.
- The audio and Docling caches are never evicted.
- Keys are not encrypted at rest. There is no real OAuth "account" sign-in.

## Troubleshooting

- **Windows: "An Application Control policy has blocked this file" or DLL load errors from `docling_parse`.** Windows Smart App Control or WDAC can block the native docling-parse extension. Echo detects this and falls back to `pypdfium2`. Chapters still load, and "enhanced layout" returns plain text (engine "Plain text (pypdfium2)") instead of Docling Markdown. `app/services/__init__.py` also adds the `docling_parse` package folder to the DLL search path (`os.add_dll_directory`) so that its bundled C++ runtime DLLs are found. If loading still fails, install the latest Microsoft Visual C++ Redistributable (x64).
- **Windows test output shows "Windows fatal exception: access violation" tracebacks, but the tests pass.** pytest's faulthandler prints these when docling-parse raises an exception inside native code that it then handles. If the summary line says passed, you can ignore them.
- **The frontend on :3000 shows "Backend unreachable".** Start the backend on :8080, and check that `NEXT_PUBLIC_API_BASE_URL` is set. The dev scripts set it.
- **:8080 shows "Echo API is running / Frontend not built".** Run `scripts/dev.sh build` (or `scripts\dev.ps1 build`).
- **The model is rejected after an upgrade.** Your `AI_MODEL` names a retired model ID. See [Configuration](#configuration).
- **pip downloads gigabytes of CUDA packages on Linux.** Install the CPU build of PyTorch first (`setup --cpu-torch`).

## Roadmap / not done yet

- Audio and Docling cache eviction (by size or LRU)
- Encrypting API keys at rest (OS keychain) and real OAuth sign-in
- Splitting large frontend components (ReaderCanvas, page.tsx, AiGatewayModal)
- Upgrading to Next 16 for the remaining `npm audit` advisory
- Fixing unused `dark:` classes and `animate-in` without its Tailwind plugin
- Pruning per-path lock dictionaries in long-running processes
