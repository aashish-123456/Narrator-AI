<#
.SYNOPSIS
    Start the Protocol Intelligence Platform Frontend (Streamlit)
.DESCRIPTION
    Launches the Streamlit frontend on port 8501
#>

$ErrorActionPreference = "Stop"

# Configuration
$InstallPath = "C:\AI-Tool-Stack"
$FrontendPath = Join-Path $InstallPath "protocol_extractor_v2"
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
$env:PYTHONPATH = "$InstallPath\pip-platform\apps\api;$FrontendPath"
$env:UVPY = $UVPython

Write-Host "Starting PIP Frontend (Streamlit)..." -ForegroundColor Cyan
Write-Host "Python: $UVPython" -ForegroundColor Gray
Write-Host "Path: $FrontendPath" -ForegroundColor Gray
Write-Host "URL: http://localhost:8501" -ForegroundColor Green
Write-Host ""

Set-Location $FrontendPath
& $UVPython -m streamlit run protocol_extractor.py `
    --server.port=8501 `
    --server.headless=true `
    --server.enableStaticServing=true `
    --server.fileWatcherType=none `
    --server.runOnSave=false `
    --server.maxUploadSize=2048 `
    --browser.gatherUsageStats=false