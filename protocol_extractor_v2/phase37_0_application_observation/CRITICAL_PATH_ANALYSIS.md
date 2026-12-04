# Critical path analysis

**Generated:** 2026-11-23T05:38:43Z

## Serial bottlenecks

1. **csr_ui_jobs** — one background worker; content and export do not overlap.
2. **Word COM `fill_template`** — single-threaded inserts; dominant Step 3 time (**NOT_MEASURED** numeric).
3. **Protocol synopsis LLM block** — 175s measured before parallel TLF work begins.
4. **extract_pdf** — when uncached, blocks intake before any CSR step.

## Parallelized (safe within step)

- Table summaries (`CSR_TABLE_WORKERS`)
- Figure explanations (`CSR_FIGURE_WORKERS`)
- Bundle tasks (max 3) — still after prep

## Must remain sequential

- Pipeline agent DAG per document (repair pass excepted)
- Step 1 ordering: protocol before TLF model context (current worker)
- Word open → section walk → save
