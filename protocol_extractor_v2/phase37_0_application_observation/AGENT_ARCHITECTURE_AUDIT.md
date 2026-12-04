# Agent and LLM architecture audit

**Generated:** 2026-11-23T05:38:43Z

## Two layers

1. **Extraction agents** (pip_api) — layout, OCR, tables, figures, structure; triggered once per `extract_pdf`.
2. **CSR population agents** (functions, not separate processes) — title/synopsis, table summaries, figure narratives, evidence router, optional RAG.

## Provider topology

- **Primary JSON path:** `pip_bridge` → `LLMGateway` (OpenRouter-as-Ollama, Ollama cloud/local, Anthropic, hybrid).
- **Secondary:** `csr_reasoning.GPTOSSClient` — direct `/api/chat` to local Ollama (`CSR_REASONING_MODEL`).
- **Tertiary:** `csr_rulebook_llm` — local `/api/generate` only (experimental).
- **Embeddings:** `csr_faiss_retrieval.embed` — Ollama `nomic-embed-text` with in-memory cache.

## Client instantiation

- Single gateway patch at `pip_bridge` import; **not** per-agent HTTP clients for main JSON.
- Reasoning client separate instance with own cache.

## Silent failure modes (observed patterns)

- `summarize_table` / workers: empty summary cached only if non-blank; blank triggers serial retry (UI).
- JSON salvage / retries in `pip_bridge._json_with_retry`.
- Router: bundle empty may fall back to deterministic routing (code comments in `csr_export`).

## Dead / unused outputs

- Rulebook engine path not default.
- Bulk `csr_sections_llm_population` not on main Composer button path.
