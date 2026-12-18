@echo off
REM Launch the healthcare chatbot through the project venv.
REM
REM Why this file: `streamlit` is not on the system PATH, and the default
REM `python` on this machine is the Windows Store stub with none of the
REM project's packages installed. Running `streamlit run healthcare_chatbot1.py`
REM from a plain shell therefore fails with "streamlit is not recognized" --
REM which looks like the app is broken when it is only unreachable.
REM
REM Calling the venv's streamlit.exe by full path sidesteps activation entirely.

cd /d "%~dp0"

if not exist "venv\Scripts\streamlit.exe" (
    echo [ERROR] venv not found at venv\Scripts\streamlit.exe
    echo Create it with:  python -m venv venv ^&^& venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo Starting Healthcare Chatbot...
echo   chat       : Ollama Cloud    ^(gemma3:12b^)
echo   embeddings : Ollama local    ^(nomic-embed-text^)
echo.
echo Make sure the Ollama app is running - embeddings need it.
echo.

venv\Scripts\streamlit.exe run healthcare_chatbot1.py

pause
