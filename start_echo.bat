@echo off
rem Unified server (FastAPI + exported frontend) on http://localhost:8080.
rem Thin wrapper around scripts\dev.ps1; run "scripts\dev.ps1 build" first to refresh frontend\out.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev.ps1" backend
