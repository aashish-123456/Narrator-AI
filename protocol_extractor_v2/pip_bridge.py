"""Bridge: run the Protocol Intelligence Platform pipeline from Streamlit.

The extraction engine lives in `pip-platform/apps/api/pip_api` (18 agents, the
coverage engine, the exporters). This module is the only thing that knows how to
call it, so the Streamlit UI stays a UI and none of the agent code is duplicated.

What it does that the FastAPI service does for the web app:
  * boots the engine in-process against SQLite + local object storage
  * points the LLM escalation path at Ollama (Cloud or local)
  * runs the pipeline and collects progress events for a live progress bar
  * renders each page with its regions drawn on top (the "highlighting")
  * hands back the exports the OutputGenerator agent produced

Colours match the product spec: green = extracted, yellow = needs review,
red = failed, blue = processing, grey = pending.
"""
from __future__ import annotations

import asyncio
import threading
import hashlib
import io
import os
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# --- make the engine importable, and configure it BEFORE it is imported -------
# pip_api reads its settings at import time, so these env vars have to be set
# first or the LLM provider and database would be resolved from stale defaults.
#
# Resolve the project root by walking upward until pip-platform is found, so this
# module works whether it lives at the repo root or in a copy one level down
# (protocol_extractor_v2/). The v2 copy deliberately shares the same backend
# engine, database and object store as the original.
def _find_root() -> Path:
    here = Path(__file__).resolve().parent
    for cand in (here, *here.parents):
        if (cand / "pip-platform" / "apps" / "api").exists():
            return cand
    return here  # fall back; imports below will surface a clear error


_ROOT = _find_root()
_V2 = Path(__file__).resolve().parent
_ENGINE = _ROOT / "pip-platform" / "apps" / "api"
if str(_V2) not in sys.path:
    sys.path.insert(0, str(_V2))
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(_ROOT / ".env")
# Also load a .env next to this module (protocol_extractor_v2/.env); load_dotenv does NOT override
# vars already set by the root .env, so this only ADDS keys the root lacks (e.g. ANTHROPIC_API_KEY
# placed here) -- fixes the "key in the wrong .env" trap.
try:
    from pathlib import Path as _P
    load_dotenv(_P(__file__).resolve().parent / ".env")
except Exception as _csr_exc:
    swallow(_csr_exc, "pip_bridge")
# Accept the Anthropic key under ANY letter case (users often write `anthropic_api_key`).
if not os.environ.get("ANTHROPIC_API_KEY"):
    _ak = next((v for k, v in list(os.environ.items())
                if k.lower() == "anthropic_api_key" and v), None)
    if _ak:
        os.environ["ANTHROPIC_API_KEY"] = _ak
if not os.environ.get("NVIDIA_API_KEY"):
    _nk = next((v for k, v in list(os.environ.items())
                if k.lower() == "nvidia_api_key" and v), None)
    if _nk:
        os.environ["NVIDIA_API_KEY"] = _nk

# Isolated database + object store for the v2 working copy.
#
# SQLite allows only one writer, and a lock is file-wide. When v2 shared
# pip-platform/var/pip.db with the original tool and the chatbot, a big write in
# one process (e.g. a force re-extract deleting ~1200 rows) collided with any
# other running instance's open connection -> "database is locked". Giving v2
# its own var directory removes that contention entirely: run as many apps as
# you like, they no longer touch the same file.
#
# Trade-off: v2 starts with an empty library -- extractions made in the original
# tool are not visible here, and vice versa. For a working copy that is the point.
_VAR = _ROOT / "pip-platform" / "var-v2"
_VAR.mkdir(parents=True, exist_ok=True)


