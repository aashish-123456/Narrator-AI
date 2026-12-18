<#
.SYNOPSIS
    Install Protocol Intelligence Platform as Windows Services
.DESCRIPTION
    Uses NSSM (Non-Sucking Service Manager) to install backend and frontend as Windows services
    for production deployment with auto-start on boot.
.NOTES
    Requires Administrator privileges
    Download NSSM from https://nssm.cc/download and place nssm.exe in PATH or same directory
#>

param(
    [string]$InstallPath = "C:\AI-Tool-Stack",
    [string]$NSSMPath = "nssm.exe",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

# Check Admin
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Error "This script requires Administrator privileges. Please run PowerShell as Administrator."
    exit 1
}

# Find NSSM
if (-not (Test-Path $NSSMPath)) {
    $NSSMPath = Get-Command nssm.exe -ErrorAction SilentlyContinue
    if (-not $NSSMPath) {
        Write-Error "NSSM not found. Download from https://nssm.cc/download and add to PATH or specify -NSSMPath"
        exit 1
    }
}

$UVPython = "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
if (-not (Test-Path $UVPython)) {
    $UVPython = Join-Path $InstallPath ".venv\Scripts\python.exe"
}

$BackendPath = Join-Path $InstallPath "pip-platform\apps\api"
$FrontendPath = Join-Path $InstallPath "protocol_extractor_v2"
$PythonPath = "$InstallPath\pip-platform\apps\api;$InstallPath\protocol_extractor_v2"

if ($Uninstall) {
    Write-Host "Uninstalling PIP Services..." -ForegroundColor Yellow
    & $NSSMPath stop PIP-Backend 2>$null
    & $NSSMPath remove PIP-Backend confirm 2>$null
    & $NSSMPath stop PIP-Frontend 2>$null
    & $NSSMPath remove PIP-Frontend confirm 2>$null
    Write-Host "Services uninstalled" -ForegroundColor Green
    exit 0
}

Write-Host "Installing PIP Windows Services..." -ForegroundColor Cyan
Write-Host "NSSM: $NSSMPath" -ForegroundColor Gray
Write-Host "Python: $UVPython" -ForegroundColor Gray
Write-Host ""

# Install Backend Service
Write-Host "Installing PIP-Backend service..." -ForegroundColor Yellow
& $NSSMPath install PIP-Backend "$UVPython" "-m uvicorn pip_api.main:app --host 0.0.0.0 --port 8000"
& $NSSMPath set PIP-Backend AppDirectory "$BackendPath"
& $NSSMPath set PIP-Backend AppEnvironmentExtra "PYTHONPATH=$PythonPath"
& $NSSMPath set PIP-Backend DisplayName "Protocol Intelligence Platform - Backend API"
& $NSSMPath set PIP-Backend Description "FastAPI backend for Protocol Intelligence Platform"
& $NSSMPath set PIP-Backend Start SERVICE_AUTO_START
& $NSSMPath set PIP-Backend AppStdout "$InstallPath\logs\backend_stdout.log"
& $NSSMPath set PIP-Backend AppStderr "$InstallPath\logs\backend_stderr.log"
& $NSSMPath set PIP-Backend AppRotateFiles 1
& $NSSMPath set PIP-Backend AppRotateBytes 10485760

# Install Frontend Service
Write-Host "Installing PIP-Frontend service..." -ForegroundColor Yellow
$streamlitArgs = "-m streamlit run protocol_extractor.py --server.port=8501 --server.headless=true --server.enableStaticServing=true --server.fileWatcherType=none --server.runOnSave=false --server.maxUploadSize=2048 --browser.gatherUsageStats=false"
& $NSSMPath install PIP-Frontend "$UVPython" $streamlitArgs
& $NSSMPath set PIP-Frontend AppDirectory "$FrontendPath"
& $NSSMPath set PIP-Frontend AppEnvironmentExtra "PYTHONPATH=$PythonPath"
& $NSSMPath set PIP-Frontend DisplayName "Protocol Intelligence Platform - Frontend"
& $NSSMPath set PIP-Frontend Description "Streamlit frontend for Protocol Intelligence Platform"
& $NSSMPath set PIP-Frontend Start SERVICE_AUTO_START
& $NSSMPath set PIP-Frontend AppStdout "$InstallPath\logs\frontend_stdout.log"
& $NSSMPath set PIP-Frontend AppStderr "$InstallPath\logs\frontend_stderr.log"
& $NSSMPath set PIP-Frontend AppRotateFiles 1
& $NSSMPath set PIP-Frontend AppRotateBytes 10485760

# Create logs directory
New-Item -ItemType Directory -Path (Join-Path $InstallPath "logs") -Force | Out-Null

# Start services
Write-Host "Starting services..." -ForegroundColor Yellow
& $NSSMPath start PIP-Backend
Start-Sleep -Seconds 3
& $NSSMPath start PIP-Frontend

Write-Host "" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "SERVICES INSTALLED AND STARTED" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Backend API:  http://localhost:8000" -ForegroundColor White
Write-Host "API Docs:     http://localhost:8000/docs" -ForegroundColor White
Write-Host "Frontend:     http://localhost:8501" -ForegroundColor White
Write-Host ""
Write-Host "Service Management:" -ForegroundColor Yellow
Write-Host "  Start:   nssm start PIP-Backend / PIP-Frontend" -ForegroundColor White
Write-Host "  Stop:    nssm stop PIP-Backend / PIP-Frontend" -ForegroundColor White
Write-Host "  Restart: nssm restart PIP-Backend / PIP-Frontend" -ForegroundColor White
Write-Host "  Status:  nssm status PIP-Backend / PIP-Frontend" -ForegroundColor White
Write-Host "  Logs:    $InstallPath\logs\" -ForegroundColor White
Write-Host ""
Write-Host "To uninstall: .\install_services.ps1 -Uninstall" -ForegroundColor Yellow