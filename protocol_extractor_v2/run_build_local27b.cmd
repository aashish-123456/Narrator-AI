@echo off
REM Full CLI CSR build: local gemma3:27b (protocol + TLF + Word). Hours on 16 GB CPU.
set "UVPY=C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
set "PYTHONPATH=C:\Users\aashish\Downloads\AI-Tool-Stack\venv\Lib\site-packages"
cd /d "%~dp0"
ollama stop gemma4:31b >nul 2>&1
ollama stop gemma3:12b >nul 2>&1
"%UVPY%" csr_tool\build_local27b_csr.py
pause