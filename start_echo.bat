@echo off
cd /d "%~dp0"
echo ========================================================
echo   Starting Echo Audiobook Platform (Unified Server)
echo   Open in your browser: http://localhost:8000
echo   API Documentation:    http://localhost:8000/docs
echo ========================================================
.\backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
