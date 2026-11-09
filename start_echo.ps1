Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "  Starting Echo Audiobook Platform (Unified Server)" -ForegroundColor Green
Write-Host "  Open in your browser: http://localhost:8080" -ForegroundColor Yellow
Write-Host "  API Documentation:    http://localhost:8080/docs" -ForegroundColor Yellow
Write-Host "========================================================" -ForegroundColor Cyan

Set-Location $PSScriptRoot
& .\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8080
