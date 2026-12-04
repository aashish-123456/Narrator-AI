@echo off
REM ===========================================================================
REM  LOCAL gemma3:27b trial build (experimental on ~16 GB RAM)
REM  gemma3:27b (~17 GB) is borderline on this box: expect swap like gemma4:31b.
REM  Same CSR section rules as other launchers; only LLM-generated wording differs.
REM ===========================================================================

set "UVPY=C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
set "PYTHONPATH=C:\Users\aashish\Downloads\AI-Tool-Stack\venv\Lib\site-packages"

REM Process env wins over repo .env — keeps UI on local gemma3:27b (not cloud/OpenRouter).
set "CSR_LLM_PROVIDER=ollama"
set "CSR_LLM_ROUTING=local"
set "LLM_PROVIDER=ollama"
set "OLLAMA_API_KEY="
set "OLLAMA_BASE_URL=http://127.0.0.1:11434"
set "OLLAMA_LOCAL_URL=http://127.0.0.1:11434"
set "OLLAMA_MODEL=gemma3:27b"
set "OLLAMA_CHAT_MODEL=gemma3:27b"
set "OLLAMA_VISION_MODEL=gemma3:27b"
set "CSR_TEXT_MODEL=gemma3:27b"
set "OLLAMA_KEEP_ALIVE=-1"
set "PIP_VISION_CONCURRENCY=1"
set "CSR_HIGH_PARALLEL=0"
set "CSR_TABLE_WORKERS=1"
set "CSR_FIGURE_WORKERS=1"
set "CSR_BUNDLE_WORKERS=1"
set "CSR_LLM_CONCURRENCY=1"
set "CSR_CLAUDE_REVIEW=0"
set "CSR_REASONING_ENABLED=0"
set "CSR_RAG_NARRATIVES=0"
set "TABLE_CONFIDENCE_FLOOR=75"
set "OLLAMA_IMAGE_NUM_CTX=4096"
set "OLLAMA_TIMEOUT_SECONDS=1800"
set "CSR_JSON_CACHE=1"
set "CSR_RENUMBER_TABLES=1"
set "CSR_RENUMBER_FIGURES=1"
set "CSR_SYNOPSIS_VERBATIM_TABLE=1"
set "CSR_ALLOW_FOREIGN_POPULATION=1"
set "OLLAMA_NUM_PARALLEL=1"
set "OLLAMA_MAX_LOADED_MODELS=1"

for %%M in (gemma4:31b gemma4:e4b gemma3:12b gemma4:latest) do (
  ollama stop %%M >nul 2>&1
)

echo Warming gemma3:27b...
curl -s -m 600 http://127.0.0.1:11434/api/chat -d "{\"model\":\"gemma3:27b\",\"messages\":[{\"role\":\"user\",\"content\":\"ok\"}],\"stream\":false,\"keep_alive\":-1,\"options\":{\"num_predict\":1}}" >nul 2>&1
echo Warm-up done.

"%UVPY%" -m streamlit run "%~dp0protocol_extractor.py" --server.port=8501 --server.headless=true --server.enableStaticServing=true --server.fileWatcherType=none --server.runOnSave=false --server.maxUploadSize=2048 --browser.gatherUsageStats=false