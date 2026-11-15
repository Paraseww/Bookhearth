# Unified server (FastAPI + exported frontend) on http://localhost:8080.
# Thin wrapper around scripts\dev.ps1; run "scripts\dev.ps1 build" first to refresh frontend\out.
& (Join-Path $PSScriptRoot "scripts\dev.ps1") backend
