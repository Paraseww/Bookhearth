# Echo

Echo reads your PDF and EPUB books aloud, in its own window on your Windows PC. It finds the chapters, follows the voice
word by word on the page, gives the people in a story their own voices, and writes chapter summaries.

- **Your books stay on your computer.** One reader per computer, no Echo account, no website.
- **The voices are made on your computer** by [Kokoro](https://github.com/hexgrad/kokoro), without the internet.
- **One AI does the thinking** (chapter structure, misread words, character voices, summaries): Claude or ChatGPT, on the
  reader's own plan. Echo runs that company's own, unmodified program, and gets it for the reader if it is missing. The
  sign-in happens on the company's page; Echo never sees a password or stores a key.

## How it is built

```
backend/    Python 3.12
  desktop.py       opens Echo's window (pywebview) and runs the server behind it, for this window only
  window_zoom.py   Ctrl and +, - or 0 in that window
  app/main.py      the FastAPI server; also serves the screens from frontend/out
  app/routers/     books, listening, reading places, AI tasks, settings
  app/services/    PDF and EPUB reading, voices, listening sessions, the book agent, the two AIs
  scripts/         setup of the models and voices, checks
  tests/           never use the internet, a real AI or your real settings
frontend/   the screens: Next.js + React + Tailwind, exported as plain files
scripts/    dev.sh (Linux, macOS, WSL) and dev.ps1 (Windows)
```

Books, places and choices are kept in `%LOCALAPPDATA%\Echo\storage`, or in `ECHO_STORAGE_DIR`.

## Setup for developers

You need Python 3.12, Node.js 20 or newer, and several GB of free space (PyTorch, the reading models and the voices).

```
scripts/dev.sh setup --cpu-torch     Windows: scripts\dev.ps1 setup -CpuTorch
scripts/dev.sh build                 Windows: scripts\dev.ps1 build
python backend/desktop.py            opens Echo's window (Windows, with backend\.venv)
```

| Task | Linux, macOS, WSL | Windows |
|---|---|---|
| Server for development, on :8080 | `scripts/dev.sh backend` | `scripts\dev.ps1 backend` |
| Screens with hot reload, on :3000 | `scripts/dev.sh frontend` | `scripts\dev.ps1 frontend` |
| Export the screens | `scripts/dev.sh build` | `scripts\dev.ps1 build` |
| Backend tests | `scripts/dev.sh test` | `scripts\dev.ps1 test` |
| Lint and types | `scripts/dev.sh lint` | `scripts\dev.ps1 lint` |

Frontend tests: `npm test` in `frontend/`. Server settings are listed in `.env.example`.

## Security

- Echo's window opens with a secret key made at each start, and its server answers only that window, on `127.0.0.1`.
- **The development server has no such key.** It listens on `127.0.0.1` only; never open it to a network.
- The AI programs come only from the companies' own addresses, in the exact version Echo was tested with, and their
  signature is checked before they run.
