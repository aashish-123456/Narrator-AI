# Install PIP Windows Services - Run as Administrator
$ErrorActionPreference = "Stop"

$InstallPath = "C:\Users\aashish\Downloads\AI-Tool-Stack"
$NSSMPath = "$InstallPath\nssm.exe"
$UVPython = "C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
$BackendPath = "$InstallPath\pip-platform\apps\api"
$FrontendPath = "$InstallPath\protocol_extractor_v2"
$PythonPath = "$InstallPath\pip-platform\apps\api;$InstallPath\protocol_extractor_v2"

Write-Host "Installing PIP Windows Services..." -ForegroundColor Cyan

# Create logs directory
New-Item -ItemType Directory -Path "$InstallPath\logs" -Force | Out-Null

# Install Backend Service
Write-Host "Installing PIP-Backend service..." -ForegroundColor Yellow
& $NSSMPath install PIP-Backend $UVPython "-m uvicorn pip_api.main:app --host 0.0.0.0 --port 8000"
& $NSSMPath set PIP-Backend AppDirectory $BackendPath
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
& $NSSMPath install PIP-Frontend $UVPython $streamlitArgs
& $NSSMPath set PIP-Frontend AppDirectory $FrontendPath
& $NSSMPath set PIP-Frontend AppEnvironmentExtra "PYTHONPATH=$PythonPath"
& $NSSMPath set PIP-Frontend DisplayName "Protocol Intelligence Platform - Frontend"
& $NSSMPath set PIP-Frontend Description "Streamlit frontend for Protocol Intelligence Platform"
& $NSSMPath set PIP-Frontend Start SERVICE_AUTO_START
& $NSSMPath set PIP-Frontend AppStdout "$InstallPath\logs\frontend_stdout.log"
& $NSSMPath set PIP-Frontend AppStderr "$InstallPath\logs\frontend_stderr.log"
& $NSSMPath set PIP-Frontend AppRotateFiles 1
& $NSSMPath set PIP-Frontend AppRotateBytes 10485760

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