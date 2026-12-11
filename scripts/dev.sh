#!/usr/bin/env bash
# Echo developer helper for Linux, macOS and WSL.
#
#   scripts/dev.sh setup [--cpu-torch]  create backend/.venv, install Python deps, Docling models, npm ci
#   scripts/dev.sh backend              FastAPI with --reload on http://127.0.0.1:8080 (or ECHO_PORT)
#   scripts/dev.sh frontend             Next.js dev server on http://localhost:3000 (talks to the backend)
#   scripts/dev.sh build                export the frontend to frontend/out (served by the backend)
#   scripts/dev.sh test [pytest args]   run the backend test suite (never reads your real .env)
#   scripts/dev.sh lint                 ruff + eslint + tsc
#
# On WSL with a Windows-only Node install, npm is run through cmd.exe.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

usage() {
  sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
}

# Backend port: ECHO_PORT from the shell, else from .env, else 8080.
echo_port() {
  local port="${ECHO_PORT:-}"
  if [[ -z "$port" && -f .env ]]; then
    port="$(sed -n 's/^ECHO_PORT=\([0-9][0-9]*\)[[:space:]]*$/\1/p' .env | tail -n 1)"
  fi
  echo "${port:-8080}"
}

find_python() {
  if [[ -x backend/.venv/bin/python ]]; then
    echo "backend/.venv/bin/python"
  elif [[ -f backend/.venv/Scripts/python.exe ]]; then
    echo "backend/.venv/Scripts/python.exe"
  else
    echo "backend/.venv not found. Run: scripts/dev.sh setup" >&2
    return 1
  fi
}

# Run npm inside frontend/, falling back to the Windows npm via cmd.exe on WSL.
run_npm() {
  local npm_path
  npm_path="$(command -v npm 2>/dev/null || true)"
  if [[ -n "$npm_path" && "$npm_path" != /mnt/* ]]; then
    (cd frontend && npm "$@")
  elif command -v cmd.exe >/dev/null 2>&1; then
    # Forward NEXT_PUBLIC_API_BASE_URL into the Windows process when it is set.
    (cd frontend && WSLENV="NEXT_PUBLIC_API_BASE_URL${WSLENV:+:$WSLENV}" cmd.exe /c npm "$@")
  else
    echo "npm not found. Install Node.js 20 or newer." >&2
    return 1
  fi
}

cmd_setup() {
  local cpu_torch=0
  [[ "${1:-}" == "--cpu-torch" ]] && cpu_torch=1
  if [[ ! -x backend/.venv/bin/python && ! -f backend/.venv/Scripts/python.exe ]]; then
    local base_py
    base_py="$(command -v python3.12 || command -v python3 || true)"
    if [[ -z "$base_py" ]]; then
      echo "Python 3.12 not found." >&2
      return 1
    fi
    "$base_py" -m venv backend/.venv
  fi
  local py
  py="$(find_python)"
  "$py" -m pip install --upgrade pip
  if [[ "$cpu_torch" == 1 ]]; then
    # docling depends on torch; the CPU build avoids several GB of CUDA wheels.
    # torchvision must come from the same index: the default build expects CUDA torch
    # and fails with "operator torchvision::nms does not exist", which disables Docling.
    "$py" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
  fi
  "$py" -m pip install -r backend/requirements-dev.txt -r backend/requirements-setup.txt
  # Docling's models (~570 MB, skipped when already there): after this, PDFs are read offline.
  "$py" backend/scripts/download_models.py
  run_npm ci
}

cmd_backend() {
  local py
  py="$(find_python)"
  local port
  port="$(echo_port)"
  echo "Echo backend: http://localhost:${port}  (API docs: http://localhost:${port}/docs)"
  ECHO_PORT="$port" "$py" -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port "$port"
}

cmd_frontend() {
  export NEXT_PUBLIC_API_BASE_URL="${NEXT_PUBLIC_API_BASE_URL:-http://localhost:$(echo_port)}"
  run_npm run dev
}

cmd_build() {
  # Same-origin build: leave NEXT_PUBLIC_API_BASE_URL unset so the export calls the serving host.
  unset NEXT_PUBLIC_API_BASE_URL
  run_npm run build
  echo "Built frontend/out. Start the backend (scripts/dev.sh backend) and open http://localhost:$(echo_port)"
}

cmd_test() {
  local py
  py="$(find_python)"
  ECHO_LOAD_DOTENV=0 "$py" -m pytest backend/tests "$@"
}

cmd_lint() {
  local py
  py="$(find_python)"
  "$py" -m ruff check backend
  run_npm run lint
  run_npm run typecheck
}

command="${1:-}"
[[ $# -gt 0 ]] && shift
case "$command" in
  setup) cmd_setup "$@" ;;
  backend) cmd_backend ;;
  frontend) cmd_frontend ;;
  build) cmd_build ;;
  test) cmd_test "$@" ;;
  lint) cmd_lint ;;
  ""|-h|--help|help) usage ;;
  *)
    echo "Unknown command: $command" >&2
    usage >&2
    exit 2
    ;;
esac
