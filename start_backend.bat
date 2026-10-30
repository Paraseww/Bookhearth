@echo off
cd /d "%~dp0"
echo ========================================================
echo   Starting PDF-to-Audiobook Platform (Backend Server)
echo   Open in browser: http://localhost:8000
echo   API Documentation: http://localhost:8000/docs
echo ========================================================
.\backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000

