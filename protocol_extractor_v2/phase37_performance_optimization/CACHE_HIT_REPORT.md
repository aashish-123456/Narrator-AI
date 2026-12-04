# Cache hit report

| Layer | Location | Measured hit ratio this session |
|-------|----------|--------------------------------|
| LLM JSON (memory) | `pip_bridge._JSON_CACHE` | **Not measured** (requires build with logging) |
| LLM JSON (disk) | `var/json_response_cache/` | **Not measured** |
| Phase 37 SQLite | `var/phase37_content_cache.sqlite3` | **N/A** (not wired to hot path) |
| Session TLF summaries | `st.session_state.csr_tlf_summaries` | Per Composer session |
| `_dq_body_lines` memo | In-process | **Estimated** high within single build (~20× calls → 1 parse) |

Disk JSON cache is documented in codebase as ~45× faster on identical rebuild when populated; that figure is **from prior project notes**, not re-benchmarked here.