<#
.SYNOPSIS
    Automated deployment script for Protocol Intelligence Platform on Windows Server
.DESCRIPTION
    This script sets up the complete PIP environment including Python, dependencies,
    database initialization, and startup scripts.
.NOTES
    Run as Administrator for best results
#>

param(
    [string]$InstallPath = "C:\AI-Tool-Stack",
    [string]$PythonVersion = "3.12",
    [switch]$SkipPrerequisites,
    [switch]$SkipOllama,
    [switch]$UseExistingVenv
)

$ErrorActionPreference = "Stop"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Protocol Intelligence Platform - Deployment" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Check if running as Admin
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Warning "Not running as Administrator. Some operations may fail."
    Write-Host "Consider re-running as Administrator." -ForegroundColor Yellow
    Write-Host ""
}

# Function to check command exists
function Test-Command {
    param([string]$Command)
    try {
        Get-Command $Command -ErrorAction Stop | Out-Null
        return $true
    } catch {
        return $false
    }
}

# Function to install via winget
function Install-WingetPackage {
    param([string]$Id, [string]$Name)
    if (Test-Command $Name) {
        Write-Host "$Name already installed" -ForegroundColor Green
        return
    }
    Write-Host "Installing $Name via winget..." -ForegroundColor Yellow
    try {
        winget install --id $Id --accept-source-agreements --accept-package-agreements
        Write-Host "$Name installed successfully" -ForegroundColor Green
    } catch {
        Write-Error "Failed to install $Name"
        throw
    }
}

# 1. Install Prerequisites
if (-not $SkipPrerequisites) {
    Write-Host "`n[1/6] Installing Prerequisites..." -ForegroundColor Cyan
    
    # Python
    if (-not (Test-Command "python")) {
        Install-WingetPackage "Python.Python.3.12" "python"
    } else {
        $pyVer = python --version
        Write-Host "Python found: $pyVer" -ForegroundColor Green
    }
    
    # uv
    if (-not (Test-Command "uv")) {
        Write-Host "Installing uv..." -ForegroundColor Yellow
        pip install uv
    } else {
        Write-Host "uv found: $(uv --version)" -ForegroundColor Green
    }
    
    # Git (optional)
    if (-not (Test-Command "git")) {
        Install-WingetPackage "Git.Git" "git"
    }
    
    # Ollama
    if (-not $SkipOllama -and -not (Test-Command "ollama")) {
        Install-WingetPackage "Ollama.Ollama" "ollama"
    }
}

# 2. Setup Project Directory
Write-Host "`n[2/6] Setting up project at $InstallPath..." -ForegroundColor Cyan
if (-not (Test-Path $InstallPath)) {
    New-Item -ItemType Directory -Path $InstallPath -Force | Out-Null
}
Set-Location $InstallPath

# 3. Create Virtual Environment
Write-Host "`n[3/6] Creating Python virtual environment..." -ForegroundColor Cyan
$venvPath = Join-Path $InstallPath ".venv"
if (-not $UseExistingVenv -or -not (Test-Path $venvPath)) {
    if (Test-Path $venvPath) {
        Remove-Item -Recurse -Force $venvPath
    }
    uv venv --python $PythonVersion
    Write-Host "Virtual environment created at $venvPath" -ForegroundColor Green
} else {
    Write-Host "Using existing virtual environment" -ForegroundColor Green
}

# 4. Install Dependencies
Write-Host "`n[4/6] Installing dependencies..." -ForegroundColor Cyan

# Backend dependencies
$backendPath = Join-Path $InstallPath "pip-platform\apps\api"
if (Test-Path $backendPath) {
    Write-Host "Installing backend dependencies..." -ForegroundColor Yellow
    Set-Location $backendPath
    uv pip install -r requirements.txt
    Write-Host "Backend dependencies installed" -ForegroundColor Green
}

