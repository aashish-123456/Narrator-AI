# Evidence engine audit

**Generated:** 2026-11-23T05:38:43Z

## Components

- `evidence_registry.build_registry` — flattens ExtractionResult (read-only).
- `evidence_store.EvidenceStore` — SQLite optional CSR cache keyed by package hash.
- `csr_post_extraction` — normalize + retrieve; `PIPELINE_VERSION` stamp.
- `csr_faiss_retrieval` — optional FAISS + Ollama embed.
- `study_package_gate` — identity + FOREIGN quarantine.
- `evidence_router` — LLM bundle selection atop deterministic candidates.

## Recalculation

| Asset | On each build? |
|-------|----------------|
| Embeddings | If RAG path enabled; else skipped |
| Registry | Rebuilt from session results |
| Router cache | Keyed by generation id — survives within session |
| evidence_store | Invalidates on template/prompt version in cache_key |
