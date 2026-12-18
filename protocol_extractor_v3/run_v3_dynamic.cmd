@echo off
REM ===========================================================================
REM  v3 DYNAMIC build -- NVIDIA cloud (FREE tier) + P2 dynamic routing ON.
REM
REM  Identical to run_v2_nvidia.cmd in every pipeline/model/quality setting, plus
REM  the two P2 feature flags that turn ON the section-NAME-driven dynamic routing:
REM
REM    CSR_USE_REGISTRY=1     -> P1 registry is the authoritative evidence source
REM    CSR_DYNAMIC_ROUTING=1  -> P2 routes the registry to the ICH-E3 outline BY NAME
REM
REM  With both UNSET (run_v2_nvidia.cmd) the tool behaves exactly as before. Use
REM  this launcher to build in dynamic mode and compare against the legacy output.
REM ===========================================================================

set "UVPY=C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
set "PYTHONPATH=C:\Users\aashish\Downloads\AI-Tool-Stack\venv\Lib\site-packages"

REM ---- provider: NVIDIA cloud (OpenAI-compatible) ----
set "CSR_LLM_PROVIDER=nvidia"
set "CSR_LLM_ROUTING=hosted"
set "NVIDIA_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
set "CSR_TEXT_MODEL="
set "OLLAMA_VISION_MODEL="

REM ---- FREE tier -> tuned down to avoid the 429 retry storm ----
set "PIP_VISION_CONCURRENCY=4"
set "CSR_HIGH_PARALLEL=0"
set "CSR_OPTIMIZED_BUILD=0"
set "CSR_TABLE_WORKERS=6"
set "CSR_FIGURE_WORKERS=6"
set "CSR_BUNDLE_WORKERS=1"
set "CSR_LLM_CONCURRENCY=6"
set "CSR_LLM_RETRY_BASE=1.5"
set "CSR_TLF_INSERT_BATCH=3"

set "OLLAMA_TIMEOUT_SECONDS=600"
set "CSR_JSON_CACHE=1"

REM ---- single cloud model: local-only QC/RAG off ----
set "CSR_CLAUDE_REVIEW=0"
set "CSR_REASONING_ENABLED=0"
set "CSR_RAG_NARRATIVES=0"

REM ---- user display rules (match the other launchers) ----
set "CSR_RENUMBER_TABLES=0"
set "CSR_RENUMBER_FIGURES=1"
set "CSR_SYNOPSIS_VERBATIM_TABLE=1"
REM Testing bypass for the study-package gate (delete for production builds):
set "CSR_ALLOW_FOREIGN_POPULATION=1"

REM ===== P2 dynamic routing ON (the only difference vs run_v2_nvidia.cmd) =====
set "CSR_USE_REGISTRY=1"
set "CSR_DYNAMIC_ROUTING=1"

REM ---------------------------------------------------------------------------
"%UVPY%" -m streamlit run "%~dp0protocol_extractor.py" --server.port=8501 --server.headless=true --server.enableStaticServing=true --server.fileWatcherType=none --server.runOnSave=false --server.maxUploadSize=2048 --browser.gatherUsageStats=false
