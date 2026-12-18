@echo off
REM ===========================================================================
REM  ANYROUTER cloud build - FREE, non-BYOK, no credits needed.
REM  Model: dots-studio/dots-3-note-preview (free "can_route" vision model on
REM  anyrouter.dev). It read a dense clinical table at 100% number recall, ~44 s
REM  per call, $0. Cloud = network-bound, so concurrency actually helps here
REM  (unlike local CPU). Launch with THIS instead of run_v2.cmd to use AnyRouter.
REM
REM  Needs ANYROUTER_API_KEY in .env (already present). The free route can rate-
REM  limit under load, so concurrency is kept modest; _json_with_retry retries
REM  transient 429/502.  To change model: set ANYROUTER_MODEL below.
REM ===========================================================================

set "UVPY=C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
set "PYTHONPATH=C:\Users\aashish\Downloads\AI-Tool-Stack\venv\Lib\site-packages"

REM ---- ANYROUTER cloud (everything - text + table/figure vision - on one free model) ----
set "CSR_LLM_PROVIDER=anyrouter"
set "CSR_LLM_ROUTING=hosted"
set "ANYROUTER_MODEL=dots-studio/dots-3-note-preview"

REM ---- modest concurrency for the free route (avoids 429/502) ----
set "PIP_VISION_CONCURRENCY=3"
set "CSR_HIGH_PARALLEL=0"
set "CSR_TABLE_WORKERS=3"
set "CSR_FIGURE_WORKERS=3"
set "CSR_BUNDLE_WORKERS=2"
set "CSR_LLM_CONCURRENCY=4"
set "CSR_TLF_INSERT_BATCH=2"

REM ---- single-model: reasoning/QC/RAG off (the branch also sets these) ----
set "CSR_CLAUDE_REVIEW=0"
set "CSR_REASONING_ENABLED=0"
set "CSR_RAG_NARRATIVES=0"

REM ---- user display rules (match the other launchers) ----
set "CSR_RENUMBER_TABLES=1"
set "CSR_RENUMBER_FIGURES=1"
set "CSR_SYNOPSIS_VERBATIM_TABLE=1"
REM Testing bypass for the study-package gate (delete for production builds):
set "CSR_ALLOW_FOREIGN_POPULATION=1"

REM ---------------------------------------------------------------------------
"%UVPY%" -m streamlit run "%~dp0protocol_extractor.py" --server.port=8501 --server.headless=true --server.enableStaticServing=true --server.fileWatcherType=none --server.runOnSave=false --server.maxUploadSize=2048 --browser.gatherUsageStats=false