def _record_llm_telemetry(*, model: str, cached: bool, has_images: bool) -> None:
    """Append one line per LLM JSON call for cost/latency audits (unified visibility)."""
    try:
        import json as _json
        import time as _time

        path = _VAR / "llm_call_audit.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as _f:
            _f.write(
                _json.dumps(
                    {
                        "ts": _time.time(),
                        "model": model,
                        "cached": cached,
                        "has_images": has_images,
                        "source": "pip_bridge._cached_json",
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    except Exception as _csr_exc:
        swallow(_csr_exc, "pip_bridge")


os.environ.setdefault("DATABASE_URL", f"sqlite:///{(_VAR / 'pip.db').as_posix()}")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("STORAGE_ROOT", str(_VAR / "objects"))
os.environ.setdefault("QUEUE_BACKEND", "inprocess")
os.environ.setdefault("EVENT_BACKEND", "memory")

# Escalation path -> Ollama. Cloud if a key exists (fast, vision-capable),
# otherwise the local daemon. Without either, extraction still completes; it
# just cannot interpret diagrams or read scanned pages, and says so.
#
# Vision model: gemma4:31b (Google). This is the one Western, image-capable model
# available on Ollama Cloud that actually works -- the previous default
# gemma3:12b was RETIRED on 2026-07-15 (Cloud returns "model was retired"), and
# gemini-3-flash-preview is retired too, mistral-large needs a paid tier, and the
# nemotron models reject image input. Verified: gemma4:31b reads the CONSORT
# flowchart and scanned pages correctly. Override with OLLAMA_VISION_MODEL in
# .env if a better model becomes available (or you add an Anthropic/OpenAI key).
import csr_llm_routing as _llm_route  # noqa: E402

_routing_mode = _llm_route.routing_mode()
_HYBRID = False                                 # set below for CSR_LLM_PROVIDER=hybrid
if os.getenv("CSR_LLM_PROVIDER", "").strip().lower() == "hybrid" and os.getenv("ANTHROPIC_API_KEY"):
    # HYBRID: local Ollama does the cheap TEXT work (what it does well); Claude (Anthropic) does the
    # VISION reads -- table/figure images that Ollama hallucinates -- AND rescues any Ollama call that
    # fails or returns nothing. Default gateway is local Ollama; the Claude gateway is built on demand
    # in _cached_json. Enable with CSR_LLM_PROVIDER=hybrid + ANTHROPIC_API_KEY (+ a local Ollama).
    _local_url = os.getenv("OLLAMA_LOCAL_URL", "http://127.0.0.1:11434").strip()
    os.environ["LLM_PROVIDER"] = "ollama"
    os.environ["OLLAMA_BASE_URL"] = _local_url
    os.environ.setdefault("OLLAMA_MODEL", "gemma4:latest")
    os.environ.pop("OLLAMA_API_KEY", None)      # local Ollama needs no key; never use Ollama Cloud here
    os.environ["CSR_TEXT_MODEL"] = ""           # no extra Ollama text-model routing
    os.environ.setdefault("ANTHROPIC_MODEL", "claude-opus-5-5")
    os.environ["CSR_LLM_ROUTE_STATUS"] = "HYBRID"
    _HYBRID = True
elif os.getenv("CSR_LLM_PROVIDER", "").strip().lower() == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
    # Use the Anthropic API (Claude) for extraction AND table/figure VISION instead of Ollama. The
    # built-in AnthropicProvider sends images natively and reads clinical tables accurately, and it is
    # pay-per-use (no 402 "add credits" quota wall that Ollama Cloud hits). Enable with
    # CSR_LLM_PROVIDER=anthropic + ANTHROPIC_API_KEY (+ optional ANTHROPIC_MODEL, default below).
    os.environ["LLM_PROVIDER"] = "anthropic"
    os.environ.setdefault("ANTHROPIC_MODEL", "claude-opus-5-5")
    os.environ["CSR_TEXT_MODEL"] = ""          # disable Ollama text-model routing (_route_target)
    os.environ.pop("OLLAMA_API_KEY", None)      # make sure nothing re-routes back to Ollama Cloud
    os.environ["CSR_LLM_ROUTE_STATUS"] = "ANTHROPIC"
elif os.getenv("CSR_LLM_PROVIDER", "").strip().lower() == "openrouter" and os.getenv("OPENROUTER_API_KEY"):
    # OPENROUTER cloud for the WHOLE build (text + table/figure VISION). Runs big models (default
    # google/gemma-4-31b-it) in the cloud with NO local RAM limit. OpenRouter is OpenAI-compatible at
    # /api/v1; OllamaProvider pointed at openrouter.ai takes the _openai_complete path (chat.completions,
    # images as image_url). Text + vision both on OPENROUTER_MODEL (CSR_TEXT_MODEL/OLLAMA_VISION_MODEL
    # cleared so a stale local model name can't leak onto the cloud endpoint). _json_with_retry handles
    # the free tier's 429s; the PAID google/gemma-4-31b-it slug has no shared-pool throttle.
    _or_model = os.getenv("OPENROUTER_MODEL", "google/gemma-4-31b-it").strip()
    os.environ["LLM_PROVIDER"]    = "ollama"
    os.environ["OLLAMA_BASE_URL"] = "https://openrouter.ai/api"   # provider appends "/v1"
    os.environ["OLLAMA_MODEL"]    = _or_model
    os.environ["OLLAMA_CHAT_MODEL"] = _or_model
    os.environ["OLLAMA_API_KEY"]  = os.getenv("OPENROUTER_API_KEY", "")
    os.environ["CSR_LLM_ROUTING"] = "hosted"                      # NOT local -> hosted_call_blocked() False
    os.environ["CSR_TEXT_MODEL"] = ""                             # no stale local text-model routing
    os.environ["OLLAMA_VISION_MODEL"] = ""                        # no stale local vision-model routing
    # SINGLE-MODEL ENFORCEMENT (user rule): EVERY table/figure/text/population call must be this one
    # cloud model -- NO Anthropic (Claude) and NO other local Ollama model. Turn OFF the Claude QC
    # review, the GPT-OSS reasoning side-model, and the local-embedding RAG (nomic-embed), and point
    # the borderless-TLF fallback at the SAME model. Drop ANTHROPIC_API_KEY so claude_json_sync no-ops.
    os.environ["CSR_CLAUDE_REVIEW"]    = "0"
    os.environ["CSR_REASONING_ENABLED"] = "0"
    os.environ["CSR_RAG_NARRATIVES"]   = "0"
    os.environ["CSR_TLF_FALLBACK_MODEL"] = _or_model
    os.environ.pop("ANTHROPIC_API_KEY", None)
    os.environ["CSR_LLM_ROUTE_STATUS"] = "OPENROUTER"
elif os.getenv("CSR_LLM_PROVIDER", "").strip().lower() == "nvidia" and os.getenv("NVIDIA_API_KEY"):
    # NVIDIA cloud (https://integrate.api.nvidia.com/v1) -- OpenAI-compatible, free developer tier.
    # Default google/gemma-3-27b-it is a FREE, VISION-capable endpoint (bigger than local 12b).
    # NOTE: gemma-4-31b-it is "Downloadable" on NVIDIA (self-host), not a free hosted endpoint, so it
    # is not the default here. OllamaProvider pointed at integrate.api.nvidia.com takes the
    # _openai_complete path (chat.completions, images as image_url).
    _nv_model = os.getenv("NVIDIA_MODEL", "google/gemma-3-27b-it").strip()
    os.environ["LLM_PROVIDER"]    = "ollama"
    os.environ["OLLAMA_BASE_URL"] = "https://integrate.api.nvidia.com"   # provider appends "/v1"
    os.environ["OLLAMA_MODEL"]    = _nv_model
    os.environ["OLLAMA_CHAT_MODEL"] = _nv_model
    os.environ["OLLAMA_API_KEY"]  = os.getenv("NVIDIA_API_KEY", "")
    os.environ["CSR_LLM_ROUTING"] = "hosted"
    os.environ["CSR_TEXT_MODEL"] = ""
    os.environ["OLLAMA_VISION_MODEL"] = ""
    os.environ["CSR_CLAUDE_REVIEW"]    = "0"
    os.environ["CSR_REASONING_ENABLED"] = "0"
    os.environ["CSR_RAG_NARRATIVES"]   = "0"
    os.environ["CSR_TLF_FALLBACK_MODEL"] = _nv_model
    os.environ.pop("ANTHROPIC_API_KEY", None)
    os.environ["CSR_LLM_ROUTE_STATUS"] = "NVIDIA"
elif os.getenv("CSR_LLM_PROVIDER", "").strip().lower() == "anyrouter" and os.getenv("ANYROUTER_API_KEY"):
    # ANYROUTER cloud (https://anyrouter.dev/api/v1) for the WHOLE build (text + vision). Same
    # OpenAI-compatible path as OpenRouter: OllamaProvider pointed at anyrouter.dev takes
    # _openai_complete (chat.completions, images as image_url). Default model dots-3-note-preview is
    # a FREE, non-BYOK (can_route), vision-capable route that read a dense clinical table at 100%
    # number recall (44 s/call). _json_with_retry handles free-route 429/502; the model emits a
    # "Thinking Process:" preamble before the JSON, which _coerce_json salvages.
    _ar_model = os.getenv("ANYROUTER_MODEL", "dots-studio/dots-3-note-preview").strip()
    os.environ["LLM_PROVIDER"]    = "ollama"
    os.environ["OLLAMA_BASE_URL"] = "https://anyrouter.dev/api"   # provider appends "/v1"
    os.environ["OLLAMA_MODEL"]    = _ar_model
    os.environ["OLLAMA_CHAT_MODEL"] = _ar_model
    os.environ["OLLAMA_API_KEY"]  = os.getenv("ANYROUTER_API_KEY", "")
    os.environ["CSR_LLM_ROUTING"] = "hosted"                      # NOT local -> hosted_call_blocked() False
    os.environ["CSR_TEXT_MODEL"] = ""                             # no stale local text-model routing
    os.environ["OLLAMA_VISION_MODEL"] = ""                        # no stale local vision-model routing
    os.environ["CSR_CLAUDE_REVIEW"]    = "0"
    os.environ["CSR_REASONING_ENABLED"] = "0"
    os.environ["CSR_RAG_NARRATIVES"]   = "0"
    os.environ["CSR_TLF_FALLBACK_MODEL"] = _ar_model
    os.environ.pop("ANTHROPIC_API_KEY", None)
    os.environ["CSR_LLM_ROUTE_STATUS"] = "ANYROUTER"
elif os.getenv("OLLAMA_API_KEY") and _routing_mode != "local":
    # Hard-assign (not setdefault) so these values win even if the shell or a
    # prior Streamlit run already exported something into the environment.
    os.environ["LLM_PROVIDER"]   = "ollama"
    os.environ["OLLAMA_BASE_URL"] = "https://ollama.com"
    # gemma4:31b is vision-capable on Ollama Cloud; override with OLLAMA_VISION_MODEL.
    os.environ["OLLAMA_MODEL"]    = os.getenv("OLLAMA_VISION_MODEL", "gemma4:31b")
    os.environ["OLLAMA_API_KEY"]  = os.getenv("OLLAMA_API_KEY", "")
elif _routing_mode == "local":
    _local_url = os.getenv("OLLAMA_LOCAL_URL", "http://127.0.0.1:11434").strip()
    os.environ.pop("OLLAMA_API_KEY", None)
    if _llm_route.is_local_url(_local_url):
        os.environ["LLM_PROVIDER"] = "ollama"
        os.environ["OLLAMA_BASE_URL"] = _local_url
        os.environ["CSR_LLM_ROUTE_STATUS"] = "LOCAL"
    else:
        os.environ["CSR_LLM_ROUTE_STATUS"] = "BLOCKED_NON_LOCAL_URL"

import fitz  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from pip_api.adapters.events import bus  # noqa: E402
from pip_api.adapters.storage import doc_key, storage  # noqa: E402
from pip_api.db.base import init_db, session_scope  # noqa: E402

# init_db() runs Base.metadata.create_all() on every call, with no internal guard, so each
# library render / document load re-issued a CREATE-TABLE-IF-NOT-EXISTS reflection pass against
# SQLite. The schema does not change at runtime, so run it once per process and skip thereafter.
_DB_READY = False


def _ensure_db() -> None:
    global _DB_READY
    if _DB_READY:
        return
    init_db()
    _DB_READY = True

# get_settings() is @lru_cache'd. If pip_api was already imported in a prior
# Streamlit run (same process), the cached Settings object retains stale values
# — OLLAMA_MODEL would be the old default and OCR escalation would never fire.
# Clear the cache HERE, after all env vars are set and before the pipeline runs.
from pip_api.config import get_settings as _get_settings  # noqa: E402
_get_settings.cache_clear()

# After the routing block set LLM_PROVIDER and the cache is cleared, rebind the LLM adapters'
# module-level `settings` to fresh values so build_provider() picks the chosen provider (llm.py binds
# `settings = get_settings()` AT IMPORT; a stale binding made build_provider wrongly return Ollama),
# and patch the frontier providers' complete() to accept the gateway's json_object/think kwargs
# (only OllamaProvider accepts them natively, else a Claude call raises "unexpected keyword argument").
try:
    from pip_api.adapters import llm as _llm_adapters  # noqa: E402
    _llm_adapters.settings = _get_settings()

    def _patch_json_object(_cls):
        _orig = getattr(_cls, "complete", None)
        if _orig is None or getattr(_orig, "_json_object_patched", False):
            return

        async def _complete(self, *, system, prompt, images=None, max_tokens=4096,
                            think=None, json_object=False, **_ignore):
            if json_object:
                system = (system or "") + ("\n\nRespond with ONLY a single valid JSON object "
                                           "-- no prose, no markdown, no code fences.")
            return await _orig(self, system=system, prompt=prompt, images=images,
                               max_tokens=max_tokens)

        _complete._json_object_patched = True
        _cls.complete = _complete

    _patch_json_object(getattr(_llm_adapters, "AnthropicProvider", None))
    _patch_json_object(getattr(_llm_adapters, "OpenAIProvider", None))
except Exception as _csr_exc:
    swallow(_csr_exc, "pip_bridge")

from pip_api.db.models import (  # noqa: E402
    Document,
    DocStatus,
    ExportArtifact,
    IndexEntry,
    Organization,
    Page,
    Region,
    RegionStatus,
    User,
)
from pip_api.services.bootstrap import bootstrap_org  # noqa: E402
from pip_api.services.pipeline import run_extraction  # noqa: E402


# --------------------------------------------------------------------------
# v2-only: gemma4 (cloud vision) is reserved for image-based PAGES only.
#
# A page that carries a real text layer (native or hybrid) stays entirely on the
# old, fast, deterministic path -- text from the text layer, tables from
# pdfplumber, figures stored as-is. That path was good and it is free, so we do
# not spend cloud calls on it: figure descriptions, diagram interpretation,
# borderless-table vision recovery and the text-only classification/metadata
# escalations are all suppressed for those pages.
#
# gemma4 fires for exactly one thing: the full-page OCR of a genuinely
# image-only (scanned) page -- the case where there is no text layer at all and
# a vision model is the only way to read the page. That path is the OCR
# Consensus agent, so we key on its system prompt: only calls that carry an
# image AND come from that agent reach the cloud; everything else falls back to
# the deterministic result.
#
# Applied as an import-time monkeypatch, so it affects only THIS process (the v2
# tool). The shared agent code and the v1 tool are untouched.
# --------------------------------------------------------------------------
import image_batch as _imgbatch  # noqa: E402

from pip_api.adapters import llm as _llm  # noqa: E402

_REAL_JSON = _llm.LLMGateway.json   # the genuine gateway.json, captured before any patch
_ORIG_JSON = _REAL_JSON             # reassigned to the caching wrapper once it is defined (below)
_SCANNED_OCR_MARKER = "OCR Consensus Agent"  # OCRConsensus system prompt, scanned pages
_TABLE_MARKER = "Table Intelligence Agent"   # TableIntelligence system prompt, hard tables


# One persistent event loop for synchronous LLM calls made outside the pipeline
# (CSR title page, criteria, table summaries). asyncio.run() creates AND closes a
# fresh loop each call, which orphans the LLM gateway's httpx async client on a
# closed loop -> "Event loop is closed" errors after the first call (so only the first
# summary generates, the rest come back blank). One long-lived loop, run in its OWN
# daemon thread, keeps that client valid across all calls AND lets us submit work
# whether or not the caller's thread is itself inside a running loop (current Streamlit
# runs the whole script inside an asyncio loop, which forbids run_until_complete here).
_LLM_LOOP = None
_LLM_THREAD = None
_LLM_LOCK = threading.Lock()


def _llm_loop():
    """The persistent LLM event loop, started once in a background daemon thread."""
    global _LLM_LOOP, _LLM_THREAD
    if _LLM_LOOP is not None and not _LLM_LOOP.is_closed():
        return _LLM_LOOP
    with _LLM_LOCK:
        if _LLM_LOOP is None or _LLM_LOOP.is_closed():
            _LLM_LOOP = asyncio.new_event_loop()
            _LLM_THREAD = threading.Thread(target=_LLM_LOOP.run_forever, daemon=True)
            _LLM_THREAD.start()
    return _LLM_LOOP


def run_sync(coro):
    """Run a coroutine to completion on the persistent LLM loop and return its result.
    Submitted thread-safely, so it works from Streamlit's script thread (which is itself
    inside a running loop) and keeps the gateway's async client valid across every call.
    Safe to call from several worker threads at once: each submission is interleaved on the
    one shared loop, so N concurrent I/O-bound model calls run concurrently (see run_many)."""
    return asyncio.run_coroutine_threadsafe(coro, _llm_loop()).result()


def run_many(make_coro, items, *, max_workers: int = 4):
    """Run one coroutine per item CONCURRENTLY on the shared LLM loop, preserving order.

    `make_coro(item)` returns a fresh awaitable for each item. Independent model calls (one
    per figure, one per TLF table) are I/O-bound HTTP requests, so submitting them together
    and awaiting as a batch turns a serial wait of N calls into ~ceil(N/concurrency) — without
    changing any individual call or its result. Exceptions are returned in place (not raised),
    so one failed item never aborts the batch. `max_workers` bounds in-flight calls."""
    results: list = [None] * len(items)
    if not items:
        return results
    width = max(1, int(max_workers))
    loop = _llm_loop()
    for start in range(0, len(items), width):
        chunk = list(enumerate(items))[start:start + width]
        futs = []
        for idx, item in chunk:
            try:
                fut = asyncio.run_coroutine_threadsafe(make_coro(item), loop)
            except Exception as e:                       # couldn't even schedule it
                results[idx] = e
                fut = None
            futs.append((idx, fut))
        for idx, fut in futs:
            if fut is None:
                continue
            try:
                results[idx] = fut.result()
            except Exception as e:
                results[idx] = e
    return results


# ---- transparent response cache for the JSON gateway --------------------------------------
# A full CSR build fans out dozens of SERIAL model calls (title page + each section + one per
# TLF table + one per figure). Re-building after a small edit, or re-rendering the same page,
# repeats the exact same (model, system, prompt, image) calls. This in-memory, content-
# addressed cache makes those repeats instant WITHOUT changing any output: identical inputs
# return the identical response object the model already produced this session. Only successful
# responses are cached (never a blocked/empty one), so a transient failure is retried, not
# frozen. Per-process (clears on app restart); disable with CSR_JSON_CACHE=0.
_JSON_CACHE: dict = {}
_JSON_CACHE_LOCK = threading.Lock()
_JSON_CACHE_ENABLED = os.getenv("CSR_JSON_CACHE", "1").strip().lower() not in ("0", "false", "no", "off")
# Bump to invalidate every persisted entry at once (e.g. after a change to how a response is stored).
_JSON_CACHE_VERSION = "v1"
# Disk-persistent layer: the in-memory _JSON_CACHE clears on every app restart, and because the app
# runs with the file-watcher OFF, every code edit forces a restart -> the next build re-runs every
# table-summary and figure-vision model call from cold (tens of minutes). Persisting each genuine
# response to disk, keyed identically, lets the FIRST build after a restart reuse the previous
# build's answers. Same guard as memory (only real answers are stored); the reviewer's Regenerate
# appends a nonce -> a different key -> a genuine re-run; a changed prompt yields a new key (old
# entries are simply orphaned, never served stale). Disable with CSR_JSON_CACHE=0 (both layers) or
# CSR_JSON_CACHE_DISK=0 (disk only); clear by deleting the directory below.
_JSON_DISK_ENABLED = _JSON_CACHE_ENABLED and os.getenv(
    "CSR_JSON_CACHE_DISK", "1").strip().lower() not in ("0", "false", "no", "off")
_JSON_DISK_DIR = _VAR / "json_response_cache"


def _json_disk_path(key: str) -> Path:
    return _JSON_DISK_DIR / key[:2] / (key + ".json")


def _json_disk_get(key: str):
    """Rehydrate a previously persisted LLMResponse for `key`, or None. Full fidelity: LLMResponse
    is a plain dataclass (text/provider/model/tokens/data), so no lossy shim is needed."""
    if not _JSON_DISK_ENABLED:
        return None
    try:
        import json as _json
        p = _json_disk_path(key)
        if not p.is_file():
            return None
        d = _json.loads(p.read_text(encoding="utf-8"))
        return _llm.LLMResponse(
            text=d.get("text", "") or "", provider=d.get("provider", "") or "",
            model=d.get("model", "") or "", input_tokens=int(d.get("input_tokens", 0) or 0),
            output_tokens=int(d.get("output_tokens", 0) or 0),
            cost_usd=float(d.get("cost_usd", 0.0) or 0.0), data=d.get("data"))
    except Exception:
        return None


def _json_disk_put(key: str, resp) -> None:
    """Persist a genuine response atomically (temp file + os.replace), sharded by key prefix.
    Never raises into the model path."""
    if not _JSON_DISK_ENABLED:
        return
    try:
        import json as _json
        p = _json_disk_path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "text": getattr(resp, "text", "") or "",
            "provider": getattr(resp, "provider", "") or "",
            "model": getattr(resp, "model", "") or "",
            "input_tokens": getattr(resp, "input_tokens", 0) or 0,
            "output_tokens": getattr(resp, "output_tokens", 0) or 0,
            "cost_usd": getattr(resp, "cost_usd", 0.0) or 0.0,
            "data": getattr(resp, "data", None),
        }
        tmp = p.with_name(p.name + ".tmp." + uuid.uuid4().hex[:8])
        tmp.write_text(_json.dumps(payload, default=str, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except Exception as _csr_exc:
        swallow(_csr_exc, "pip_bridge")


def _json_cache_key(model: str, system: str, prompt: str, images, max_tokens: int) -> str:
    h = hashlib.sha256()
    for part in (_JSON_CACHE_VERSION, model or "", system or "", prompt or "", str(int(max_tokens or 0))):
        h.update(part.encode("utf-8", "ignore"))
        h.update(b"\x00")
    for img in (images or []):
        try:
            raw = img if isinstance(img, (bytes, bytearray)) else str(img).encode("utf-8", "ignore")
            h.update(hashlib.sha256(raw).digest())
        except Exception:
            h.update(b"?")
        h.update(b"\x00")
    return h.hexdigest()


def _is_cacheable(resp) -> bool:
    """Cache only a genuine, usable answer -- never a blocked/empty placeholder, so failures
    are retried rather than pinned."""
    if resp is None or getattr(resp, "provider", "") == "blocked":
        return False
    data = getattr(resp, "data", None)
    if isinstance(data, dict) and data:
        return True
    return bool((getattr(resp, "text", "") or "").strip())


# ---- text-only model routing --------------------------------------------------------------
# A figure/table vision READ genuinely needs the big vision model (gemma4:31b). The many
# TEXT-ONLY extraction calls (title page, each §-section, synopsis enrichment) do not, and the
# 31B model is the slow part. Routing text-only calls to a faster text model cuts that latency;
# the vision path is untouched. `CSR_TEXT_MODEL` selects it (empty, or equal to the vision
# model, disables routing and keeps everything on gemma4:31b). Thread-safe: one dedicated,
# high-budget gateway per text model, built lazily and reused across the parallel workers.
_VISION_MODEL = os.getenv("OLLAMA_MODEL", "gemma4:31b")
_TEXT_MODEL = os.getenv("CSR_TEXT_MODEL", "gemma4:31b").strip()
_OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "").strip()  # route image reads here if set
_TEXT_GATEWAYS: dict = {}
_TEXT_GW_LOCK = threading.Lock()


_REPAIR_VISION_GWS: dict = {}
_REPAIR_VISION_GW_LOCK = threading.Lock()


def use_dedicated_repair_vision() -> bool:
    """True when broken-table / retry-figure reads should use CSR_VISION_REPAIR_* not the default gateway."""
    prov = os.getenv("CSR_VISION_REPAIR_PROVIDER", "nvidia").strip().lower()
    return prov not in ("", "0", "off", "false", "no", "same", "default", "mirror")


def repair_vision_gateway():
    """Separate vision gateway for selective extraction repair (defaults to integrate.api.nvidia.com).

    Env:
      CSR_VISION_REPAIR_PROVIDER — ``nvidia`` (default), ``openrouter``, or ``same`` to reuse ``gateway()``.
      CSR_VISION_REPAIR_MODEL — overrides ``NVIDIA_MODEL`` / ``OPENROUTER_MODEL`` for this path only.
    """
    prov = os.getenv("CSR_VISION_REPAIR_PROVIDER", "nvidia").strip().lower()
    if prov in ("", "0", "off", "false", "no", "same", "default", "mirror"):
        return _llm.gateway()
    if prov == "nvidia":
        key = os.getenv("NVIDIA_API_KEY", "").strip()
        if not key:
            return _llm.gateway()
        model = (
            os.getenv("CSR_VISION_REPAIR_MODEL", "").strip()
            or os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b").strip()
        )
        base = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com").strip()
        cache_key = f"nvidia:{model}"
    elif prov == "openrouter":
        key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not key:
            return _llm.gateway()
        model = (
            os.getenv("CSR_VISION_REPAIR_MODEL", "").strip()
            or os.getenv("OPENROUTER_MODEL", "google/gemma-4-31b-it").strip()
        )
        base = "https://openrouter.ai/api"
        cache_key = f"openrouter:{model}"
    else:
        return _llm.gateway()

    with _REPAIR_VISION_GW_LOCK:
        gw = _REPAIR_VISION_GWS.get(cache_key)
        if gw is None:
            oprov = _llm.OllamaProvider(model, base, key)
            gw = _llm.LLMGateway(oprov, budget=10 ** 9)
            _REPAIR_VISION_GWS[cache_key] = gw
    return gw


def vision_json_gateway(*, repair: bool = False):
    """Gateway for table/figure vision JSON (``_ORIG_JSON``); ``repair=True`` uses NVIDIA repair route when configured."""
    if repair and use_dedicated_repair_vision():
        return repair_vision_gateway()
    return _llm.gateway()


def _text_gateway(model: str):
    """A cached LLMGateway whose Ollama provider serves `model`, on the same endpoint/key as the
    configured provider. High budget so text extraction is never throttled."""
    gw = _TEXT_GATEWAYS.get(model)
    if gw is not None:
        return gw
    with _TEXT_GW_LOCK:
        gw = _TEXT_GATEWAYS.get(model)
        if gw is None:
            prov = _llm.OllamaProvider(model, _llm.settings.ollama_base_url,
                                       _llm.settings.ollama_api_key)
            gw = _llm.LLMGateway(prov, budget=10 ** 9)
            _TEXT_GATEWAYS[model] = gw
    return gw


def _route_target(self, images):
    """Pick the gateway for this call: the faster text model for a text-only call when routing
    is on, otherwise the caller's own (vision) gateway. Returns (gateway, effective_model)."""
    own_model = getattr(getattr(self, "provider", None), "model", "") or ""
    # VISION routing: an image read (table/figure/scanned OCR) must run on a VISION-CAPABLE model.
    # Route image calls to OLLAMA_VISION_MODEL when it differs from the caller's own model (no-op when
    # equal). Covers the table-vision reader too, since it funnels back through _cached_json -> here.
    if images and _OLLAMA_VISION_MODEL and _OLLAMA_VISION_MODEL != own_model:
        try:
            return _text_gateway(_OLLAMA_VISION_MODEL), _OLLAMA_VISION_MODEL
        except Exception:
            return self, own_model
    route = bool(not images) and bool(_TEXT_MODEL) and _TEXT_MODEL not in (own_model, _VISION_MODEL, "")
    if route:
        try:
            return _text_gateway(_TEXT_MODEL), _TEXT_MODEL
        except Exception:
            return self, own_model
    return self, own_model


_ANTHROPIC_GW = None
_ANTHROPIC_GW_LOCK = threading.Lock()


_ANTHROPIC_GWS: dict = {}       # per-model gateways (e.g. a faster model for QC reviews)


def _anthropic_gateway(model: str = None):
    """A cached LLMGateway backed by the Anthropic (Claude) provider -- for the hybrid VISION path, the
    Ollama-failure rescue, and QC reviews. `model` None uses ANTHROPIC_MODEL; pass a different model
    (e.g. a faster Sonnet for the review layer) to get a separate cached gateway. High budget so a
    build is never throttled."""
    _m = (model or os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")).strip()
    with _ANTHROPIC_GW_LOCK:
        gw = _ANTHROPIC_GWS.get(_m)
        if gw is None:
            prov = _llm.AnthropicProvider(os.getenv("ANTHROPIC_API_KEY", ""), _m)
            gw = _llm.LLMGateway(prov, 10 ** 9)
            _ANTHROPIC_GWS[_m] = gw
        return gw


async def _hybrid_resp(ollama_gw, system, prompt, images, max_tokens):
    """HYBRID routing: Ollama does whatever it CAN; Claude handles the errors.
    Every call (text AND table/figure vision) is tried on Ollama first; if it fails, errors, or comes
    back empty/unusable, it ESCALATES to Claude. Vision policy via CSR_HYBRID_VISION:
      * 'ollama' (default) -> Ollama reads the image first, Claude only on a failed/empty read;
      * 'claude'           -> image reads go STRAIGHT to Claude (use this if table numbers come out
                              wrong, because an Ollama vision MIS-read is usually SILENT -- it returns
                              a confident but wrong table that passes the usability check, so the
                              auto-escalation can't catch it; only Claude reading the image can)."""
    if images and os.getenv("CSR_HYBRID_VISION", "ollama").strip().lower() == "claude":
        try:
            return await _REAL_JSON(_anthropic_gateway(), system=system, prompt=prompt,
                                    images=images, max_tokens=max_tokens)
        except Exception:
            return await _REAL_JSON(ollama_gw, system=system, prompt=prompt,
                                    images=images, max_tokens=max_tokens)
    try:
        resp = await _REAL_JSON(ollama_gw, system=system, prompt=prompt, images=images,
                                max_tokens=max_tokens)
    except Exception:
        resp = None
    if _is_cacheable(resp):                         # Ollama succeeded -> keep its result
        return resp
    return await _REAL_JSON(_anthropic_gateway(), system=system, prompt=prompt, images=images,
                            max_tokens=max_tokens)   # Ollama errored/empty -> Claude does it


_SALVAGE_CTRL = {10: "\\n", 13: "\\r", 9: "\\t", 8: "\\b", 12: "\\f"}


def _salvage_json(text):
    """Recover a usable dict from a near-miss JSON reply the gateway could not parse: escape raw
    control chars inside strings (literal newlines/tabs in a markdown table value -> illegal JSON),
    and close an unterminated string + any open {}/[] in order (truncation). Returns a dict or None.
    Keeps the already-complete fields so the table/figure survives instead of being dropped."""
    import json as _j, re as _r
    if not text:
        return None
    t = text.strip()
    m = _r.search(r"```(?:json)?\s*(.*?)```", t, _r.S)
    if m:
        t = m.group(1).strip()
    s0 = t.find("{")
    if s0 == -1:
        return None
    t = t[s0:]
    try:
        return _j.loads(t)
    except Exception as _csr_exc:
        swallow(_csr_exc, "pip_bridge")
    out, stack, in_str, esc = [], [], False, False
    for ch in t:
        o = ord(ch)
        if in_str:
            if esc:
                out.append(ch); esc = False
            elif ch == "\\":
                out.append(ch); esc = True
            elif ch == '"':
                out.append(ch); in_str = False
            elif o in _SALVAGE_CTRL:
                out.append(_SALVAGE_CTRL[o])
            elif o < 0x20:
                out.append("\\u%04x" % o)
            else:
                out.append(ch)
        else:
            if ch == '"':
                out.append(ch); in_str = True
            elif ch in "{[":
                stack.append("}" if ch == "{" else "]"); out.append(ch)
            elif ch in "}]":
                if stack and stack[-1] == ch:
                    stack.pop()
                out.append(ch)
            else:
                out.append(ch)
    repaired = "".join(out)
    if in_str:
        if repaired.endswith("\\"):
            repaired = repaired[:-1]
        repaired += '"'
    repaired = _r.sub(r",\s*$", "", repaired.rstrip())
    repaired = _r.sub(r'"[^"\\]*"\s*:\s*$', "", repaired.rstrip())
    repaired = _r.sub(r",\s*$", "", repaired.rstrip())
    while stack:
        repaired += stack.pop()
    try:
        return _j.loads(repaired)
    except Exception:
        return None


def _apply_json_salvage(resp):
    """If the gateway returned data=None but there IS text, recover a dict so the table/figure that
    produced it is not dropped. Never raises."""
    try:
        if resp is not None and getattr(resp, "data", None) is None:
            txt = getattr(resp, "text", "") or ""
            if txt.strip():
                salvaged = _salvage_json(txt)
                if salvaged is not None:
                    resp.data = salvaged
    except Exception as _csr_exc:
        swallow(_csr_exc, "pip_bridge")
    return resp


_LLM_RETRIES = int(os.getenv("CSR_LLM_RETRIES", "4"))
_LLM_RETRY_BASE = float(os.getenv("CSR_LLM_RETRY_BASE", "3.0"))   # exp backoff 3,6,12,24s


# ---- VISION FALLBACK (USER Dec-23): NVIDIA is always tried first. When an IMAGE request to NVIDIA
# fails (e.g. its "content safety screening is temporarily unavailable" 503), the same request is
# tried on OpenRouter vision models in order until one answers. Text-only requests never re-route.
#   OPENROUTER_API_KEY          key for openrouter.ai (fallback is off when unset)
#   CSR_VISION_FALLBACK_MODELS  comma-separated, tried in order (default below)
#   CSR_VISION_FALLBACK=0       turn the fallback off
# Default order: particle-1 transcribed a scanned protocol page with 100% word accuracy incl. ±/≥/≤
# (benchmark Dec-23); openrouter/free auto-picks any free model with capacity; Gemma 4 as last resort.
_VISION_FB_DEFAULT = ("particle-ai/particle-1:free,openrouter/free,"
                      "google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free")
_VISION_FB_GWS: dict = {}
_VISION_FB_LOCK = threading.Lock()


def _vision_fallback_gateways() -> list:
    if os.getenv("CSR_VISION_FALLBACK", "1").strip().lower() in ("0", "false", "no", "off"):
        return []
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    models = [] if not key else [m.strip() for m in (os.getenv("CSR_VISION_FALLBACK_MODELS", "").strip()
                                  or os.getenv("CSR_VISION_FALLBACK_MODEL", "").strip()
                                  or _VISION_FB_DEFAULT).split(",") if m.strip()]
    out = []
    with _VISION_FB_LOCK:
        for m in models:
            gw = _VISION_FB_GWS.get(m)
            if gw is None:
                gw = _llm.LLMGateway(_llm.OllamaProvider(m, "https://openrouter.ai/api", key),
                                     budget=10 ** 9)
                _VISION_FB_GWS[m] = gw
            out.append(gw)
    # USER (Dec-23): Hugging Face router, NVIDIA's own vision model (Nemotron-3.5-Super-VL) hosted by
    # third-party providers (independent of NVIDIA's API). Inserted right after the first OpenRouter
    # model. Needs HF_TOKEN in .env; model overridable with CSR_VISION_FALLBACK_HF_MODEL.
    hf_key = (os.getenv("HF_TOKEN", "") or os.getenv("HUGGINGFACE_API_KEY", "")).strip()
    if not hf_key:                                   # older setting name, only if it IS an HF token
        _fvk = os.getenv("CSR_FIGURE_VISION_KEY", "").strip()
        hf_key = _fvk if _fvk.startswith("hf_") else ""
    if hf_key and os.getenv("CSR_VISION_FALLBACK_HF", "1").strip().lower() not in ("0", "false", "no", "off"):
        hf_model = (os.getenv("CSR_VISION_FALLBACK_HF_MODEL", "").strip()
                    or "nvidia/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-BF16")
        with _VISION_FB_LOCK:
            hf_gw = _VISION_FB_GWS.get("hf:" + hf_model)
            if hf_gw is None:
                hf_gw = _llm.LLMGateway(_llm.OllamaProvider(hf_model, "https://router.huggingface.co",
                                                            hf_key), budget=10 ** 9)
                _VISION_FB_GWS["hf:" + hf_model] = hf_gw
        out.insert(min(1, len(out)), hf_gw)
    # USER (Dec-24): Google Gemini (free tier) as the THIRD fallback, after the OpenRouter models.
    # Measured on the deucrictibant protocol: gemini-flash-lite-latest read Table S2 49/49 (0
    # invented), Figure S2 20/20 and the forest plot S4 60/60 values. Needs GEMINI_API_KEY.
    gem_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gem_key:                                   # older setting name, only if it IS a Google key
        _gk = os.getenv("CSR_FIGURE_VISION_KEY", "").strip()
        gem_key = _gk if _gk.startswith(("AIza", "AQ.")) else ""
    if gem_key and os.getenv("CSR_VISION_FALLBACK_GEMINI", "1").strip().lower() not in ("0", "false", "no", "off"):
        gem_models = [m.strip() for m in (os.getenv("CSR_VISION_FALLBACK_GEMINI_MODELS", "").strip()
                      or "gemini-flash-lite-latest,gemini-flash-latest,gemma-4-31b-it").split(",") if m.strip()]
        with _VISION_FB_LOCK:
            for m in gem_models:
                gw = _VISION_FB_GWS.get("gemini:" + m)
                if gw is None:
                    gw = _llm.LLMGateway(_GeminiProvider(m, gem_key), budget=10 ** 9)
                    _VISION_FB_GWS["gemini:" + m] = gw
                out.append(gw)
    return out


class _GeminiProvider(_llm.OllamaProvider):
    """Google Gemini through its OpenAI-compatible endpoint. Same request/response code as the other
    hosted providers; only the endpoint address differs (it has no '/v1' suffix)."""
    _GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"

    def __init__(self, model: str, api_key: str):
        super().__init__(model, self._GEMINI_BASE.rstrip("/"), api_key)

    def _get_client(self):
        from openai import AsyncOpenAI
        return AsyncOpenAI(api_key=self.api_key, base_url=self._GEMINI_BASE,
                           timeout=float(os.getenv("CSR_VISION_FALLBACK_TIMEOUT", "180")))


def _resp_empty(resp) -> bool:
    return resp is None or (getattr(resp, "data", None) is None
                            and not (getattr(resp, "text", "") or "").strip())


async def _nvidia_stream_json(target, *, system, prompt, images, max_tokens):
    """USER (Dec-24): NVIDIA image request as a STREAM. If NVIDIA starts answering (first content
    chunk) within CSR_VISION_FIRST_RESPONSE_SECONDS (default 40 s), keep reading until it finishes;
    if it is silent for that long, raise TimeoutError so the caller hands over to the free fallback.
    The request is built exactly like the engine adapter's _openai_complete (same image encoding,
    thinking disabled, same token floor) and the reply is parsed with the adapter's _coerce_json."""
    import asyncio as _aio
    import base64 as _b64
    prov = target.provider
    try:
        first_s = float(os.getenv("CSR_VISION_FIRST_RESPONSE_SECONDS", "40"))
    except Exception:
        first_s = 40.0
    content = [{"type": "text", "text": prompt}]
    for img in _llm._nonempty_images(images):
        content.append({"type": "image_url", "image_url": {
            "url": f"data:{_llm._image_media_type(img)};base64,{_b64.b64encode(img).decode()}"}})
    client = prov._get_client()
    try:
        stream = await _aio.wait_for(client.chat.completions.create(
            model=prov.model, max_tokens=max(max_tokens or 0, 6144), stream=True,
            response_format={"type": "json_object"},
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": content}]),
            timeout=first_s)
        it = stream.__aiter__()
        parts: list = []
        loop = _aio.get_event_loop()
        deadline = loop.time() + first_s
        started = False
        while True:
            try:
                if started:
                    chunk = await it.__anext__()
                else:
                    chunk = await _aio.wait_for(it.__anext__(), timeout=max(0.1, deadline - loop.time()))
            except StopAsyncIteration:
                break
            delta = chunk.choices[0].delta if getattr(chunk, "choices", None) else None
            piece = (getattr(delta, "content", None) or "") if delta is not None else ""
            if piece:
                parts.append(piece)
                if not started:
                    started = True
                    print(f"[vision] NVIDIA started answering -> waiting for the full reply", flush=True)
            elif not started and loop.time() >= deadline:
                raise _aio.TimeoutError()
        text = "".join(parts)
    finally:
        try:
            await client.close()
        except Exception:
            pass
    r = _llm.LLMResponse(text, prov.name, prov.model, 0, 0, cost_usd=0.0)
    r.data = _llm._coerce_json(text)
    return r


async def vision_json_with_fallback(target, *, system, prompt, images=None, max_tokens=4096):
    """NVIDIA (primary gateway) first; for an IMAGE request that comes back empty (provider error), try
    the OpenRouter fallback models in order. Same signature / return value as gateway.json."""
    if images and _vision_fallback_gateways() and os.getenv("CSR_VISION_PREFER_FALLBACK", "0").strip().lower() in (
            "1", "true", "yes", "on"):
        # USER (Dec-24): while NVIDIA's image service is degraded (hangs / invents values), image
        # requests can go to the free fallback models FIRST; NVIDIA is tried only if they all fail.
        _r = await vision_json_fallback_only(system=system, prompt=prompt, images=images,
                                             max_tokens=max_tokens)
        if _r is not None:
            return _r
    if images and _vision_fallback_gateways():
        # USER (Dec-24): NVIDIA image requests can HANG instead of failing (no reply for minutes; the
        # provider timeout is OLLAMA_TIMEOUT_SECONDS, e.g. 40 min). Cap the NVIDIA image attempt so a
        # hang hands over to the fallback quickly. Normal NVIDIA image reads take ~18-40 s.
        import asyncio as _aio
        _base = (getattr(getattr(target, "provider", None), "base_url", "") or "").lower()
        if "integrate.api.nvidia.com" in _base:
            # wait up to CSR_VISION_FIRST_RESPONSE_SECONDS (40 s) for NVIDIA to START answering
            try:
                resp = await _nvidia_stream_json(target, system=system, prompt=prompt, images=images,
                                                 max_tokens=max_tokens)
            except _aio.TimeoutError:
                print("[vision-fallback] NVIDIA did not start answering within "
                      f"{os.getenv('CSR_VISION_FIRST_RESPONSE_SECONDS', '40')}s", flush=True)
                resp = None
            except Exception as _e:
                print(f"[vision-fallback] NVIDIA image request failed ({type(_e).__name__})", flush=True)
                resp = None
        else:
            try:
                _cap = float(os.getenv("CSR_VISION_PRIMARY_TIMEOUT", "150"))
            except Exception:
                _cap = 150.0
            try:
                resp = await _aio.wait_for(
                    _REAL_JSON(target, system=system, prompt=prompt, images=images, max_tokens=max_tokens),
                    timeout=_cap)
            except _aio.TimeoutError:
                print(f"[vision-fallback] image request gave no answer in {int(_cap)}s", flush=True)
                resp = None
            except Exception:
                resp = None
    else:
        resp = await _REAL_JSON(target, system=system, prompt=prompt, images=images, max_tokens=max_tokens)
    if images and _resp_empty(resp):
        for fb in _vision_fallback_gateways():
            if fb is target:
                continue
            _m = getattr(getattr(fb, "provider", None), "model", "")
            print(f"[vision-fallback] NVIDIA image request failed -> trying fallback {_m}", flush=True)
            try:
                import asyncio as _aio2
                resp2 = await _aio2.wait_for(
                    _REAL_JSON(fb, system=system, prompt=prompt, images=images, max_tokens=max_tokens),
                    timeout=float(os.getenv("CSR_VISION_FALLBACK_TIMEOUT", "180")))
            except Exception:
                resp2 = None
            if not _resp_empty(resp2):
                print(f"[vision-fallback] answered by {_m}", flush=True)
                return resp2
    return resp


async def vision_json_fallback_only(*, system, prompt, images, max_tokens=4096, accept=None):
    """Run ONLY the free vision fallback chain (NVIDIA skipped). Used when NVIDIA DID reply but the
    reply is unusable (e.g. a figure explanation missing paragraph 2). `accept(resp)` -> bool decides
    whether a fallback reply is good enough; the first acceptable reply is returned, else None."""
    import asyncio as _aio3
    for fb in _vision_fallback_gateways():
        _m = getattr(getattr(fb, "provider", None), "model", "")
        print(f"[vision-fallback] NVIDIA reply unusable -> trying fallback {_m}", flush=True)
        try:
            r = await _aio3.wait_for(
                _REAL_JSON(fb, system=system, prompt=prompt, images=images, max_tokens=max_tokens),
                timeout=float(os.getenv("CSR_VISION_FALLBACK_TIMEOUT", "180")))
        except Exception:
            r = None
        if not _resp_empty(r) and (accept is None or accept(r)):
            print(f"[vision-fallback] answered by {_m}", flush=True)
            return r
    return None


async def _json_with_retry(target, *, system, prompt, images, max_tokens):
    """Call the real gateway.json, retrying when it returns an EMPTY response (data None AND no text)
    -- the fingerprint of a swallowed HTTP error (500/429/timeout) that would otherwise SILENTLY DROP
    the table/figure. A reply WITH text (unparseable JSON) is NOT retried here -- _apply_json_salvage
    handles that. Tunable via CSR_LLM_RETRIES / CSR_LLM_RETRY_BASE."""
    import asyncio as _a
    last = None
    for attempt in range(_LLM_RETRIES + 1):
        resp = await vision_json_with_fallback(target, system=system, prompt=prompt, images=images,
                                               max_tokens=max_tokens)
        last = resp
        if resp is not None and (getattr(resp, "data", None) is not None
                                 or (getattr(resp, "text", "") or "").strip()):
            return resp
        if attempt < _LLM_RETRIES:
            await _a.sleep(_LLM_RETRY_BASE * (2 ** attempt))
    return last


def _json_truncated(resp) -> bool:
    """True when a JSON reply looks TRUNCATED (hit the token cap): more opening than closing
    brackets AND the raw text does not parse as complete JSON. A clean/complete reply is balanced."""
    txt = (getattr(resp, "text", "") or "")
    if not txt.strip():
        return False
    opens = txt.count("{") + txt.count("[")
    closes = txt.count("}") + txt.count("]")
    if opens <= closes:
        return False
    import json as _j
    try:
        _j.loads(txt.strip())
        return False            # parsed clean -> not truncated (brace imbalance was inside a string)
    except Exception:
        return True


async def _json_vision_escalate(target, *, system, prompt, images, max_tokens):
    """BIG-table fallback ("extract in bigger batches"): if a table/figure reply comes back TRUNCATED
    (it exceeded the token budget), retry with a DOUBLED budget, up to CSR_VISION_MAX_TOKENS_CEIL, so
    an oversized table still returns whole instead of a cut-off/unparseable JSON. Each attempt still
    goes through _json_with_retry (500/timeout resilience). Salvage keeps the prefix if even the
    ceiling truncates."""
    try:
        ceil = int(os.getenv("CSR_VISION_MAX_TOKENS_CEIL", "32768"))
    except Exception:
        ceil = 32768
    budget = max_tokens or 8192
    resp = await _json_with_retry(target, system=system, prompt=prompt, images=images, max_tokens=budget)
    while _json_truncated(resp) and budget < ceil:
        budget = min(budget * 2, ceil)
        resp = await _json_with_retry(target, system=system, prompt=prompt, images=images, max_tokens=budget)
    return resp


async def _cached_json(self, *, system, prompt, images=None, max_tokens=4096):
    """Caching + text-model-routing wrapper around the real gateway.json -- same signature, same
    return value. A text-only call is routed to the faster text model; a cache hit skips the model
    call entirely. Keyed on (effective model, system, prompt, images, max_tokens). In HYBRID mode
    vision goes to Claude and a failed Ollama text call escalates to Claude (see _hybrid_resp).
    Retry (_json_with_retry) + salvage (_apply_json_salvage) keep a table/figure from being dropped
    on a transient 500/timeout or a truncated/malformed JSON reply."""
    # RAISE the token budget for IMAGE (table/figure) reads so a big table is not truncated mid-JSON
    # (that is the "LLM returned unparseable JSON" on large tables). Hosted/cloud models have no local
    # cap, so let the whole table come back in one response. Tunable via CSR_VISION_MAX_TOKENS.
    # (NOTE: the LOCAL Ollama path still caps image output at 700 tokens inside the off-limits adapter,
    #  so this mainly helps the cloud/OpenRouter path -- which is where big tables actually complete.)
    if images:
        try:
            _floor = int(os.getenv("CSR_VISION_MAX_TOKENS", "8192"))
        except Exception:
            _floor = 8192
        if max_tokens is None or max_tokens < _floor:
            max_tokens = _floor
    target, model = _route_target(self, images)
    # image (table/figure) calls get the big-table escalation fallback; text calls use the plain retry
    _runner = _json_vision_escalate if images else _json_with_retry
    if not _JSON_CACHE_ENABLED:
        if _HYBRID:
            return _apply_json_salvage(await _hybrid_resp(target, system, prompt, images, max_tokens))
        return _apply_json_salvage(
            await _runner(target, system=system, prompt=prompt, images=images, max_tokens=max_tokens))
    # In hybrid mode the response may come from Claude (vision/rescue); tag the key so a Claude result
    # isn't served back for a different provider's identical prompt.
    key = _json_cache_key(("hybrid:" if _HYBRID else "") + model,
                          system or "", prompt or "", images, max_tokens or 0)
    with _JSON_CACHE_LOCK:
        hit = _JSON_CACHE.get(key)
    if hit is not None:
        _record_llm_telemetry(model=model, cached=True, has_images=bool(images))
        return hit
    disk = _json_disk_get(key)                     # survives app restarts (cold-build rescue)
    if disk is not None:
        with _JSON_CACHE_LOCK:
            _JSON_CACHE[key] = disk
        _record_llm_telemetry(model=model, cached=True, has_images=bool(images))
        return disk
    _record_llm_telemetry(model=model, cached=False, has_images=bool(images))
    if _HYBRID:
        resp = await _hybrid_resp(target, system, prompt, images, max_tokens)
    else:
        resp = await _runner(target, system=system, prompt=prompt, images=images, max_tokens=max_tokens)
    _apply_json_salvage(resp)   # recover a truncated/near-miss JSON so the table/figure isn't dropped
    if _is_cacheable(resp):
        with _JSON_CACHE_LOCK:
            _JSON_CACHE[key] = resp
        _json_disk_put(key, resp)
    return resp


def claude_json_sync(system, prompt, max_tokens=1000, model=None, *, review_qc: bool = False):
    """Synchronous Claude (Anthropic) JSON call that ALWAYS goes to Claude -- it bypasses the hybrid
    Ollama routing, going straight to the on-demand anthropic gateway. For the hybrid summary
    validator and any explicit 'have Claude check/fix this' path. `model` None uses ANTHROPIC_MODEL;
    pass a faster model (e.g. Sonnet) for QC reviews. Cached (mem + disk) unless review_qc=True
    (Sonnet QC always re-checks so corrections are not served from stale cache). Returns the parsed
    data dict, or None when Claude isn't configured or the call fails."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return None
    try:
        model = (model or os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")).strip()
        gw = _anthropic_gateway(model)
        key = _json_cache_key("claude-direct:" + model, system or "", prompt or "", None, max_tokens or 0)
        use_cache = _JSON_CACHE_ENABLED and not review_qc
        if use_cache:
            with _JSON_CACHE_LOCK:
                hit = _JSON_CACHE.get(key)
            if hit is not None:
                return getattr(hit, "data", None)
            disk = _json_disk_get(key)
            if disk is not None:
                with _JSON_CACHE_LOCK:
                    _JSON_CACHE[key] = disk
                return getattr(disk, "data", None)
        resp = run_sync(_REAL_JSON(gw, system=system, prompt=prompt, images=None, max_tokens=max_tokens))
        data = getattr(resp, "data", None)
        if data is None and (getattr(resp, "text", None) or "").strip():
            data = _llm._coerce_json(resp.text)
        if use_cache and _is_cacheable(resp):
            with _JSON_CACHE_LOCK:
                _JSON_CACHE[key] = resp
            _json_disk_put(key, resp)
        return data
    except Exception:
        return None


# A single image whose longest side is capped, so a table crop stays one image
# (never banded) yet fits the model's context. gemma tiles at ~896px; ~1600px on
# the long side is ~2x3 tiles -- legible digits, bounded token cost.
# Long-side cap for a table crop. Higher = the model reads dense merged-cell tables
# more accurately (at 1600 it mis-grouped a 24-row table's merged labels; 2400 fixed
# it). If a big crop overflows the context the gate retries at smaller sizes.
_TABLE_IMG_MAX_SIDE = 2400


def _fit_single_image(img_bytes: bytes, max_side: int = _TABLE_IMG_MAX_SIDE) -> bytes:
    from io import BytesIO

    from PIL import Image

    img = Image.open(BytesIO(img_bytes)); img.load()
    img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > max_side:
        s = max_side / max(w, h)
        img = img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    buf = BytesIO(); img.save(buf, format="JPEG", quality=82, optimize=True)
    return buf.getvalue()


async def _scanned_page_only_json(self, *, system, prompt, images=None, max_tokens=4096):
    sys_txt = system or ""
    has_img = bool(images)
    is_scanned_ocr = has_img and _SCANNED_OCR_MARKER in sys_txt
    is_table_vision = has_img and _TABLE_MARKER in sys_txt

    # Hard tables (merged cells, nested headers, borderless or multi-line-cell
    # layouts) that pdfplumber scored below the confidence floor are worth a vision
    # call on ANY page, not just scanned ones. This reconstructs e.g. the
    # Study-Contact table (4x2) and the borderless S10/S11 tables. A table must go
    # to the model as ONE image (banding would cut rows apart), so instead of
    # slicing we downscale the crop until it fits the context window -- a
    # full-page dense numeric table rendered at high DPI otherwise overflows by
    # ~100k tokens.
    try:
        import csr_extraction_trace as _trace
    except Exception:
        _trace = None
    if _llm_route.hosted_call_blocked() and (is_scanned_ocr or is_table_vision):
        if _trace is not None:
            _trace.count("hosted_refused")
            _trace.note(
                "ocr_invocation" if is_scanned_ocr else "gemma_model_invocation",
                "BLOCKED",
                attempted=True,
                completed=False,
                validated_output=False,
                output_status="local-route-refused-hosted",
            )
        return _llm.LLMResponse("", "blocked", "local-route-refused-hosted")

    if is_table_vision:
        if _trace is not None:
            _trace.count("gemma_attempted")
            _trace.note(
                "gemma_model_invocation",
                "ATTEMPTED",
                attempted=True,
                completed=False,
                validated_output=False,
                configured_model=getattr(getattr(self, "provider", None), "model", ""),
                endpoint_type="local" if _llm_route.is_local_url(os.getenv("OLLAMA_BASE_URL", "")) else "hosted",
            )
        # One image (never banded -- banding would cut rows apart), downscaled to
        # fit context. If the gateway still comes back empty (a context overflow it
        # swallowed), shrink and retry rather than losing the table.
        resp = None
        for side in (_TABLE_IMG_MAX_SIDE, 1800, 1300, 950):
            try:
                imgs = [_fit_single_image(images[0], side)] if images else images
            except Exception:
                imgs = images
            resp = await _ORIG_JSON(
                self, system=system, prompt=prompt, images=imgs, max_tokens=max_tokens
            )
            if resp is not None and isinstance(resp.data, dict):
                if _trace is not None:
                    _trace.count("gemma_completed")
                    _trace.count("gemma_validated")
                    _trace.note("gemma_model_invocation", "COMPLETED", attempted=True, completed=True, validated_output=True, output_status="validated")
                return resp
        if _trace is not None:
            completed = resp is not None
            if completed:
                _trace.count("gemma_completed")
            _trace.note("gemma_model_invocation", "COMPLETED" if completed else "FAILED", attempted=True, completed=completed, validated_output=False, output_status="unvalidated")
        return resp

    if not is_scanned_ocr:
        if _trace is not None:
            _trace.count("deterministic_json")
        # Native/hybrid page text work, figure/diagram description, and text-only
        # escalations stay on the deterministic (free) path.
        return _llm.LLMResponse("", self.provider.name, self.provider.model)

    if _trace is not None:
        _trace.count("ocr_attempted")
        _trace.count("gemma_attempted")
        _trace.note(
            "ocr_invocation",
            "ATTEMPTED",
            attempted=True,
            completed=False,
            validated_output=False,
            configured_model=getattr(getattr(self, "provider", None), "model", ""),
            endpoint_type="local" if _llm_route.is_local_url(os.getenv("OLLAMA_BASE_URL", "")) else "hosted",
        )
    # Scanned full-page OCR. A full-resolution page can tokenise past the model's
    # context window (observed: one page overflowed gemma4 by ~120k tokens), so
    # image_batch.prepare() downscales and, only if still too tall, slices the page
    # into overlapping bands that each fit. The common case comes back as a single
    # band -> a single call; a giant page is banded and the transcripts stitched.
    bands = _imgbatch.prepare(images[0])
    if len(bands) <= 1:
        only = bands[0] if bands else images[0]
        resp = await _ORIG_JSON(
            self, system=system, prompt=prompt, images=[only], max_tokens=max_tokens
        )
        if _trace is not None:
            validated = isinstance(getattr(resp, "data", None), dict)
            _trace.count("ocr_completed")
            if validated:
                _trace.count("gemma_completed")
                _trace.count("gemma_validated")
            _trace.note("ocr_invocation", "COMPLETED", attempted=True, completed=True, validated_output=validated, output_status="validated" if validated else "unvalidated")
        return resp

    acc = {"itok": 0, "otok": 0, "provider": self.provider.name,
           "model": self.provider.model, "pieces": [], "confs": [],
           "has_tables": False, "has_figures": False, "calls": 0}
    for band in bands:
        resp = await _ORIG_JSON(
            self, system=system, prompt=prompt, images=[band], max_tokens=max_tokens
        )
        acc["calls"] += 1
        acc["provider"], acc["model"] = resp.provider, resp.model
        acc["itok"] += resp.input_tokens or 0
        acc["otok"] += resp.output_tokens or 0
        d = resp.data if isinstance(resp.data, dict) else None
        if not d:
            continue
        if isinstance(d.get("markdown"), str):
            acc["pieces"].append(d["markdown"])
        try:
            acc["confs"].append(float(d.get("confidence", 0) or 0))
        except (TypeError, ValueError):
            pass
        acc["has_tables"] = acc["has_tables"] or bool(d.get("has_tables"))
        acc["has_figures"] = acc["has_figures"] or bool(d.get("has_figures"))

    merged = _llm.LLMResponse(
        text="", provider=acc["provider"], model=acc["model"],
        input_tokens=acc["itok"], output_tokens=acc["otok"],
    )
    if acc["pieces"]:
        merged.data = {
            "markdown": _imgbatch.stitch_markdown(acc["pieces"]),
            # A band only saw part of the page, so whole-page confidence is the
            # weakest band's -- a clean top does not vouch for a messy foot.
            "confidence": round(min(acc["confs"]), 1) if acc["confs"] else 85.0,
            "has_tables": acc["has_tables"],
            "has_figures": acc["has_figures"],
            "banded": acc["calls"] if acc["calls"] > 1 else 0,
        }
    if _trace is not None:
        validated = bool(acc["pieces"])
        _trace.count("ocr_completed")
        if validated:
            _trace.count("gemma_completed")
            _trace.count("gemma_validated")
        _trace.note("ocr_invocation", "COMPLETED", attempted=True, completed=True, validated_output=validated, output_status="validated" if validated else "unvalidated")
    return merged


_llm.LLMGateway.json = _scanned_page_only_json
# Route every caller that reaches for the pre-patch gateway (`_ORIG_JSON`) -- the CSR title
# page, each section extractor, every TLF-table and figure call, and the OCR/table paths in
# `_scanned_page_only_json` itself -- through the transparent response cache defined above.
_ORIG_JSON = _cached_json


# --------------------------------------------------------------------------
# v2-only: repair PDF character damage before anything is stored.
#
# Measured on a real protocol: 679 private-use-area bullets (U+F0B7 and friends,
# written by Word's Symbol/Wingdings fonts), plus HTML entities leaking into
# cells as "&gt;3 mm". Both are genuinely broken data -- they render as boxes or
# raw entities in every downstream tool. Separately, CSVs were written without a
# BOM, so Excel read correct UTF-8 as Windows-1252 and showed "â€¢" for "•".
#
# Patched at the point tables and text blocks are BUILT, so every downstream
# artifact -- the on-screen table, the per-table CSV/Markdown/HTML downloads and
# the ZIP package -- is clean from one fix. Import-time monkeypatch, so it
# applies to this process only; the shared agents and the v1 tool are untouched.
# --------------------------------------------------------------------------
import text_sanitize as _san  # noqa: E402
from pip_api.agents import textable as _textable  # noqa: E402
from pip_api.db import models as _models  # noqa: E402

_ORIG_ARTIFACT = _textable.TableIntelligence._artifact
_ORIG_TO_MD = _textable.TextExtractor._to_markdown


def _clean_artifact(self, region, headers, rows, **kw):
    art = _ORIG_ARTIFACT(
        self,
        region,
        [_san.clean_text(str(h)) for h in (headers or [])],
        _san.clean_cells(rows or []),
        **kw,
    )
    # The BOM rides on the stored CSV string itself, so it reaches both the
    # per-table download and the ZIP entry without patching two writers.
    art.csv = _san.csv_with_bom(art.csv)

    # A cell holding a bullet list now carries real newlines -- right for CSV and
    # for the JSON grid, but a Markdown table cell cannot contain one, and HTML
    # collapses it to a space. Both renderings are rebuilt from the cleaned grid
    # with <br>, so a multi-item cell reads as a list instead of a run-on line.
    grid = art.grid or {}
    art.markdown = _san.grid_to_markdown(grid.get("headers") or [], grid.get("rows") or [])
    art.html = _san.grid_to_html(grid.get("headers") or [], grid.get("rows") or [])
    return art


def _clean_to_markdown(text, kind):
    # split_bullets runs AFTER the original: the paragraph branch unwraps hard
    # line breaks (correct for prose, wrong for a list), so the bullets have to
    # be put back on their own lines once that has happened.
    return _san.split_bullets(_san.clean_text(_ORIG_TO_MD(_san.clean_text(text), kind)))


_textable.TableIntelligence._artifact = _clean_artifact
_textable.TextExtractor._to_markdown = staticmethod(_clean_to_markdown)


# --------------------------------------------------------------------------
# v2-only: structure-first Table Detection + Classification + routing.
#
# The shared engine finds ruled tables with pdfplumber, and recovers a borderless
# one only when a CAPTION region reads "Table N." above it. Both miss the common
# enterprise case: a borderless table whose caption the classifier labelled as
# ordinary text, or a table with no caption at all -- its cells then get read as a
# one-value-per-line stream ("Valganciclovir\nUnadjusted\n0.81\n0.55\n...").
#
# This pass adds, in the order enterprise document-AI platforms use:
#   1. DETECT structurally, caption-free -- column-anchor analysis flags a band of
#      rows that share several vertically-aligned column positions (prose has one
#      anchor, the left margin; a table has several). "Table N" caption cues are
#      also accepted, to catch 2-column text tables the anchor test is too strict
#      to flag.
#   2. CLASSIFY the content (schedule-of-assessments / statistical / scientific /
#      matrix / general) and pick a type-specific reconstruction prompt.
#   3. ROUTE to the vision model. Its is_table check DISPOSES of false positives --
#      a table of contents, a list, or prose -- so the detector can afford to be
#      generous without inventing tables.
#   4. DE-DUPLICATE against ruled tables already extracted and against each other.
# Native ruled tables keep going down the fast, free pdfplumber path untouched.
# Import-time monkeypatch -> this process only.
# --------------------------------------------------------------------------
import re as _re  # noqa: E402

_TABLE_CUE_RE = _re.compile(r"^\s*(table|tbl)\s+\S", _re.I)
_NUM_HEADING_RE = _re.compile(r"^\s*\d+(\.\d+)*\.?\s+\S")

# Content-type detectors, used only to choose a per-type reconstruction hint.
_STAT_RE = _re.compile(
    r"\b(mean|median|std\.?|\bsd\b|p[-\s]?value|95\s*%|\bc\.?i\.?\b|odds ratio|"
    r"hazard ratio|relative risk|confidence interval|n\s*=)\b", _re.I)
_SCHED_RE = _re.compile(
    r"\b(visit|screening|baseline|randomi[sz]ation|week\s*[-–]?\s*\d|day\s*[-–]?\s*\d|"
    r"cycle\s*\d|end[-\s]of[-\s]study|follow[-\s]?up|procedure|assessment|informed consent)\b",
    _re.I)
_SCI_RE = _re.compile(r"[±≤≥×·µμ°∑√]|\b(mg|kg|mL|mmol|µg|ng|IU|mmHg)\b|\bx10\b|\^\d")

_TYPE_HINTS = {
    "schedule": ("This is a Schedule of Assessments / activities matrix: the first column "
                 "lists procedures or assessments and the header row lists study visits "
                 "(Screening, Baseline, Week/Day/Cycle N, End of Study). Keep every visit "
                 "column, and copy each cell exactly as shown -- an X/tick, a value, or empty."),
    "statistical": ("This is a statistical results table. Copy every numeric value exactly, "
                    "including decimals (values may use a middle dot such as 0·81), "
                    "confidence intervals and p-values. Never round or reformat a number."),
    "scientific": ("Preserve scientific notation exactly: units, ± ranges, super/subscripts, "
                   "Greek letters and chemical symbols, as written."),
    "matrix": ("This is a matrix / cross-reference table. Preserve the row labels, the column "
               "headers, and every cell mark (X, tick or value) at the correct intersection."),
    "general": "",
}


def _classify_content(text: str) -> str:
    sched = len(_SCHED_RE.findall(text))
    stat = len(_STAT_RE.findall(text))
    xmarks = len(_re.findall(r"\b[xX]\b|[✓✔]", text))
    if sched >= 3 and xmarks >= 3:
        return "schedule"
    if xmarks >= 6 and sched >= 1:
        return "matrix"
    if stat >= 3:
        return "statistical"
    if len(_SCI_RE.findall(text)) >= 4:
        return "scientific"
    return "general"


def _detect_table_bands(pp):
    """Caption-free structural detection via column anchors -> [ (bbox_frac, ncols) ].

    Words are grouped into rows; a column 'anchor' is a word-start x-position that
    recurs, vertically aligned, across many rows. Prose has a single strong anchor
    (the left margin); a table has several. A run of >=3 consecutive rows that each
    touch >=3 strong anchors is a candidate band. These are only candidates -- the
    vision pass verifies each is really a data table.
    """
    from collections import defaultdict
    try:
        words = [w for w in pp.extract_words(use_text_flow=False, keep_blank_chars=False)
                 if w.get("text", "").strip()]
    except Exception:
        return []
    W, H = pp.width, pp.height
    if not words or W <= 0 or H <= 0:
        return []
    words.sort(key=lambda w: w["top"])
    ytol = H * 0.007
    rows, cur, cy = [], [], None
    for w in words:
        if cy is None or abs(w["top"] - cy) <= ytol:
            cur.append(w); cy = w["top"] if cy is None else cy
        else:
            rows.append(sorted(cur, key=lambda x: x["x0"])); cur = [w]; cy = w["top"]
    if cur:
        rows.append(sorted(cur, key=lambda x: x["x0"]))
    n = len(rows)
    if n < 3:
        return []

    binw = 0.012
    binrows = defaultdict(set)
    for ri, r in enumerate(rows):
        seen = set()
        for w in r:
            b = round((w["x0"] / W) / binw)
            if b not in seen:
                seen.add(b); binrows[b].add(ri)
    strong = {b for b, rs in binrows.items() if len(rs) >= max(3, int(0.35 * n))}
    if len(strong) < 3:
        return []

    touch = [len({round((w["x0"] / W) / binw) for w in r} & strong) for r in rows]

    bands, i = [], 0
    while i < n:
        if touch[i] >= 3:
            j = i
            while j < n and touch[j] >= 2:   # a 2-anchor row may continue the table
                j += 1
            if j - i >= 3:
                seg = rows[i:j]
                x0 = min(w["x0"] for r in seg for w in r) / W
                x1 = max(w["x1"] for r in seg for w in r) / W
                y0 = min(w["top"] for r in seg for w in r) / H
                y1 = max(w["bottom"] for r in seg for w in r) / H
                bands.append(([max(0.0, x0 - 0.01), max(0.0, y0 - 0.008),
                               min(1.0, x1 + 0.01), min(1.0, y1 + 0.008)], max(touch[i:j])))
            i = j
        else:
            i += 1
    return bands


def _bbox_overlap(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]))


async def _structural_table_pass(self, ctx, extracted) -> None:
    if not ctx.llm.available:
        return

    import io as _io
    import fitz
    import pdfplumber

    RegionCategory = _models.RegionCategory
    RegionKind = _models.RegionKind
    RegionStatus = _models.RegionStatus
    Region = _models.Region

    def _rect(w, h, bbox):
        return fitz.Rect(bbox[0] * w, bbox[1] * h, bbox[2] * w, bbox[3] * h)

    raw = ctx.pdf.tobytes()
    try:
        plumber = pdfplumber.open(_io.BytesIO(raw))
    except Exception:
        plumber = None

    try:
        for page in ctx.document.pages:
            fpage = ctx.pdf[page.page_number - 1]
            w, h = page.width, page.height
            existing = [r.bbox for r in page.regions if r.kind == RegionKind.TABLE]

            candidates = []  # (bbox, is_caption)

            # (1a) structural candidates -- no caption needed.
            if plumber is not None:
                try:
                    for bbox, _nc in _detect_table_bands(plumber.pages[page.page_number - 1]):
                        candidates.append((bbox, False))
                except Exception as _csr_exc:
                    swallow(_csr_exc, "pip_bridge")

            # (1b) "Table N" caption cues, with the band ending at the next cue so
            # stacked tables (S10 then S11) do not merge.
            cues = []
            for r in page.regions:
                if r.kind == RegionKind.TABLE:
                    continue
                txt = fpage.get_textbox(_rect(w, h, r.bbox)).strip()
                if txt and _TABLE_CUE_RE.match(txt.splitlines()[0]):
                    cues.append(r)
            cues.sort(key=lambda r: r.bbox[1])
            cue_tops = sorted(c.bbox[1] for c in cues)
            for cap in cues:
                top, bottom = cap.bbox[3], 0.97
                for yt in cue_tops:
                    if yt > top + 0.02:
                        bottom = min(bottom, yt - 0.004); break
                for other in sorted(page.regions, key=lambda r: r.bbox[1]):
                    if other.bbox[1] <= top + 0.02:
                        continue
                    if other.kind == RegionKind.FOOTER:
                        bottom = min(bottom, other.bbox[1]); break
                    if other.kind in (RegionKind.HEADING, RegionKind.TITLE):
                        ot = fpage.get_textbox(_rect(w, h, other.bbox)).strip()
                        if _NUM_HEADING_RE.match(ot):
                            bottom = min(bottom, other.bbox[1]); break
                if bottom - top >= 0.03:
                    candidates.append(([0.03, max(0.0, top - 0.004), 0.99,
                                        min(1.0, bottom)], True))

            if not candidates:
                continue

            # De-dupe overlapping candidates (keep the larger box).
            candidates.sort(key=lambda c: (c[0][2] - c[0][0]) * (c[0][3] - c[0][1]),
                            reverse=True)
            kept = []
            for bbox, is_cap in candidates:
                if any(_bbox_overlap(bbox, k[0]) > 0.5 or _bbox_overlap(k[0], bbox) > 0.5
                       for k in kept):
                    continue
                kept.append((bbox, is_cap))

            for bbox, is_cap in kept:
                if any(_bbox_overlap(bbox, e) > 0.4 for e in existing):
                    continue  # already a ruled table here

                band_txt = fpage.get_textbox(_rect(w, h, bbox))

                # Caption cues are cheap to over-generate (every TOC line is a
                # "Table N"), so gate THEM on having real tabular content before
                # spending a vision call. Structural candidates already passed the
                # column-anchor test, so they skip this gate.
                if is_cap:
                    lines = [ln for ln in band_txt.splitlines() if ln.strip()]
                    if len(lines) < 5 or sum(1 for ln in lines if _re.search(r"\d", ln)) < 3:
                        continue

                ctype = _classify_content(band_txt)
                hint = _TYPE_HINTS.get(ctype, "")

                # Render the crop ourselves at a high DPI so the model sees crisp
                # rows: ctx.crop tops out near 200 DPI, which shrank dense tables
                # enough to mis-read merged-cell group boundaries. We render ~4x and
                # let the gate downscale to a sharp 2400px.
                try:
                    _clip = fitz.Rect(bbox[0] * fpage.rect.width, bbox[1] * fpage.rect.height,
                                      bbox[2] * fpage.rect.width, bbox[3] * fpage.rect.height)
                    png = fpage.get_pixmap(matrix=fitz.Matrix(4, 4), clip=_clip).tobytes("png")
                except Exception:
                    png = ctx.crop(page.page_number, bbox, pad=0.0)
                resp = await ctx.llm.json(
                    system=(
                        "You are a Table Intelligence Agent for clinical and scientific "
                        "documents. The image is a region that may contain a data table "
                        "with no ruling lines. Reconstruct the table exactly. A table of "
                        "contents, a list, or prose is NOT a data table. Reply with one "
                        "JSON object only."
                    ),
                    prompt=(
                        "Reconstruct the table in this image.\n\n"
                        '{"headers": ["col", ...], "rows": [["cell", ...], ...], '
                        '"confidence": 0-100, "is_table": bool}\n\n'
                        "Rules:\n"
                        "- Every row must have exactly as many cells as `headers`; use "
                        '"" for empty cells.\n'
                        "- If the LEFTMOST column has no header (it holds the row labels, "
                        "e.g. subgroup, site or variable names), keep it as the FIRST "
                        'column with an empty header "". Do NOT merge it into the next '
                        "column, and do NOT shift the other headers left into it -- the "
                        "header count then includes that empty first header.\n"
                        "- Keep every column that exists in the image separate; never "
                        "combine two source columns into one.\n"
                        "- If a first-column cell is MERGED across several rows (a group "
                        "label spanning a block of rows), repeat that label on every row "
                        "of its block, and attach each data row to the block it is "
                        "vertically aligned with -- never carry a row into the group above "
                        "or below it.\n"
                        "- Never invent data that is not visible. Set is_table false if "
                        "this is a table of contents, a list or prose."
                        + (("\n\n" + hint) if hint else "")
                    ),
                    images=[png],
                    max_tokens=4000,
                )
                self.record_llm(ctx, resp, page.page_number, self.name)

                d = resp.data or {}
                if not d.get("rows") or d.get("is_table") is False:
                    continue
                headers = [str(x) for x in (d.get("headers") or [])]
                rows = [[str(c) if c is not None else "" for c in r] for r in d["rows"]]
                ncols = max([len(headers)] + [len(r) for r in rows])
                if ncols < 2 or len(rows) < 2:
                    continue
                # If the model returned one fewer header than data columns and the first
                # column is text labels (not numbers), the missing header is the unlabeled
                # row-label column on the LEFT -- prepend an empty header rather than
                # padding on the right, which would shift every header one column left.
                if len(headers) == ncols - 1 and rows:
                    firsts = [str(r[0]).strip() for r in rows if r]
                    numeric = sum(1 for c in firsts
                                  if _re.match(r"^[<>≤≥±~=\-+(]?\s*\d", c))
                    if firsts and numeric / len(firsts) < 0.3:
                        headers = [""] + headers
                headers = (headers + [""] * ncols)[:ncols]
                rows = [(r + [""] * ncols)[:ncols] for r in rows]

                ro = 0
                for r in page.regions:
                    if r.bbox[1] <= bbox[1] and r.reading_order >= ro:
                        ro = r.reading_order + 1
                region = Region(
                    category=RegionCategory.TEXT_TABLE,
                    kind=RegionKind.TABLE,
                    bbox=bbox,
                    reading_order=ro,
                    extracting_agent=self.name,
                    escalated=True,
                    notes=(f"borderless · {ctype} · "
                           + ("recovered from caption" if is_cap else "detected structurally")
                           + " · reconstructed by vision"),
                )
                page.regions.append(region)
                ctx.db.flush()

                art = self._artifact(region, headers, rows)
                ctx.db.add(art)
                ctx.db.flush()

                conf = float(d.get("confidence", 85) or 85)
                status = (RegionStatus.EXTRACTED
                          if conf >= settings.review_confidence_floor
                          else RegionStatus.NEEDS_REVIEW)
                await ctx.mark(region, page.page_number, status, confidence=conf)
                existing.append(bbox)
                extracted.append((region, art, page.page_number))
    finally:
        if plumber is not None:
            plumber.close()


from pip_api.config import get_settings as _get_settings  # noqa: E402
from csr_exc import swallow
settings = _get_settings()
_textable.TableIntelligence._recover_borderless = _structural_table_pass


# Patching the agents one by one turned out to be fragile: three different
# agents build a TextBlock and only one of them went through _to_markdown.
#   * TextExtractor  -> _to_markdown          (patched above)
#   * OCRConsensus   -> markdown=text         (raw, scanned pages)
#   * OrphanRecovery -> " ".join(text.split()) (actively destroys newlines)
# The last two never saw the bullet fix, which is why lists kept coming back
# flattened. TextBlock is the one choke point every path has to pass through, so
# the cleaning happens here instead -- no agent can bypass it.
_ORIG_TB_INIT = _models.TextBlock.__init__


def _clean_textblock_init(self, *a, **kw):
    for f in ("markdown", "raw_text"):
        v = kw.get(f)
        if isinstance(v, str) and v:
            kw[f] = _san.split_bullets(_san.clean_text(v))
    _ORIG_TB_INIT(self, *a, **kw)


_models.TextBlock.__init__ = _clean_textblock_init


# Region status -> (fill RGBA, outline RGB). These are the spec's colours.
STATUS_COLOURS = {
    "extracted":        ((34, 197, 94, 55),  (22, 163, 74)),    # green
    "processing":       ((59, 130, 246, 55), (37, 99, 235)),    # blue
    "needs_review":     ((234, 179, 8, 60),  (202, 138, 4)),    # yellow
    "needs_validation": ((234, 179, 8, 60),  (202, 138, 4)),    # yellow
    "failed":           ((239, 68, 68, 60),  (220, 38, 38)),    # red
    "pending":          ((148, 163, 184, 40), (100, 116, 139)),  # grey
}

CATEGORY_LABEL = {
    "text_table": "Text/Table",
    "visual": "Image",
    "diagram": "Diagram",
    "caption": "Caption",
    "index": "Index",
}


def visible_tables(regions):
    """Top-level table regions for DISPLAY only.

    One physical table often gets detected as several overlapping regions -- the
    header band, the body band, and the whole table (ruled-line detection, the
    structural pass and the caption pass can each fire on the same table). Showing
    all of them lists the same table two or three times. This keeps only the
    outermost region per table: a table mostly contained inside a larger table on
    the same page is dropped from the display. Nothing is deleted from the backend
    -- every region is still stored and detected; this is purely what gets shown.
    """
    def _area(b):
        return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])

    def _mostly_inside(inner, outer) -> bool:
        ix = max(0.0, min(inner[2], outer[2]) - max(inner[0], outer[0]))
        iy = max(0.0, min(inner[3], outer[3]) - max(inner[1], outer[1]))
        return (ix * iy) / max(1e-9, _area(inner)) > 0.7

    tabs = sorted((r for r in regions if r.kind == "table"),
                  key=lambda r: _area(r.bbox), reverse=True)
    kept = []
    for r in tabs:
        if any(_mostly_inside(r.bbox, k.bbox) for k in kept):
            continue  # a nested part of a table already kept
        kept.append(r)
    return kept


@dataclass
class RegionView:
    id: str
    page: int
    category: str
    kind: str
    status: str
    bbox: list[float]
    confidence: float
    agent: str
    escalated: bool
    notes: str | None
    reading_order: int = 0
    text: str | None = None
    table_markdown: str | None = None
    table_csv: str | None = None
    table_html: str | None = None
    table_grid: dict | None = None   # {headers: [...], rows: [[...]]}
    table_rows: int = 0
    table_cols: int = 0
    table_continues: bool = False
    description: str | None = None
    graph: dict | None = None


@dataclass
class PageView:
    number: int
    kind: str
    coverage: float
    confidence: float
    coverage_detail: dict
    regions: list[RegionView] = field(default_factory=list)


@dataclass
class ExportView:
    fmt: str
    label: str
    filename: str
    size_bytes: int
    data: bytes


@dataclass
class ExtractionResult:
    document_id: str
    filename: str
    status: str
    document_type: str | None
    source_quality: str | None
    coverage: float
    confidence: float
    page_count: int
    metadata: dict
    llm: dict
    qa: dict
    pages: list[PageView]
    index: list[dict]
    exports: list[ExportView]
    pdf_bytes: bytes

    @property
    def review_count(self) -> int:
        return sum(
            1 for p in self.pages for r in p.regions
            if r.status in ("needs_review", "failed")
        )

    def category_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for p in self.pages:
            for r in p.regions:
                out[r.category] = out.get(r.category, 0) + 1
        return out


IMAGE_EXTS = ("png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp", "gif")
_IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"II*\x00", b"MM\x00*", b"BM", b"RIFF", b"GIF8")


def ensure_pdf(data: bytes, filename: str) -> tuple[bytes, str]:
    """Accept a PDF as-is, or convert a supported image file into a 1-page PDF.

    An uploaded image (a scan, a phone photo of a page, a screenshot) has no text
    layer, so once wrapped in a PDF the pipeline classifies it as a scanned page
    and extracts its content with the vision model -- exactly the path we want.

    Returns (pdf_bytes, filename) with the filename normalised to .pdf so the
    rest of the system, which is PDF-only, never has to know an image came in.
    """
    if data[:4] == b"%PDF":
        return data, filename

    is_image = (
        filename.lower().rsplit(".", 1)[-1] in IMAGE_EXTS
        or any(data.startswith(m) for m in _IMAGE_MAGIC)
    )
    if not is_image:
        raise ValueError(f"{filename}: not a PDF and not a supported image type")

    import fitz

    try:
        img = fitz.open(stream=data)          # PyMuPDF auto-detects the format
        pdf_bytes = img.convert_to_pdf()      # 1-page PDF sized to the image
        img.close()
    except Exception as e:
        raise ValueError(f"{filename}: could not read image ({e})")

    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    return pdf_bytes, f"{stem}.pdf"


def _finish_extraction_trace(digest: str, result=None, error: str = "") -> None:
    """Write the operation trace. Document text and prompts are not included."""
    try:
        import json
        from pathlib import Path

        import csr_extraction_trace as trace
    except Exception:
        return
    counts = trace.snapshot()["counts"]
    trace.note(
        "gemma_model_invocation",
        "NOT_REQUIRED" if counts["gemma_attempted"] == 0 else "SUMMARISED",
        attempted=counts["gemma_attempted"] > 0,
        completed=counts["gemma_completed"] > 0,
        validated_output=counts["gemma_validated"] > 0,
        configured_model=os.getenv("OLLAMA_MODEL", ""),
        invocation_count=counts["gemma_attempted"],
        output_status="text recovered without model inference" if counts["gemma_attempted"] == 0 else "model path used",
        input_artifact_id=digest,
    )
    trace.note(
        "ocr_invocation",
        "NOT_REQUIRED" if counts["ocr_attempted"] == 0 else "SUMMARISED",
        attempted=counts["ocr_attempted"] > 0,
        completed=counts["ocr_completed"] > 0,
        input_artifact_id=digest,
        output_status="text layer sufficient" if counts["ocr_attempted"] == 0 else "ocr path used",
    )
    llm_calls = int((getattr(result, "llm", None) or {}).get("calls") or 0) if result is not None else 0
    trace.note(
        "postprocess_persist",
        "EXECUTED" if result is not None else "FAILED",
        input_artifact_id=digest,
        output_status=getattr(result, "status", error or "FAILED"),
        document_id=getattr(result, "document_id", ""),
        llm_calls=llm_calls,
    )
    path = os.getenv("CSR_EXTRACTION_TRACE_PATH", "")
    if path:
        Path(path).write_text(json.dumps(trace.snapshot(), default=str), encoding="utf-8")


def extract_pdf(
    pdf_bytes: bytes,
    filename: str,
    progress: Callable[[str, float], None] | None = None,
    *,
    force: bool = False,
) -> ExtractionResult:
    """Run the full 18-agent pipeline on one PDF (or image). Blocking; returns everything.

    Accepts a PDF or a single image file (PNG/JPG/TIFF/...); images are wrapped
    into a 1-page PDF and extracted as a scanned page.

    Content-addressed by sha256, so re-uploading a file that was already
    extracted returns the existing result instantly rather than re-running for
    minutes. Pass ``force=True`` to discard the prior result and re-extract.

    This also closes a race that a plain delete-then-insert has: Streamlit
    re-runs the whole script whenever the browser WebSocket reconnects, so a
    reconnect during a long extraction can fire this function a second time on
    the same bytes. Reusing the committed row (and catching the unique-constraint
    collision as a fallback) makes that second call a no-op instead of a crash.
    """
    _ensure_db()
    bootstrap_org()

    # Convert an image upload to a PDF up front, so hashing, storage and the
    # pipeline all see a normal PDF.
    pdf_bytes, filename = ensure_pdf(pdf_bytes, filename)

    digest = hashlib.sha256(pdf_bytes).hexdigest()
    try:
        import csr_extraction_trace as _xtrace
        _xtrace.reset()
        chars = 0
        with fitz.open(stream=pdf_bytes, filetype="pdf") as _preview:
            chars = sum(len(page.get_text("text") or "") for page in _preview)
        _xtrace.note(
            "pdf_text_layer",
            "EXECUTED",
            input_artifact_id=digest,
            output_status="TEXT_PRESENT" if chars else "NO_TEXT_LAYER",
            char_count=chars,
        )
    except Exception:
        _xtrace = None
    _READY = (DocStatus.COMPLETE, DocStatus.NEEDS_REVIEW)

    with session_scope() as db:
        org = db.query(Organization).filter(Organization.slug == "default").one()
        user = db.query(User).filter(User.org_id == org.id).first()
        org_id, user_id = org.id, user.id

        # Filter by org too: the unique constraint is (org_id, file_hash), and
        # .first() rather than .one_or_none() tolerates duplicate rows a past
        # race may already have left behind.
        old = (
            db.query(Document)
            .filter(Document.org_id == org_id, Document.file_hash == digest)
            .order_by(Document.created_at.desc())
            .first()
        )

        if old and old.status in _READY and not force:
            # Already extracted successfully: reuse it, no re-run, no insert.
            if _xtrace is not None:
                _xtrace.note("image_page_render", "NOT_EXECUTED", input_artifact_id=digest, output_status="cache_reuse", render_count=0)
            reused = _collect(old.id, pdf_bytes)
            _finish_extraction_trace(digest, reused)
            return reused

        if old:
            # A prior attempt exists but failed / is stale / a re-run was asked
            # for. Remove it (and its objects) before inserting the fresh row.
            storage().delete_prefix(f"{old.org_id}/{old.id}")
            db.delete(old)
            db.flush()

        doc_id = uuid.uuid4()
        key = doc_key(org_id, doc_id, "source", "original.pdf")
        storage().put(key, pdf_bytes)
        db.add(
            Document(
                id=doc_id, org_id=org_id, filename=filename, file_hash=digest,
                file_size=len(pdf_bytes), storage_key=key,
                status=DocStatus.QUEUED, uploaded_by=user_id,
            )
        )
        try:
            db.commit()
        except IntegrityError:
            # A concurrent script-rerun beat us to the insert. Roll back and use
            # whatever row that other run committed rather than crashing.
            db.rollback()
            other = (
                db.query(Document)
                .filter(Document.org_id == org_id, Document.file_hash == digest)
                .order_by(Document.created_at.desc())
                .first()
            )
            if other is None:
                raise
            if other.status in _READY:
                if _xtrace is not None:
                    _xtrace.note("image_page_render", "NOT_EXECUTED", input_artifact_id=digest, output_status="cache_reuse", render_count=0)
                reused = _collect(other.id, pdf_bytes)
                _finish_extraction_trace(digest, reused)
                return reused
            doc_id = other.id  # the other run is mid-flight; fall through to wait on it

    pixmap_calls = {"n": 0}
    original_pixmap = fitz.Page.get_pixmap

    def _counted_pixmap(page, *args, **kwargs):
        pixmap_calls["n"] += 1
        return original_pixmap(page, *args, **kwargs)

    fitz.Page.get_pixmap = _counted_pixmap
    try:
        asyncio.run(_run_with_progress(doc_id, progress))
    finally:
        fitz.Page.get_pixmap = original_pixmap
        if _xtrace is not None:
            _xtrace.note(
                "image_page_render",
                "EXECUTED" if pixmap_calls["n"] else "NOT_EXECUTED",
                input_artifact_id=digest,
                output_status=str(pixmap_calls["n"]),
                render_count=pixmap_calls["n"],
            )
    collected = _collect(doc_id, pdf_bytes)
    _finish_extraction_trace(digest, collected)
    return collected


async def _run_with_progress(doc_id, progress) -> None:
    """Drive the pipeline while draining its event bus into the progress callback."""
    if progress is None:
        await run_extraction(doc_id)
        return

    # The agents publish to the in-memory bus; subscribe before starting so no
    # early event is missed.
    stages = ["classification", "layout", "text", "ocr", "tables", "diagrams",
              "images", "captions", "index", "metadata", "validation", "export"]
    seen: set[str] = set()

    async def pump():
        try:
            async for ev in bus().subscribe(str(doc_id)):
                stage = ev.get("stage") or ""
                if stage and stage not in seen:
                    seen.add(stage)
                if ev.get("type") == "document.progress":
                    frac = min(0.97, len(seen) / len(stages))
                    progress(ev.get("message") or stage, frac)
                elif ev.get("type") == "page.updated":
                    frac = min(0.97, len(seen) / len(stages))
                    progress(f"page {ev.get('page')} — {stage}", frac)
        except asyncio.CancelledError:
            pass

    task = asyncio.create_task(pump())
    try:
        await run_extraction(doc_id)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    progress("complete", 1.0)


def _collect(doc_id, pdf_bytes: bytes) -> ExtractionResult:
    st = storage()
    with session_scope() as db:
        doc = db.query(Document).filter(Document.id == doc_id).one()
        pages_db = (
            db.query(Page).filter(Page.document_id == doc_id)
            .order_by(Page.page_number).all()
        )

        pages: list[PageView] = []
        for p in pages_db:
            regs = (
                db.query(Region).filter(Region.page_id == p.id)
                .order_by(Region.reading_order).all()
            )
            views = []
            for r in regs:
                rv = RegionView(
                    id=str(r.id), page=p.page_number, category=r.category.value,
                    kind=r.kind.value, status=r.status.value, bbox=list(r.bbox),
                    confidence=r.confidence, agent=r.extracting_agent,
                    escalated=r.escalated, notes=r.notes,
                    reading_order=r.reading_order,
                )
                if r.text_block:
                    rv.text = r.text_block.raw_text
                if r.table:
                    rv.table_markdown = r.table.markdown
                    rv.table_csv = r.table.csv
                    rv.table_html = r.table.html
                    rv.table_grid = r.table.grid or None
                    rv.table_rows = r.table.n_rows
                    rv.table_cols = r.table.n_cols
                    rv.table_continues = bool(r.table.continues_from_id)
                if r.visual:
                    rv.description = r.visual.description
                    rv.graph = r.visual.graph or None
                if r.caption:
                    rv.text = r.caption.text
                views.append(rv)

            pages.append(
                PageView(
                    number=p.page_number, kind=p.kind.value, coverage=p.coverage_pct,
                    confidence=p.confidence, coverage_detail=p.coverage_detail or {},
                    regions=views,
                )
            )

        idx = [
            {"title": e.title, "level": e.level, "page": e.target_page, "source": e.source}
            for e in db.query(IndexEntry).filter(IndexEntry.document_id == doc_id)
            .order_by(IndexEntry.ordinal).all()
        ]

        exports = []
        for e in db.query(ExportArtifact).filter(ExportArtifact.document_id == doc_id).all():
            try:
                data = st.get(e.storage_key)
            except Exception:
                continue
            exports.append(
                ExportView(
                    fmt=e.fmt, label=e.label,
                    filename=e.storage_key.rsplit("/", 1)[-1],
                    size_bytes=e.size_bytes, data=data,
                )
            )
        # Markdown and the ZIP first -- they are what people actually want.
        order = {"markdown": 0, "zip": 1, "json": 2, "segment_pdf": 3, "csv": 4}
        exports.sort(key=lambda x: (order.get(x.fmt, 9), x.filename))

        meta = doc.doc_metadata or {}
        # Pipeline Agent-1 has no TLF bucket (peer-reviewed supplements -> "literature");
        # doc_identifier re-derives protocol/sap/tlf for intake and CSR routing.
        document_type = _effective_doc_type(
            doc.document_type, doc.file_hash, doc.storage_key, doc.filename)
        return ExtractionResult(
            document_id=str(doc.id), filename=doc.filename, status=doc.status.value,
            document_type=document_type, source_quality=doc.source_quality,
            coverage=doc.coverage_pct, confidence=doc.confidence,
            page_count=doc.page_count, metadata=meta.get("fields", {}),
            llm=meta.get("llm", {}), qa=meta.get("qa", {}),
            pages=pages, index=idx, exports=exports, pdf_bytes=pdf_bytes,
        )


def render_page_plain(pdf_bytes: bytes, page: PageView, dpi: int = 150) -> Image.Image:
    """The page with no overlays.

    Used by the interactive viewer, which composites the regions in the browser
    so they can be hovered, selected and zoomed independently of the raster.
    """
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        pix = doc[page.number - 1].get_pixmap(dpi=dpi)
        return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def render_page(pdf_bytes: bytes, page: PageView, dpi: int = 110,
                show_labels: bool = True) -> Image.Image:
    """Render one page with its extracted regions drawn on top.

    This is the Streamlit stand-in for the spec's Konva.js canvas overlay. The
    bboxes are normalised 0..1, so they scale to whatever DPI we rasterise at --
    which is exactly why they were stored normalised in the first place.
    """
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        pix = doc[page.number - 1].get_pixmap(dpi=dpi)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")

    W, H = img.size
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    for r in page.regions:
        fill, outline = STATUS_COLOURS.get(r.status, STATUS_COLOURS["pending"])
        x0, y0, x1, y1 = r.bbox
        box = [x0 * W, y0 * H, x1 * W, y1 * H]
        if box[2] - box[0] < 1 or box[3] - box[1] < 1:
            continue
        draw.rectangle(box, fill=fill, outline=outline, width=2)

        if show_labels:
            tag = f"{CATEGORY_LABEL.get(r.category, r.category)} · {r.confidence:.0f}%"
            tw = 6.2 * len(tag) + 8
            # Keep the label on-page when the region hugs the top edge.
            ly = box[1] - 13 if box[1] > 14 else box[3] + 2
            draw.rectangle([box[0], ly, box[0] + tw, ly + 12], fill=outline)
            draw.text((box[0] + 4, ly + 1), tag, fill=(255, 255, 255, 255))

    return Image.alpha_composite(img, overlay).convert("RGB")


def _refresh_llm_settings() -> None:
    """Drop cached Settings so env vars from .env (loaded above) are picked up."""
    try:
        from pip_api.config import get_settings

        get_settings.cache_clear()
    except Exception as _csr_exc:
        swallow(_csr_exc, "pip_bridge")


def population_llm_status() -> tuple[bool, str]:
    """Whether §1/§2 CSR population can call the configured LLM right now."""
    _refresh_llm_settings()
    try:
        from pip_api.adapters.llm import _ollama_ready, build_provider, gateway

        p = build_provider()
        if p.name == "none":
            return False, (
                "No LLM configured — add OLLAMA_API_KEY (or ANTHROPIC/OPENAI keys) to "
                f"{_ROOT / '.env'} and restart the app"
            )
        # Skip the LOCAL Ollama reachability probe for a HOSTED endpoint (OpenRouter / Ollama Cloud):
        # OpenRouter runs THROUGH the OllamaProvider (p.name == "ollama"), but _ollama_ready() pings an
        # Ollama /api/tags health route that hosted providers do not serve, so it false-negatives even
        # though chat.completions works. Hosted = OPENROUTER route status, or a non-local base URL.
        _or_base = (os.environ.get("OLLAMA_BASE_URL", "") or "")
        _is_hosted = (os.environ.get("CSR_LLM_ROUTE_STATUS", "") == "OPENROUTER"
                      or ("127.0.0.1" not in _or_base and "localhost" not in _or_base and _or_base.strip() != ""))
        if p.name == "ollama" and not _is_hosted and not _ollama_ready():
            return False, (
                f"Ollama ({p.model}) not reachable — start Ollama or check OLLAMA_BASE_URL / "
                "OLLAMA_API_KEY in .env, then run Build again"
            )
        gw = gateway()
        if not gw.available:
            return False, "LLM call budget exhausted for this session — restart the app"
        return True, f"{p.name} · {p.model}"
    except Exception as exc:
        return False, f"LLM check failed: {exc}"


def provider_info() -> dict:
    """What the extraction engine will actually use, for the UI to display."""
    _refresh_llm_settings()
    from pip_api.adapters.llm import build_provider

    p = build_provider()
    ready, _detail = population_llm_status()
    return {
        "provider": p.name,
        "model": p.model,
        "vision_available": p.name != "none",
        "population_ready": ready,
    }


def vision_available() -> bool:
    """Is a vision-capable provider CONFIGURED — a cheap check with NO network probe.

    Reads settings directly and does NOT call build_provider()/_ollama_ready(). That matters
    because build_provider() probes the Ollama endpoint (an 8 s HTTP GET) whenever llm_provider
    resolves to "auto" — and the sidebar renders this on first paint and every rerun. The sidebar
    only needs to know whether a provider is set, not whether the endpoint answered right now
    (real readiness is checked on the CSR build page via population_llm_status)."""
    _refresh_llm_settings()
    try:
        from pip_api.config import get_settings

        s = get_settings()
        prov = (getattr(s, "llm_provider", "") or "").lower()
        if prov == "ollama":
            return True                                  # cloud key or local URL set by pip_bridge
        if prov == "anthropic":
            return bool(getattr(s, "anthropic_api_key", ""))
        if prov == "openai":
            return bool(getattr(s, "openai_api_key", ""))
        if prov == "auto":
            # configured if any credential/endpoint exists — decided WITHOUT a probe
            return bool(getattr(s, "anthropic_api_key", "") or getattr(s, "openai_api_key", "")
                        or getattr(s, "ollama_api_key", "") or getattr(s, "ollama_base_url", ""))
        return False
    except Exception:
        return False


# --- UI helpers only. extract_pdf / agents / storage path are unchanged. ------

_LIBRARY_READY = (DocStatus.COMPLETE, DocStatus.NEEDS_REVIEW)

# The stored document_type comes from the base extraction pipeline, whose classifier has no
# dedicated TLF class -- so an output package ("Tables and figures.pdf") is filed as "literature"
# or a generic bucket. The v2 Document Identity Engine (doc_identifier) DOES model TLF, so when the
# stored type is not already a confident clinical type we re-derive it here (deterministic, no LLM)
# and cache the verdict per file hash so the scan runs once, not on every library render.
_CLINICAL_TYPES = {"protocol", "sap", "tlf"}

# The library-card type refinement reads each non-clinical PDF and runs find_tables() to detect
# TLF packages -- expensive on a long document. With dozens of saved studies this made the Library
# landing take minutes on EVERY boot. The verdict never changes for a given file, so persist it to
# disk (keyed by file hash): computed once ever, then read back instantly on every later boot.
_LIB_TYPE_CACHE_PATH = _VAR / "lib_type_cache.json"
_LIB_TYPE_CACHE: dict[str, str] | None = None


def _lib_cache() -> dict[str, str]:
    global _LIB_TYPE_CACHE
    if _LIB_TYPE_CACHE is None:
        try:
            import json
            _LIB_TYPE_CACHE = json.loads(_LIB_TYPE_CACHE_PATH.read_text(encoding="utf-8"))
            if not isinstance(_LIB_TYPE_CACHE, dict):
                _LIB_TYPE_CACHE = {}
        except Exception:
            _LIB_TYPE_CACHE = {}
    return _LIB_TYPE_CACHE


def _lib_cache_save() -> None:
    try:
        import json
        _LIB_TYPE_CACHE_PATH.write_text(json.dumps(_lib_cache()), encoding="utf-8")
    except Exception as _csr_exc:
        swallow(_csr_exc, "pip_bridge")


def _effective_doc_type(stored: str | None, file_hash: str, storage_key: str, filename: str) -> str:
    """The type shown on a library card. A confident clinical stored type wins; otherwise the
    Document Identity Engine re-classifies from content (TLF-aware), falling back to the stored
    value when it cannot decide. The content scan is LIGHT (few pages/tables) and the verdict is
    cached to disk, so the Library view never pays the full parse more than once per file."""
    s = (stored or "").strip().lower()
    if s in _CLINICAL_TYPES:
        return s
    cache = _lib_cache()
    if file_hash and file_hash in cache:
        return cache[file_hash]
    verdict = s
    try:
        import doc_identifier
        pdf_bytes = storage().get(storage_key)
        # Light scan: a type label needs only text/heading signals, NOT a find_tables() sweep of a
        # 400-page file (that sweep is what made the Library view take minutes). table_scan=0 skips
        # it; the verdict is cached to disk so this runs at most once per file.
        cls = doc_identifier.classify_document(pdf_bytes, filename, use_llm=False,
                                               max_pages=10, table_scan=0)
        # only override with a clinical label the engine is actually confident about
        if cls and cls.label in _CLINICAL_TYPES and float(getattr(cls, "confidence", 0)) >= 60.0:
            verdict = cls.label
    except Exception:
        verdict = s
    if file_hash:
        cache[file_hash] = verdict
        _lib_cache_save()
    return verdict


def list_library() -> list[dict]:
    """Documents already extracted. Read-only; does not run the pipeline."""
    _ensure_db()
    bootstrap_org()
    out: list[dict] = []
    with session_scope() as db:
        rows = (
            db.query(Document)
            .filter(Document.status.in_(_LIBRARY_READY))
            .order_by(Document.created_at.desc())
            .all()
        )
        for d in rows:
            n_review = (
                db.query(Region)
                .join(Page, Region.page_id == Page.id)
                .filter(
                    Page.document_id == d.id,
                    Region.status.in_([RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED]),
                )
                .count()
            )
            meta = (d.doc_metadata or {}).get("fields") or {}
            proto = (
                (meta.get("protocol_number") or meta.get("study_id")
                 or meta.get("nct_number") or "")
            ).strip()
            created = d.created_at.strftime("%d %b %Y") if d.created_at else ""
            out.append({
                "id": str(d.id),
                "filename": d.filename,
                "page_count": d.page_count or 0,
                "coverage": float(d.coverage_pct or 0),
                "confidence": float(d.confidence or 0),
                "status": d.status.value,
                "document_type": _effective_doc_type(
                    d.document_type, d.file_hash, d.storage_key, d.filename),
                "protocol_number": proto or None,
                "review_count": int(n_review),
                "created_at": created,
                "sponsor": (meta.get("sponsor") or "").strip() or None,
            })
    return out


def load_document(doc_id: str) -> ExtractionResult:
    """Rehydrate an ExtractionResult from storage. No re-extraction."""
    _ensure_db()
    uid = uuid.UUID(str(doc_id))
    with session_scope() as db:
        doc = db.query(Document).filter(Document.id == uid).one()
        key = doc.storage_key
    pdf_bytes = storage().get(key)
    return _collect(uid, pdf_bytes)


def crop_region(pdf_bytes: bytes, page: PageView, bbox: list[float], dpi: int = 120):
    """Page raster cropped to a region's normalised bbox. Display only."""
    img = render_page_plain(pdf_bytes, page, dpi=dpi)
    w, h = img.size
    x0, y0, x1, y1 = bbox
    box = (
        max(0, int(x0 * w) - 4),
        max(0, int(y0 * h) - 4),
        min(w, int(x1 * w) + 4),
        min(h, int(y1 * h) + 4),
    )
    if box[2] - box[0] < 8 or box[3] - box[1] < 8:
        return img
    return img.crop(box)


def _rescore_page(db, page) -> None:
    """Page + document coverage rollup after a human review decision."""
    doc = db.query(Document).filter(Document.id == page.document_id).one()
    regions = list(page.regions)
    done = [r for r in regions if r.status in (RegionStatus.EXTRACTED, RegionStatus.NEEDS_REVIEW)]
    page.confidence = round(sum(r.confidence for r in done) / len(done), 2) if done else 0.0
    if regions:
        failed = sum(1 for r in regions if r.status == RegionStatus.FAILED)
        page.coverage_pct = (
            round(100.0 * (1 - failed / len(regions)), 2) if failed
            else max(page.coverage_pct, 100.0)
        )
    page.status = (
        RegionStatus.EXTRACTED
        if not any(r.status in (RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED) for r in regions)
        else RegionStatus.NEEDS_REVIEW
    )
    db.flush()
    pages = db.query(Page).filter(Page.document_id == doc.id).all()
    if pages:
        doc.coverage_pct = round(sum(p.coverage_pct for p in pages) / len(pages), 2)
        doc.confidence = round(sum(p.confidence for p in pages) / len(pages), 2)
    outstanding = (
        db.query(Region)
        .join(Page, Region.page_id == Page.id)
        .filter(
            Page.document_id == doc.id,
            Region.status.in_([RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED]),
        )
        .count()
    )
    if doc.status in (DocStatus.NEEDS_REVIEW, DocStatus.COMPLETE):
        doc.status = DocStatus.COMPLETE if outstanding == 0 else DocStatus.NEEDS_REVIEW
    db.flush()


def review_region(region_id: str, status: str) -> str:
    """Persist Accept / Fail. Does not re-run extraction. Returns document_id."""
    _ensure_db()
    uid = uuid.UUID(str(region_id))
    if status == "extracted":
        want = RegionStatus.EXTRACTED
    elif status == "failed":
        want = RegionStatus.FAILED
    else:
        raise ValueError(f"Unsupported review status: {status}")
    with session_scope() as db:
        region = db.query(Region).filter(Region.id == uid).one()
        page = db.query(Page).filter(Page.id == region.page_id).one()
        doc_id = str(page.document_id)
        region.status = want
        if want == RegionStatus.EXTRACTED:
            region.confidence = 100.0
            region.extracting_agent = "human:review"
        _rescore_page(db, page)
    return doc_id
