# Implementation roadmap (authorization required)

**Generated:** 2026-11-23T05:38:43Z

**No optimizations implemented in Phase 37.0.**

## P0 — Correctness / reliability

| Item | Problem | Evidence | Change | Risk |
|------|---------|----------|--------|------|
| TLF Word placement | NOT_EMBEDDED registry | `TABLE_FIGURE_INTEGRITY_REPORT.csv` | Diagnose `fill_template` routing vs collected items | High — protected file |
| LLM failure visibility | Empty previews / 402 | ops logs | Hard-fail Step 1 on zero TLF | Low |
| Word COM hygiene | RPC hang | `_sla30_build.log` | Dedicated Word instance + timeout/retry policy | Medium |

## P1 — Performance (measured opportunities)

| Item | Evidence | Expected benefit |
|------|----------|----------------|
| Instrument E2E | NOT_MEASURED Word stage | Baseline for claims |
| JSON cache warm | existing `var-v2/json_response_cache` | **Estimated** large on rebuild |
| Skip redundant gate | duplicate assess | Small CPU |
| Increase parallel tables | 25s TLF stage measured | **Measured** stage already efficient vs protocol 175s |

## P2 — Architecture

Central inference gateway; incremental Step 1; SQLite stage cache (extend phase37_cache pattern).

## P3 — Advanced

LangGraph resume; NetworkX provenance; optional worker service for Word.

## Phases A–G (from spec)

- **A:** Instrumentation + E2E timings + token ledger
- **B:** Caching + incremental planner
- **C:** Resource-aware workers (already partial in csr_speed)
- **D:** Gateway + token optimization
- **E:** Evidence mapping correctness
- **F:** Incremental Word assembly
- **G:** Graph + distributed execution
