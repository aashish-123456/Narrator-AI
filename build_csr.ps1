<#
.SYNOPSIS
    Start the Protocol Intelligence Platform with CSR Build Configuration
.DESCRIPTION
    Launches Streamlit with optimized settings for Clinical Study Report generation
    using NVIDIA Nemotron free tier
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

# CSR-specific environment variables (NVIDIA Free Tier optimized)
$env:CSR_LLM_PROVIDER = "nvidia"
$env:CSR_LLM_ROUTING = "hosted"
$env:NVIDIA_MODEL = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
$env:CSR_HIGH_PARALLEL = "0"
$env:CSR_OPTIMIZED_BUILD = "0"
$env:CSR_TABLE_WORKERS = "6"
$env:CSR_FIGURE_WORKERS = "6"
$env:CSR_BUNDLE_WORKERS = "3"
$env:CSR_LLM_CONCURRENCY = "6"
$env:CSR_LLM_RETRY_BASE = "1.5"
$env:CSR_EXPORT_PDF = "0"
$env:CSR_JSON_CACHE = "1"
$env:CSR_JSON_CACHE_DISK = "1"
$env:CSR_RENUMBER_TABLES = "1"
$env:CSR_RENUMBER_FIGURES = "1"
$env:CSR_SYNOPSIS_VERBATIM_TABLE = "1"
$env:CSR_ALLOW_FOREIGN_POPULATION = "1"
$env:CSR_TLF_HTML_CACHE = "1"
$env:CSR_TAG_HOME_SUBSECTION = "0"
$env:CSR_FIGURE_TRIM_SECTION = "1"

Write-Host "Starting PIP Frontend with CSR Build Config..." -ForegroundColor Cyan
Write-Host "Python: $UVPython" -ForegroundColor Gray
Write-Host "Path: $FrontendPath" -ForegroundColor Gray
Write-Host "LLM: NVIDIA Nemotron (Free Tier)" -ForegroundColor Green
Write-Host "URL: http://localhost:8501" -ForegroundColor Green
Write-Host ""
Write-Host "CSR Settings:" -ForegroundColor Yellow
Write-Host "  Table Workers: $env:CSR_TABLE_WORKERS" -ForegroundColor White
Write-Host "  Figure Workers: $env:CSR_FIGURE_WORKERS" -ForegroundColor White
Write-Host "  LLM Concurrency: $env:CSR_LLM_CONCURRENCY" -ForegroundColor White
Write-Host "  JSON Cache: Enabled" -ForegroundColor White
Write-Host "  PDF Export: Disabled (faster)" -ForegroundColor White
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