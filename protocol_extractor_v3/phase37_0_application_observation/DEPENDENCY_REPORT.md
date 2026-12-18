# Dependency report (Python / runtime)

**Generated:** 2026-11-23T05:38:43Z

## Python packages (observed imports)

| Package | Used for |
|---------|----------|
| streamlit | UI |
| sqlalchemy | pip_api DB |
| pywin32 / win32com | Word export |
| pymupdf (fitz) | PDF in export utilities |
| python-dotenv | Env load in CLI |
| concurrent.futures | Parallel LLM / tables |
| httpx/requests (via providers) | Ollama / OpenRouter |
| faiss (optional) | `csr_faiss_retrieval` |
| langextract (optional) | `lx_tables` |

## Repository layout dependency

- `protocol_extractor_v2` adds `pip-platform/apps/api` to `sys.path` (CLI and `pip_bridge`)

## Not present / deferred

- LangGraph, Celery, RQ, Redis (as required deps)
- Neo4j, PyTorch Geometric
- Separate FastAPI CSR service

## Risk

**Tight coupling** of Streamlit session + in-process extraction + Word COM makes horizontal scaling impractical without architectural split (see target architecture).
