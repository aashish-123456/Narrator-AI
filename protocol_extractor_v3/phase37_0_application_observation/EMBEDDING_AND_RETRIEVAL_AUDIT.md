# Embedding and retrieval audit

**Generated:** 2026-11-23T05:38:43Z

- Embeddings: Ollama HTTP; `_EMBED_CACHE` per model+text SHA1.
- FAISS index built per retrieval session when enabled — **not** persisted globally in hot path.
- Duplicate text: cache prevents re-embed for identical strings.
- Multiple agents searching same evidence: RAG bridge + router + deterministic `csr_assembly` routing — **overlap risk** when RAG toggle on.
