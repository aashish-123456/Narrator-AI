<#
.SYNOPSIS
    Health check for Protocol Intelligence Platform services
.DESCRIPTION
    Verifies backend API, frontend, database, and Ollama connectivity
#>

$ErrorActionPreference = "Continue"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Protocol Intelligence Platform - Health Check" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

$allHealthy = $true

# Function to test HTTP endpoint
function Test-Endpoint {
    param(
        [string]$Name,
        [string]$Url,
        [int]$ExpectedCode = 200,
        [int]$Timeout = 5
    )
    try {
        $response = Invoke-WebRequest -Uri $Url -Method GET -TimeoutSec $Timeout -UseBasicParsing -ErrorAction Stop
        if ($response.StatusCode -eq $ExpectedCode) {
            Write-Host "[OK] ${Name}: HEALTHY (HTTP $($response.StatusCode))" -ForegroundColor Green
            return $true
        } else {
            Write-Host "[FAIL] ${Name}: UNHEALTHY (HTTP $($response.StatusCode))" -ForegroundColor Red
            return $false
        }
    } catch {
        Write-Host "[FAIL] ${Name}: UNREACHABLE ($($_.Exception.Message))" -ForegroundColor Red
        return $false
    }
}

# 1. Backend API Health
Write-Host "Checking Backend API..." -ForegroundColor Yellow
$backendHealthy = Test-Endpoint "Backend API" "http://localhost:8000/health"
$allHealthy = $allHealthy -and $backendHealthy

# 2. Frontend Health
Write-Host "`nChecking Frontend..." -ForegroundColor Yellow
$frontendHealthy = Test-Endpoint "Frontend" "http://localhost:8501/_stcore/health"
$allHealthy = $allHealthy -and $frontendHealthy

# 3. Database Check
Write-Host "`nChecking Database..." -ForegroundColor Yellow
$dbPath = "C:\AI-Tool-Stack\pip-platform\var-v2\pip.db"
if (Test-Path $dbPath) {
    Write-Host "[OK] Database file exists: $dbPath" -ForegroundColor Green
    try {
        $uvPython = "C:\Users\$env:USERNAME\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
        if (-not (Test-Path $uvPython)) {
            $uvPython = "C:\AI-Tool-Stack\.venv\Scripts\python.exe"
        }
        $pythonCode = @"
import sqlite3
conn = sqlite3.connect(r'$dbPath')
cursor = conn.cursor()
cursor.execute(\"SELECT name FROM sqlite_master WHERE type='table'\")
tables = cursor.fetchall()
print(f'Tables: {len(tables)}')
for t in tables:
    print(f'  - {t[0]}')
conn.close()
"@
        & $uvPython -c $pythonCode
        Write-Host "[OK] Database accessible" -ForegroundColor Green
    } catch {
        Write-Host "[FAIL] Database error: $($_.Exception.Message)" -ForegroundColor Red
        $allHealthy = $false
    }
} else {
    Write-Host "[FAIL] Database file not found: $dbPath" -ForegroundColor Red
    $allHealthy = $false
}

# 4. Ollama Check
Write-Host "`nChecking Ollama..." -ForegroundColor Yellow
try {
    $ollamaResponse = Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -Method GET -TimeoutSec 5 -UseBasicParsing -ErrorAction Stop
    if ($ollamaResponse.StatusCode -eq 200) {
        $models = ($ollamaResponse.Content | ConvertFrom-Json).models
        $embedModel = $models | Where-Object { $_.name -like "*nomic-embed*" }
        if ($embedModel) {
            Write-Host "[OK] Ollama running with nomic-embed-text" -ForegroundColor Green
        } else {
            Write-Host "[WARN] Ollama running but nomic-embed-text not found" -ForegroundColor Yellow
            Write-Host "  Run: ollama pull nomic-embed-text" -ForegroundColor Gray
        }
    } else {
        Write-Host "[FAIL] Ollama returned HTTP $($ollamaResponse.StatusCode)" -ForegroundColor Red
        $allHealthy = $false
    }
} catch {
    Write-Host "[FAIL] Ollama not reachable: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Start with: ollama serve" -ForegroundColor Gray
    $allHealthy = $false
}

# 5. NVIDIA API Check (if configured)
Write-Host "`nChecking NVIDIA API Configuration..." -ForegroundColor Yellow
$envPath = "C:\Users\aashish\Downloads\AI-Tool-Stack\.env"
if (Test-Path $envPath) {
    $envContent = Get-Content $envPath -Raw
    if ($envContent -match 'NVIDIA_API_KEY=nvapi-[a-zA-Z0-9_-]+') {
        Write-Host "[OK] NVIDIA_API_KEY configured" -ForegroundColor Green
    } else {
        Write-Host "[WARN] NVIDIA_API_KEY not configured in .env" -ForegroundColor Yellow
    }
} else {
    Write-Host "[WARN] .env file not found at $envPath" -ForegroundColor Yellow
}

# 6. Disk Space
Write-Host "`nChecking Disk Space..." -ForegroundColor Yellow
$drive = Get-PSDrive C
$freeGB = [math]::Round($drive.Free / 1GB, 1)
$totalGB = [math]::Round($drive.Used / 1GB + $freeGB, 1)
if ($freeGB -gt 5) {
    Write-Host "[OK] Disk space: $freeGB GB free of $totalGB GB" -ForegroundColor Green
} elseif ($freeGB -gt 1) {
    Write-Host "[WARN] Disk space low: $freeGB GB free" -ForegroundColor Yellow
} else {
    Write-Host "[FAIL] Disk space critical: $freeGB GB free" -ForegroundColor Red
    $allHealthy = $false
}

# 7. Memory
Write-Host "`nChecking Memory..." -ForegroundColor Yellow
$ram = (Get-CimInstance -ClassName Win32_ComputerSystem).TotalPhysicalMemory
$ramGB = [math]::Round($ram / 1GB, 1)
$avail = (Get-CimInstance -ClassName Win32_OperatingSystem).FreePhysicalMemory
$availGB = [math]::Round($avail / 1MB, 1)
if ($availGB -gt 4) {
    Write-Host "[OK] Memory: $availGB GB available of $ramGB GB" -ForegroundColor Green
} elseif ($availGB -gt 2) {
    Write-Host "[WARN] Memory low: $availGB GB available" -ForegroundColor Yellow
} else {
    Write-Host "[FAIL] Memory critical: $availGB GB available" -ForegroundColor Red
    $allHealthy = $false
}

# Summary
Write-Host "`n============================================" -ForegroundColor Cyan
if ($allHealthy) {
    Write-Host "OVERALL STATUS: HEALTHY [OK]" -ForegroundColor Green
} else {
    Write-Host "OVERALL STATUS: ISSUES DETECTED [FAIL]" -ForegroundColor Red
}
Write-Host "============================================" -ForegroundColor Cyan

if ($allHealthy) { exit 0 } else { exit 1 }