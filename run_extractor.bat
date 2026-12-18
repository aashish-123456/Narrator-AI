@echo off
REM Launch the standalone Protocol Intelligence Platform extractor.
REM
REM Uses the venv's streamlit by full path: `streamlit` is not on this machine's
REM PATH, and the default `python` is the Windows Store stub with none of the
REM project's packages -- so a plain `streamlit run` would fail with
REM "streamlit is not recognized".

cd /d "%~dp0"

if not exist "venv\Scripts\streamlit.exe" (
    echo [ERROR] venv not found at venv\Scripts\streamlit.exe
    echo Create it with:  python -m venv venv ^&^& venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo Starting Protocol Intelligence Platform...
echo   extraction : 18-agent pipeline (pip-platform)
echo   vision      : Ollama (set OLLAMA_API_KEY in .env for flowcharts/scans/borderless tables)
echo.

venv\Scripts\streamlit.exe run protocol_extractor.py

pause
