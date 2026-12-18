@echo off
REM ---------------------------------------------------------------------------
REM Launch the Protocol/Narrator v2 Streamlit app reliably.
REM
REM Why this script exists: the venv's Scripts\streamlit.exe (and Scripts\python.exe)
REM are hardwired to the broken Windows Store Python alias
REM   ...\WindowsApps\PythonSoftwareFoundation.Python.3.12_*\python.exe
REM so running "streamlit run ..." directly fails with
REM   "Unable to create process using '... python.exe ... streamlit.exe ...'".
REM
REM Fix: run Streamlit as a module through the working uv-managed CPython 3.12,
REM with the venv's site-packages on PYTHONPATH so all deps resolve.
REM ---------------------------------------------------------------------------

set "UVPY=C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
set "PYTHONPATH=C:\Users\aashish\Downloads\AI-Tool-Stack\venv\Lib\site-packages"

REM ---------------------------------------------------------------------------
REM LLM ENDPOINT: ANTHROPIC (CLAUDE) for the ENTIRE CSR build -- text, narratives, AND the
REM  table/figure VISION reads all run on Claude's cloud API. This is the reliable path on this
REM  15.7 GB laptop: gemma4:31b (16 GB) OOM-crashes here (3 proven attempts), and Claude has no local
REM  RAM limit, reads clinical tables/figures accurately, and is pay-per-use (no Ollama-Cloud 402 wall).
REM  REQUIRES: ANTHROPIC_API_KEY set in .env (ANTHROPIC_API_KEY=sk-ant-...), with billing/credits.
REM  If that key is missing the tool silently falls back to local Ollama -- so the key MUST be present.
REM  NOTE: the uploaded document's text + page images are sent to the Anthropic API (they leave this
REM  machine); that is inherent to using Claude and is what you asked for.
REM LOCAL OLLAMA (free) build -- gemma3:12b (8.2 GB) for BOTH text extraction and table/figure VISION.
REM  Why gemma3:12b and not gemma4:31b: the 31b model (16 GB resident, CPU quant) uses essentially all
REM  of this box's 15.7 GB RAM, so the OS kills the process mid-build (proven: 3 OOM crashes, 0 tables).
REM  gemma3:12b fits comfortably, is vision-capable (reads clinical tables/figures), and is free/local --
REM  nothing leaves the machine. Deterministic ruled tables are captured with ZERO LLM calls regardless;
REM  the model only reads hard/borderless tables, figures and scanned-page OCR.
REM Default CSR path: Ollama Cloud gemma4:31b (text + vision) from protocol_extractor_v2\.env + OLLAMA_API_KEY.
REM Do not set CSR_LLM_PROVIDER=ollama or CSR_LLM_ROUTING=local here — that overrides .env and forces localhost.
REM ---- CLOUD build on NVIDIA nemotron-3.5-super-vl-120b (ACTIVE) -- ALL builds run on NVIDIA's free
REM  developer endpoint (https://integrate.api.nvidia.com/v1). This model reads clinical tables/figures
REM  at ~100%% number recall and has NO local RAM limit. It is a REASONING model, but the provider
REM  (_openai_complete) already sends enable_thinking=False + max_tokens>=6144 for integrate.api.nvidia.com,
REM  so every call returns clean JSON with 0 reasoning-token waste (verified ~18 s/call, content populated).
REM  Needs NVIDIA_API_KEY + NVIDIA_MODEL in .env (already present); .env is loaded before pip_bridge's
REM  provider selection, so the nvidia branch activates. Concurrency is kept MODERATE for the free tier's
REM  rate limits (the UI summary retry adds a 1.5 s backoff + 2nd attempt, so a transient 429 self-heals).
set "CSR_LLM_PROVIDER=nvidia"
set "CSR_LLM_ROUTING=hosted"
REM FASTER swap (benchmarked ~2x vs 120b, 11/11 recall, clean JSON). Fallback: nemotron-3.5-super-vl-120b-a12b.
set "NVIDIA_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
REM TUNED DOWN for the NVIDIA FREE tier. CSR_HIGH_PARALLEL=0 + CSR_OPTIMIZED_BUILD=0 stop
REM  csr_speed.apply_parallel_workers from forcing CSR_TABLE_WORKERS up to 24-30, which hammers the
REM  free tier with concurrent calls -> 429s -> each call retries 4x (backoff) -> multi-HOUR builds.
REM  "optimized=0" lowers PARALLELISM ONLY; it does NOT skip work (summaries/routing/figures all run),
REM  so output quality is identical -- just fewer simultaneous requests. Raise these on a paid tier.
set "CSR_HIGH_PARALLEL=0"
set "CSR_OPTIMIZED_BUILD=0"
set "CSR_TABLE_WORKERS=6"
set "CSR_FIGURE_WORKERS=6"
set "CSR_TLF_INSERT_BATCH=3"
set "CSR_BUNDLE_WORKERS=1"
set "CSR_LLM_CONCURRENCY=6"
set "CSR_LLM_RETRY_BASE=1.5"
REM Word export: skip in-template PDF (saves tens of minutes on 150+ page CSRs). PDF can be
REM  rendered on demand from the finished .docx in Composer. apply_build_env also defaults this to 0.
set "CSR_EXPORT_PDF=0"
REM TLF HTML cache speeds "Rebuild CSR" when Step 1 session is unchanged (same table summaries/grids).
set "CSR_TLF_HTML_CACHE=1"
set "CSR_TAG_HOME_SUBSECTION=0"
set "CSR_FIGURE_TRIM_SECTION=1"
REM ---- PAID / higher-rate API tier (comment FREE block above, uncomment below) ----
REM  Target ~20-30 min Step 1 LLM; still keep CSR_EXPORT_PDF=0 unless you need PDF in Downloads.
REM set "CSR_HIGH_PARALLEL=1"
REM set "CSR_OPTIMIZED_BUILD=1"
REM set "CSR_TABLE_WORKERS=24"
REM set "CSR_FIGURE_WORKERS=10"
REM set "CSR_BUNDLE_WORKERS=3"
REM set "CSR_LLM_CONCURRENCY=24"
REM ---- Previous OpenRouter gemma-4-31b build (switch back by uncommenting these + commenting the NVIDIA block): ----
REM set "CSR_LLM_PROVIDER=openrouter"  & set "CSR_LLM_ROUTING=hosted"  & set "OPENROUTER_MODEL=google/gemma-4-31b-it"
REM set "CSR_TABLE_WORKERS=24"  & set "CSR_FIGURE_WORKERS=8"  & set "CSR_BUNDLE_WORKERS=3"  & set "CSR_LLM_CONCURRENCY=24"
REM ---- FREE LOCAL build on gemma4:e4b (commented; works but ~25x too slow on CPU for a full build) ----
REM set "CSR_LLM_PROVIDER=ollama"  & set "CSR_LLM_ROUTING=local"  & set "OLLAMA_BASE_URL=http://127.0.0.1:11434"
REM set "OLLAMA_MODEL=gemma4:e4b" & set "OLLAMA_CHAT_MODEL=gemma4:e4b" & set "CSR_TEXT_MODEL=gemma4:e4b" & set "OLLAMA_VISION_MODEL=gemma4:e4b"
REM set "CSR_TABLE_WORKERS=1" & set "CSR_FIGURE_WORKERS=1" & set "CSR_LLM_CONCURRENCY=1"
REM  (for gemma3:12b local instead, swap the four model names above to gemma3:12b)
REM ---- To switch back to the full-Claude (Anthropic) build, comment the local lines above and set: ----
REM set "CSR_LLM_PROVIDER=anthropic"  (needs ANTHROPIC_API_KEY with credits in .env)
REM set "ANTHROPIC_MODEL=claude-sonnet-5-5"
REM set "OLLAMA_BASE_URL=http://127.0.0.1:11434"
REM set "CSR_TABLE_WORKERS=3"  & set "CSR_FIGURE_WORKERS=3"
REM ---- OR: OPENROUTER cloud build (big models, NO local RAM limit). Comment the local block above and: ----
REM   1) put your key in .env:        OPENROUTER_API_KEY=sk-or-v1-....
REM   2) pick a VISION, non-Chinese, :free model id from https://openrouter.ai/models
REM      (filter Prompt pricing = FREE, Input modalities = Image). Verified free+vision on this account:
REM        google/gemma-4-31b-it:free      (Google - SAME family as the local gemma4:31b)  <- default
REM        google/gemma-4-26b-a4b-it:free  (Google, MoE, faster)
REM        nvidia/nemotron-3.5-super-vl:free (NVIDIA)
REM      NOTE: google/gemma-3-27b-it:free was RETIRED from the free tier (now paid) -- do not use it.
REM   3) uncomment these four lines:
REM set "CSR_LLM_PROVIDER=openrouter"
REM set "CSR_LLM_ROUTING=hosted"
REM set "OPENROUTER_MODEL=google/gemma-4-31b-it:free"
REM set "CSR_TABLE_WORKERS=1"  & set "CSR_FIGURE_WORKERS=1"  & set "CSR_LLM_CONCURRENCY=1"
REM  Free tier = 20 req/min and 50 req/DAY (1000/day after a one-time $10 top-up). A full CSR build makes
REM  dozens-100+ vision calls, so 50/day will stop mid-build -- keep concurrency 1 and expect the $10 cap.
REM  Document text + page images are sent to OpenRouter's upstream providers (leave this machine).
REM Table/Figure numbering (user rule): ONE sequential scheme -- Table 1..N / Figure 1..N -- with the
REM original SOURCE number shown in brackets, e.g. "Table 1 (S1): ...". Keeps numbering consistent
REM while preserving the protocol/supplement number for traceability. REM-out to keep raw source nums.
set "CSR_RENUMBER_TABLES=1"
set "CSR_RENUMBER_FIGURES=1"
REM CSR §2 Synopsis (user rule): drop the protocol's OWN synopsis table in verbatim (protocol labels +
REM  values exactly, sub-tables kept), instead of the ICH form with empty 'result' rows to fill. Falls
REM  back to the ICH two-column form automatically if the protocol synopsis text can't be parsed.
set "CSR_SYNOPSIS_VERBATIM_TABLE=1"
REM §2 Table 1 = ICH synopsis like Nov 13 CSR; Table 2 = template + protocol endpoints (Amendment 4.1).
set "CSR_SYNOPSIS_TABLE1_MODE=ich"
set "CSR_SYNOPSIS_TABLE1_USE_HTML=0"
set "CSR_SYNOPSIS_STRUCTURED=0"
set "CSR_SYNOPSIS_NATIVE_TABLES=0"
set "CSR_SYNOPSIS_TABLE1_BACKFILL=1"
set "CSR_SYNOPSIS_METHODOLOGY_FULL=1"
REM Optional pre-build §2 writer input: set CSR_SYNOPSIS_OVERRIDES=path\to\csr_synopsis_overrides.json
set "CSR_SYNOPSIS_TABLE2_MODE=template"
REM Required with CSR_SYNOPSIS_VERBATIM=1 or build_csr_synopsis skips LLM enrichment entirely.
set "CSR_SYNOPSIS_TABLE2_LLM=1"
REM To re-enable the hybrid Ollama-draft + Claude-QC build instead: set CSR_LLM_PROVIDER=hybrid,
REM  CSR_HYBRID_VISION=claude, CSR_CLAUDE_REVIEW=1, CSR_REVIEW_MODEL=claude-sonnet-5-5 (needs
REM  ANTHROPIC_API_KEY in .env). To use Ollama CLOUD: drop CSR_LLM_ROUTING=local (needs OLLAMA_API_KEY).
REM ---------------------------------------------------------------------------