# Frontend dependencies
$frontendPath = Join-Path $InstallPath "protocol_extractor_v2"
if (Test-Path $frontendPath) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Yellow
    Set-Location $frontendPath
    uv pip install -r requirements.txt
    Write-Host "Frontend dependencies installed" -ForegroundColor Green
}

# Shared dependencies (pip-platform)
$pipPlatformPath = Join-Path $InstallPath "pip-platform"
if (Test-Path $pipPlatformPath) {
    Write-Host "Installing pip-platform in development mode..." -ForegroundColor Yellow
    Set-Location $pipPlatformPath
    uv pip install -e .
    Write-Host "pip-platform installed" -ForegroundColor Green
}

# 5. Initialize Database
Write-Host "`n[5/6] Initializing database..." -ForegroundColor Cyan
Set-Location $backendPath
$uvPython = Join-Path $venvPath "Scripts\python.exe"
& $uvPython -c "
import sys
sys.path.insert(0, r'$backendPath')
from pip_api.db.base import init_db
from pip_api.services.bootstrap import bootstrap_org
init_db()
email, created = bootstrap_org()
print(f'Admin email: {email}')
print(f'Account created: {created}')
"
Write-Host "Database initialized" -ForegroundColor Green

# 6. Create Startup Scripts
Write-Host "`n[6/6] Creating startup scripts..." -ForegroundColor Cyan
Set-Location $InstallPath

# Determine uv Python path
$uvPythonPath = "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
if (-not (Test-Path $uvPythonPath)) {
    # Fallback to venv python
    $uvPythonPath = Join-Path $venvPath "Scripts\python.exe"
}

# Backend startup script
$backendScript = @"
`$env:PYTHONPATH = "$InstallPath\pip-platform\apps\api;$InstallPath\protocol_extractor_v2"
`$env:UVPY = "$uvPythonPath"

