@echo off
REM ===========================================================================
REM  LOCAL gemma4:31b build (Phase 37.0.1 optimised path)
REM  Goal: run the WHOLE build (extraction + CSR) on local Ollama gemma4:31b,
REM  as fast as this 16 GB box allows. Launch with this instead of run_v2.cmd.
REM
REM  Why this is different from run_v2.cmd (which uses CLOUD OpenRouter @ 24x
REM  parallel): a local 31B model is ONE instance on ONE box, so every request
REM  MUST be serial (concurrency = 1) or the 20 GB model OOM/thrashes. The speed
REM  comes NOT from parallelism but from:
REM    1. OLLAMA_KEEP_ALIVE=-1  -> the model is loaded ONCE and stays resident,
REM       so ~120 serial calls never pay the 20 GB reload tax between calls.
REM       (This is the single biggest local win; new in adapters/llm.py.)
REM    2. Deterministic-first extraction -> ruled tables cost 0 LLM; only genuinely
REM       hard tables/figures hit the model (already in TableIntelligence._extract).
REM    3. All stray big models unloaded first -> maximum RAM for the 31B.
REM
REM  HARDWARE REALITY: gemma4:31b is 20 GB; this box is ~15.7 GB. The model pages
REM  from disk during inference, so each hard-table call is slow. Expect this to
REM  help a reload-dominated 90 min a LOT, but 30 min is NOT guaranteed on 16 GB.
REM  If it stays slow, either add RAM or switch OLLAMA_MODEL to gemma3:12b (fits).
REM ===========================================================================

set "UVPY=C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
set "PYTHONPATH=C:\Users\aashish\Downloads\AI-Tool-Stack\venv\Lib\site-packages"

REM ---- LOCAL Ollama, single model, EVERYTHING on gemma4:31b (text + vision) ----
set "CSR_LLM_PROVIDER=ollama"
set "CSR_LLM_ROUTING=local"
set "OLLAMA_BASE_URL=http://127.0.0.1:11434"
set "OLLAMA_LOCAL_URL=http://127.0.0.1:11434"
set "OLLAMA_MODEL=gemma4:31b"
set "OLLAMA_CHAT_MODEL=gemma4:31b"
set "OLLAMA_VISION_MODEL=gemma4:31b"
set "CSR_TEXT_MODEL=gemma4:31b"
REM Keep the 20 GB model resident between calls (-1 = forever). THE key local speedup.
set "OLLAMA_KEEP_ALIVE=-1"
REM OPTIMIZATIONS for 31b on 16 GB (model exceeds RAM, so trim every avoidable byte/token):
REM  - smaller image context window -> less KV-cache RAM (more room for weights) + faster prompt-eval
set "OLLAMA_IMAGE_NUM_CTX=4096"
REM  - a long client timeout so a slow (swapping) vision call COMPLETES instead of being cut off at 10 min
set "OLLAMA_TIMEOUT_SECONDS=2400"

REM ---- SERIAL everything (one 31B request at a time; higher values OOM on 16 GB) ----
set "PIP_VISION_CONCURRENCY=1"
set "CSR_HIGH_PARALLEL=0"
set "CSR_TABLE_WORKERS=1"
set "CSR_FIGURE_WORKERS=1"
set "CSR_BUNDLE_WORKERS=1"
set "CSR_LLM_CONCURRENCY=1"
set "CSR_TLF_INSERT_BATCH=1"

REM ---- single-model reasoning/QC/RAG OFF (no second model may co-reside on 16 GB) ----
set "CSR_CLAUDE_REVIEW=0"
set "CSR_REASONING_ENABLED=0"
set "CSR_RAG_NARRATIVES=0"

REM ---- user display rules (match run_v2.cmd) ----
set "CSR_RENUMBER_TABLES=1"
set "CSR_RENUMBER_FIGURES=1"
set "CSR_SYNOPSIS_VERBATIM_TABLE=1"
REM Testing bypass for the study-package gate (delete for production builds):
set "CSR_ALLOW_FOREIGN_POPULATION=1"

REM ---------------------------------------------------------------------------
REM  Server-side Ollama settings that prevent concurrent 31B loads. These only
REM  take effect if the Ollama SERVER is (re)started with them in its environment.
REM  If Ollama already runs as a background service, set these in its service env
REM  and restart it; otherwise `ollama serve` picks them up from here.
set "OLLAMA_NUM_PARALLEL=1"
set "OLLAMA_MAX_LOADED_MODELS=1"
set "OLLAMA_KEEP_ALIVE=-1"

REM ---- free RAM: unload every big model EXCEPT gemma4:31b + nomic-embed ----
for %%M in (gemma4:e4b gemma4:latest mistral-small3.2:latest gpt-oss:20b llama3.2-vision:11b llava:7b gemma3:12b) do (
  ollama stop %%M >nul 2>&1
)

REM ---- warm-load gemma4:31b so the FIRST build call is already hot ----
echo Warming gemma4:31b (first load of a 20 GB model on 16 GB can take a few minutes)...
curl -s -m 600 http://127.0.0.1:11434/api/chat -d "{\"model\":\"gemma4:31b\",\"messages\":[{\"role\":\"user\",\"content\":\"ok\"}],\"stream\":false,\"keep_alive\":-1,\"options\":{\"num_predict\":1}}" >nul 2>&1
echo Warm-up done.

REM ---------------------------------------------------------------------------
"%UVPY%" -m streamlit run "%~dp0protocol_extractor.py" --server.port=8501 --server.headless=true --server.enableStaticServing=true --server.fileWatcherType=none --server.runOnSave=false --server.maxUploadSize=2048 --browser.gatherUsageStats=false
