@echo off
REM Launch the WORKING COPY of the Protocol Intelligence Platform extractor.
REM
REM This is protocol_extractor_v2\ -- a full copy of the tool for making edits
REM without touching the original. It shares the same backend engine, database
REM and object store (pip-platform\var) as the original.

cd /d "%~dp0"

if not exist "venv\Scripts\streamlit.exe" (
    echo [ERROR] venv not found at venv\Scripts\streamlit.exe
    pause
    exit /b 1
)

echo Starting Protocol Intelligence Platform (v2 working copy)...
echo.

venv\Scripts\streamlit.exe run protocol_extractor_v2\protocol_extractor.py

pause