cd "$backendPath"
& `$env:UVPY -m uvicorn pip_api.main:app --host 0.0.0.0 --port 8000 --reload
"@
$backendScript | Set-Content -Path "start_backend.ps1" -Encoding UTF8

# Frontend startup script
$frontendScript = @"
`$env:PYTHONPATH = "$InstallPath\pip-platform\apps\api;$InstallPath\protocol_extractor_v2"
`$env:UVPY = "$uvPythonPath"

cd "$frontendPath"
& `$env:UVPY -m streamlit run protocol_extractor.py `
    --server.port=8501 `
    --server.headless=true `
    --server.enableStaticServing=true `
    --server.fileWatcherType=none `
    --server.runOnSave=false `
    --server.maxUploadSize=2048 `
    --browser.gatherUsageStats=false
"@
$frontendScript | Set-Content -Path "start_frontend.ps1" -Encoding UTF8

# CSR Build script (same as frontend but with CSR env vars)
$csrScript = @"
`$env:PYTHONPATH = "$InstallPath\pip-platform\apps\api;$InstallPath\protocol_extractor_v2"
`$env:UVPY = "$uvPythonPath"

# CSR-specific environment variables
`$env:CSR_LLM_PROVIDER = "nvidia"
`$env:CSR_LLM_ROUTING = "hosted"
`$env:CSR_HIGH_PARALLEL = "0"
`$env:CSR_OPTIMIZED_BUILD = "0"
`$env:CSR_TABLE_WORKERS = "6"
`$env:CSR_FIGURE_WORKERS = "6"
`$env:CSR_LLM_CONCURRENCY = "6"
`$env:CSR_EXPORT_PDF = "0"
`$env:CSR_JSON_CACHE = "1"
`$env:CSR_ALLOW_FOREIGN_POPULATION = "1"

cd "$frontendPath"
& `$env:UVPY -m streamlit run protocol_extractor.py `
    --server.port=8501 `
    --server.headless=true `
    --server.enableStaticServing=true `
    --server.fileWatcherType=none `
    --server.runOnSave=false `
    --server.maxUploadSize=2048 `
    --browser.gatherUsageStats=false
"@
$csrScript | Set-Content -Path "build_csr.ps1" -Encoding UTF8

# Create .env template
$envTemplate = @"
# Protocol Intelligence Platform - Environment Configuration
# Copy this file to .env and fill in your values

# ==========================================
# NVIDIA Nemotron (Primary LLM - Free Cloud)
# ==========================================
# Get API key from: https://integrate.api.nvidia.com/
NVIDIA_API_KEY=nvapi-your-key-here
NVIDIA_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning

# ==========================================
# Ollama (Embeddings Only)
# ==========================================
OLLAMA_LOCAL_URL=http://localhost:11434
OLLAMA_EMBED_MODEL=nomic-embed-text
OLLAMA_TIMEOUT_SECONDS=600

# ==========================================
# Database & Storage (Auto-configured)
# ==========================================
DATABASE_URL=sqlite:///pip-platform/var-v2/pip.db
STORAGE_BACKEND=local
STORAGE_ROOT=pip-platform/var-v2/objects

# ==========================================
# Queue & Events (Local Mode)
# ==========================================
QUEUE_BACKEND=inprocess
EVENT_BACKEND=memory

# ==========================================
# CSR Build Settings (NVIDIA Free Tier)
# ==========================================
CSR_LLM_PROVIDER=nvidia
CSR_LLM_ROUTING=hosted
CSR_HIGH_PARALLEL=0
CSR_OPTIMIZED_BUILD=0
CSR_TABLE_WORKERS=6
CSR_FIGURE_WORKERS=6
CSR_BUNDLE_WORKERS=3
CSR_LLM_CONCURRENCY=6
CSR_LLM_RETRY_BASE=1.5
CSR_EXPORT_PDF=0
CSR_JSON_CACHE=1
CSR_JSON_CACHE_DISK=1
CSR_RENUMBER_TABLES=1
CSR_RENUMBER_FIGURES=1
CSR_SYNOPSIS_VERBATIM_TABLE=1
CSR_ALLOW_FOREIGN_POPULATION=1

# ==========================================
# Optional: Anthropic Claude (Paid)
# ==========================================
# ANTHROPIC_API_KEY=sk-ant-your-key
# ANTHROPIC_MODEL=claude-sonnet-5-5

# ==========================================
# Optional: OpenRouter (Free Tier)
# ==========================================
# OPENROUTER_API_KEY=sk-or-your-key
# OPENROUTER_MODEL=google/gemma-4-31b-it:free
"@
$envTemplate | Set-Content -Path ".env.example" -Encoding UTF8

# Copy to actual .env if doesn't exist
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from template - PLEASE EDIT with your API keys!" -ForegroundColor Yellow
}

# Copy .env to frontend directory
if (Test-Path $frontendPath) {
    Copy-Item ".env" (Join-Path $frontendPath ".env") -Force
    Copy-Item ".env.example" (Join-Path $frontendPath ".env.example") -Force
}

Write-Host "`n============================================" -ForegroundColor Cyan
Write-Host "DEPLOYMENT COMPLETE!" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Next Steps:" -ForegroundColor Yellow
Write-Host "1. Edit .env file with your NVIDIA_API_KEY" -ForegroundColor White
Write-Host "2. Start Ollama: ollama serve" -ForegroundColor White
Write-Host "3. Pull embedding model: ollama pull nomic-embed-text" -ForegroundColor White
Write-Host "4. Start backend: .\start_backend.ps1" -ForegroundColor White
Write-Host "5. Start frontend: .\start_frontend.ps1" -ForegroundColor White
Write-Host ""
Write-Host "Access URLs:" -ForegroundColor Cyan
Write-Host "  Frontend: http://localhost:8501" -ForegroundColor White
Write-Host "  Backend API: http://localhost:8000" -ForegroundColor White
Write-Host "  API Docs: http://localhost:8000/docs" -ForegroundColor White
Write-Host ""
Write-Host "For CSR builds, use: .\build_csr.ps1" -ForegroundColor Cyan
Write-Host ""