# Model routing report

**Generated:** 2026-11-23T05:38:43Z

| Traffic | Router | Default model (env) |
|---------|--------|---------------------|
| CSR JSON text | `csr_llm_routing` + `pip_bridge` | `OPENROUTER_MODEL` / Ollama tags |
| Vision / tables | gateway patch | same or hybrid → Claude |
| Reasoning bundles | `csr_reasoning` | `CSR_REASONING_MODEL` (local) |
| Embeddings | `csr_faiss_retrieval` | `OLLAMA_EMBED_MODEL` |
| Rulebook | `csr_rulebook_llm` | `CSR_ASSEMBLY_MODEL` local only |

**Inconsistency:** Reasoning and rulebook bypass OpenRouter even when CSR uses hosted provider — can cause "works in synopsis, fails in router" split-brain if local Ollama offline.
