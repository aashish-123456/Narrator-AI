# Phase 37.0.1 — Serial Gemma Inference Audit

**Generated:** 2026-11-24 · **Scope:** observation + recommendation only (no pipeline changes).
**Target document:** Deucrictibant PHA022121-C306 combined package (267 pages, 5.9 MB).

## Headline finding (this reframes the whole task)

The 95-minute build is **document EXTRACTION**, not CSR section drafting.

| Phase | Measured time | Share | Source |
|---|---|---|---|
| `extract_package` (18-agent vision pipeline) | **5,698.2 s (95.0 min)** | **99.1%** | `csr_tool/_last_build_timing.json` |
| CSR content assembly (section LLM calls) | **53.6 s** | 0.9% | same |
| **Total** | **5,751.8 s (95.9 min)** | 100% | same |

So the premise "Gemma is invoked through serial requests for individual CSR sections" is only
~1% of the cost. **The serial inference that dominates runtime is the per-region vision reads
during extraction** — above all the **53 table reads at `max_tokens=8000`** in `TableIntelligence`.

> NOTE: that run used **cloud** gemma4:31b (OpenRouter), where calls were partly parallel.
> On **local** gemma4:31b (Phase 2 target) the same calls run strictly serial on one CPU/GPU,
> so the per-call latency — not parallelism — is what must be cut.

## Files

| File | What it answers |
|---|---|
| `CURRENT_SERIAL_CALL_GRAPH.md` | every Gemma invocation site, order, model, tokens, downstream use |
| `LLM_REQUEST_TIMELINE.csv` | chronological request timeline for one build (measured + estimated) |
| `AGENT_CALL_MATRIX.csv` | per-agent: section, provider, calls/build, max_tokens, parallelisable |
| `PROMPT_DUPLICATION_REPORT.md` | repeated context, overlapping agents, discarded results |
| `SECTION_DEPENDENCY_MATRIX.csv` | per CSR section: sources, upstream/downstream, deterministic?, cacheable? |
| `INFERENCE_CONSOLIDATION_ANALYSIS.md` | strategies A–E compared (requests, tokens, runtime, risk) |
| `PROPOSED_INFERENCE_SCHEDULER.md` | single-queue warm-Gemma gateway design |
| `PROPOSED_CSR_EXECUTION_GRAPH.md` | proposed optimised call sequence |
| `PERFORMANCE_OPPORTUNITY_REPORT.md` | the 9 final answers + smallest safe implementation plan |

## Measurement honesty

- **MEASURED** = from `_last_build_timing.json` or the prior `phase37_*` telemetry.
- **CODE-DERIVED** = call site + `max_tokens` read directly from source (exact, but count-per-build
  depends on the document).
- **ESTIMATE** = labelled inline; never a benchmark.
- No full 95-minute build was run for this audit (per the protected requirements).
