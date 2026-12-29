# Bookhearth for developers

What Bookhearth does, and how to get it, is in the [README](../README.md).

## How it is built

```
backend/    Python 3.12
  desktop.py       opens Bookhearth's window (pywebview) and runs the server behind it, for this window only
  window_*.py      zoom, the title bar's colour, and Bookhearth's place in the taskbar
  app/main.py      the FastAPI server; also serves the screens from frontend/out
  app/routers/     books, listening, reading places, AI tasks, settings
  app/services/    PDF and EPUB reading, voices, listening sessions, the book agent, the four AIs
  scripts/         setup of the models and voices, checks
  tests/           never use the internet, a real AI or your real settings
frontend/   the screens: Next.js + React + Tailwind, exported as plain files
scripts/    dev.sh (Linux, macOS, WSL) and dev.ps1 (Windows)
```

Books, places and choices are kept in `%LOCALAPPDATA%\Echo\storage`, or in `ECHO_STORAGE_DIR`.

## Setup

You need Python 3.12, Node.js 20 or newer, and several GB of free space (PyTorch, the reading models and the voices).

```
scripts/dev.sh setup --cpu-torch     Windows: scripts\dev.ps1 setup -CpuTorch
scripts/dev.sh build                 Windows: scripts\dev.ps1 build
python backend/desktop.py            opens Bookhearth's window (Windows, with backend\.venv)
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

- Bookhearth's window opens with a secret key made at each start, and its server answers only that window, on `127.0.0.1`.
- **The development server has no such key.** It listens on `127.0.0.1` only; never open it to a network.
- The AI programs come only from the companies' own addresses, in the exact version Bookhearth was tested with, and their
  signature is checked before they run.

## Thanks to

- [Kokoro](https://github.com/hexgrad/kokoro) and [misaki](https://github.com/hexgrad/misaki) for the voices, and
  [espeak-ng](https://github.com/espeak-ng/espeak-ng) for unusual names
- [Docling](https://github.com/docling-project/docling) for reading PDFs
- [Literata](https://github.com/googlefonts/literata) and [Nunito Sans](https://github.com/googlefonts/NunitoSans), the
  two fonts
