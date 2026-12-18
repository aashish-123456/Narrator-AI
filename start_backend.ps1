<#
.SYNOPSIS
    Start the Protocol Intelligence Platform Backend API
.DESCRIPTION
    Launches the FastAPI backend on port 8000
#>

$ErrorActionPreference = "Stop"

# Configuration
$InstallPath = "C:\AI-Tool-Stack"
$BackendPath = Join-Path $InstallPath "pip-platform\apps\api"
$UVPython = "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"

# Fallback to venv python if uv python not found
if (-not (Test-Path $UVPython)) {
    $UVPython = Join-Path $InstallPath ".venv\Scripts\python.exe"
}

if (-not (Test-Path $UVPython)) {
    Write-Error "Python not found at $UVPython"
    exit 1
}

# Set environment variables
$env:PYTHONPATH = "$BackendPath;$InstallPath\protocol_extractor_v2"
$env:UVPY = $UVPython

Write-Host "Starting PIP Backend API..." -ForegroundColor Cyan
Write-Host "Python: $UVPython" -ForegroundColor Gray
Write-Host "Path: $BackendPath" -ForegroundColor Gray
Write-Host "URL: http://localhost:8000" -ForegroundColor Green
Write-Host "Docs: http://localhost:8000/docs" -ForegroundColor Green
Write-Host ""

Set-Location $BackendPath
& $UVPython -m uvicorn pip_api.main:app --host 0.0.0.0 --port 8000 --reload