@echo off
rem Backend (FastAPI, --reload) on http://localhost:8080. Same as start_echo.bat.
rem Thin wrapper around scripts\dev.ps1; run "scripts\dev.ps1 build" first to refresh frontend\out.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev.ps1" backend
