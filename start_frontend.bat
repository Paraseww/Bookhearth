@echo off
rem Next.js dev server on http://localhost:3000, talking to the backend on :8080.
rem Thin wrapper around scripts\dev.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev.ps1" frontend
