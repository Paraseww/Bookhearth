<#
Echo developer helper for Windows PowerShell.

  scripts\dev.ps1 setup [-CpuTorch]  create backend\.venv, install Python deps, Docling models, npm ci
  scripts\dev.ps1 backend            FastAPI with --reload on http://127.0.0.1:8080 (or ECHO_PORT)
  scripts\dev.ps1 frontend           Next.js dev server on http://localhost:3000 (talks to the backend)
  scripts\dev.ps1 build              export the frontend to frontend\out (served by the backend)
  scripts\dev.ps1 test [pytest args] run the backend test suite (never reads your real .env)
  scripts\dev.ps1 lint               ruff + eslint + tsc

If script execution is blocked, run:
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\dev.ps1 <command>
#>
# A plain (non-advanced) param block, so extra arguments such as pytest flags
# pass through untouched in $args.
param([string]$Command = "help")
$Rest = @($args)
$CpuTorch = $Rest -contains "-CpuTorch"

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$VenvPython = Join-Path $Root "backend\.venv\Scripts\python.exe"
$Frontend = Join-Path $Root "frontend"

function Show-Usage {
    Get-Content $PSCommandPath | Select-Object -Skip 1 -First 11
}

function Assert-LastExit([string]$What) {
    if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE" }
}

# Backend port: ECHO_PORT from the shell, else from .env, else 8080.
function Get-EchoPort {
    if ($env:ECHO_PORT) { return $env:ECHO_PORT }
    $envFile = Join-Path $Root ".env"
    if (Test-Path $envFile) {
        $line = Get-Content $envFile | Where-Object { $_ -match '^ECHO_PORT=(\d+)\s*$' } | Select-Object -Last 1
        if ($line -match '^ECHO_PORT=(\d+)') { return $Matches[1] }
    }
    return "8080"
}

function Get-Python {
    if (-not (Test-Path $VenvPython)) { throw "backend\.venv not found. Run: scripts\dev.ps1 setup" }
    return $VenvPython
}

function Invoke-Npm([string[]]$NpmArgs) {
    Push-Location $Frontend
    try {
        # npm.cmd avoids the execution-policy check that npm.ps1 triggers.
        & npm.cmd @NpmArgs
        Assert-LastExit "npm $($NpmArgs -join ' ')"
    } finally {
        Pop-Location
    }
}

switch ($Command) {
    "setup" {
        if (-not (Test-Path $VenvPython)) {
            if (Get-Command py -ErrorAction SilentlyContinue) {
                & py -3.12 -m venv backend\.venv
            } else {
                & python -m venv backend\.venv
            }
            Assert-LastExit "venv creation"
        }
        & $VenvPython -m pip install --upgrade pip; Assert-LastExit "pip upgrade"
        if ($CpuTorch) {
            # docling depends on torch; the CPU build avoids several GB of CUDA wheels.
            & $VenvPython -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
            Assert-LastExit "torch install"
        }
        & $VenvPython -m pip install -r backend\requirements-dev.txt -r backend\requirements-setup.txt; Assert-LastExit "pip install"
        # Docling's models (~570 MB, skipped when already there): after this, PDFs are read offline.
        & $VenvPython backend\scripts\download_models.py; Assert-LastExit "Models download (Docling + Kokoro voices)"
        Invoke-Npm @("ci")
    }
    "backend" {
        $py = Get-Python
        $port = Get-EchoPort
        $env:ECHO_PORT = $port
        Write-Host "Echo backend: http://localhost:$port  (API docs: http://localhost:$port/docs)" -ForegroundColor Green
        & $py -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port $port
    }
    "frontend" {
        if (-not $env:NEXT_PUBLIC_API_BASE_URL) { $env:NEXT_PUBLIC_API_BASE_URL = "http://localhost:$(Get-EchoPort)" }
        Write-Host "Echo frontend (dev): http://localhost:3000  -> API $env:NEXT_PUBLIC_API_BASE_URL" -ForegroundColor Green
        Invoke-Npm @("run", "dev")
    }
    "build" {
        # Same-origin build: leave NEXT_PUBLIC_API_BASE_URL unset so the export calls the serving host.
        Remove-Item Env:NEXT_PUBLIC_API_BASE_URL -ErrorAction SilentlyContinue
        Invoke-Npm @("run", "build")
        Write-Host "Built frontend\out. Start the backend (scripts\dev.ps1 backend) and open http://localhost:$(Get-EchoPort)"
    }
    "test" {
        $py = Get-Python
        $env:ECHO_LOAD_DOTENV = "0"
        & $py -m pytest backend\tests @Rest
        Assert-LastExit "pytest"
    }
    "lint" {
        $py = Get-Python
        & $py -m ruff check backend; Assert-LastExit "ruff"
        Invoke-Npm @("run", "lint")
        Invoke-Npm @("run", "typecheck")
    }
    { $_ -in @("help", "-h", "--help") } { Show-Usage }
    default {
        Show-Usage
        throw "Unknown command: $Command"
    }
}
