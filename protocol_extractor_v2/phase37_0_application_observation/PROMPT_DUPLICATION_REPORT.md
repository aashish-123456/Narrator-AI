# Prompt duplication report

**Generated:** 2026-11-23T05:38:43Z

## Repeated system patterns

- Clinical JSON schema instructions repeated across `csr_builder`, `csr_synopsis`, `csr_assembly.summarize_table`, `csr_figures` (separate modules, separate prompt strings).
- **Hybrid** path may duplicate escalation instructions in `pip_bridge`.
- Reasoning router uses distinct prompt set in `csr_reasoning` — overlaps conceptually with `evidence_router` heuristics.

## Full-document context risk

- `summarize_table` sends table markdown + glossary (not full PDF) — **appropriate**.
- Synopsis enrichment may pull large protocol+SAP text windows — **moderate token risk**.
- Intake vision sends **page images** — high token per scanned page.

## Consolidation opportunity (assessment only)

- Central prompt registry + shared clinical guardrails (POPULATED, no fabricated numerics) — see roadmap P2.