REM ---------------------------------------------------------------------------
REM TESTING BYPASS (remove for production / real study builds):
REM   CSR_ALLOW_FOREIGN_POPULATION=1 lets foreign / cross-study documents through
REM   the Study Package Integrity gate and populates them AS-IS (no quarantine),
REM   so a CSR can be built from an arbitrary set of uploaded PDFs for testing.
REM   Delete the next line to restore study-isolation (foreign docs quarantined).
set "CSR_ALLOW_FOREIGN_POPULATION=1"
REM   CSR_ENFORCE_STUDY_PACKAGE stays unset (0) = gate is advisory, never a hard block.
REM ---------------------------------------------------------------------------

REM ---------------------------------------------------------------------------
REM ICH-anchored RAG narrative gap-fill: fills otherwise-empty sections (e.g. §9.7.2
REM Determination of Sample Size, §9.8.1 Protocol Amendments) with semantically
REM retrieved source content instead of leaving them "Not available". Default is OFF
REM (opt-in); enabled here so the tool's "Build CSR" matches the reviewed output. It
REM never overwrites a populated deterministic section. Delete to revert to off.
set "CSR_RAG_NARRATIVES=1"
REM ---------------------------------------------------------------------------

REM --server.enableStaticServing=true lets the app serve the uploaded SAP from
REM  <app>\static\ at http://localhost:8501/app/static/... -- the copyable §9.7.1 link.
REM --server.fileWatcherType=none + --server.runOnSave=false DISABLE Streamlit's source watcher.
REM   Without this, editing the CSR module files while the app is running makes Streamlit re-import
REM   them, which can corrupt sys.modules and crash with
REM   "AttributeError: 'NoneType' object has no attribute '__dict__'" inside dataclasses (@dataclass
REM   + `from __future__ import annotations`). With the watcher off, code changes are picked up only
REM   on a manual restart of this script -- the intended workflow here.
REM --server.maxUploadSize raises Streamlit's DEFAULT 200 MB per-file upload cap to 2 GB.
REM   Without this, a large combined Protocol+SAP+TLF PDF is silently rejected by the
REM   uploader ("File must be 200.0MB or smaller") -- which reads as "intake won't let me
REM   upload". --browser.gatherUsageStats=false drops a startup telemetry ping.

REM ---------------------------------------------------------------------------
REM UNLOAD STRAY BIG MODELS before launch so none sits resident and starves the
REM  gemma3:12b (8.2 GB) build. A leftover gemma4:31b (20 GB) / mistral-small3.2
REM  (15 GB) / gpt-oss:20b (13 GB) / gemma4:latest (9.6 GB) resident = RAM pressure
REM  on this 15.7 GB box -> the build thrashes/swaps -> vision reads time out ->
REM  tables silently dropped and multi-hour runs. "ollama stop" is a no-op if the
REM  model is not loaded, so these are always safe. nomic-embed-text stays (tiny,
REM  needed for RAG retrieval). gemma3:12b is loaded on demand by the build itself.
for %%M in (gemma4:31b mistral-small3.2:latest gpt-oss:20b gemma4:latest llama3.2-vision:11b llava:7b) do (
  ollama stop %%M >nul 2>&1
)
REM ---------------------------------------------------------------------------
"%UVPY%" -m streamlit run "%~dp0protocol_extractor.py" --server.port=8501 --server.headless=true --server.enableStaticServing=true --server.fileWatcherType=none --server.runOnSave=false --server.maxUploadSize=2048 --browser.gatherUsageStats=false
