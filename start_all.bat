@echo off
REM ==========================================
REM Protocol Intelligence Platform - Quick Start
REM ==========================================
REM This batch file opens two command windows:
REM 1. Backend API (port 8000)
REM 2. Frontend Streamlit (port 8501)
REM ==========================================

echo Starting Protocol Intelligence Platform...
echo.

REM Check if .env exists
if not exist .env (
    echo WARNING: .env file not found!
    echo Copy .env.example to .env and add your NVIDIA_API_KEY
    echo.
    pause
)

REM Start Backend in new window
start "PIP Backend" cmd /k "powershell -ExecutionPolicy Bypass -File start_backend.ps1"

REM Wait a moment for backend to start
timeout /t 3 /nobreak >nul

REM Start Frontend in new window
start "PIP Frontend" cmd /k "powershell -ExecutionPolicy Bypass -File start_frontend.ps1"

echo.
echo ==========================================
echo Services Starting...
echo ==========================================
echo Backend API:  http://localhost:8000
echo API Docs:     http://localhost:8000/docs
echo Frontend:     http://localhost:8501
echo ==========================================
echo.
echo Press any key to close this window...
pause >nul