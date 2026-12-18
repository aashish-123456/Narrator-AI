# Performance baseline

**Generated:** 2026-11-23T05:38:43Z

## Measured — Step 1 content only

Source: `csr_tool/_last_build_timing.json`

| Stage | Delta (s) | Cumulative (s) |
|-------|-----------|----------------|
| protocol_title_synopsis | 175.2 | 175.2 |
| tlf_summaries | 25.4 | 200.6 |
| figures_sap_95_abbr | 94.2 | 294.8 |
| content_done | 9.2 | **304.0** |

**NOT_MEASURED in same artifact:** Word `fill_template`, intake `extract_pdf`, end-to-end wall clock from button to PDF.

## Estimated full user build (~1 hour) — **estimate, not benchmark**

Composition: intake extract (0–40+ min if uncached large PDF) + Step 1 (~5 min measured sample) + Step 3 Word (commonly **15–40 min** per UI copy and ops notes) + optional router/RAG.

## Extraction sample

60-page CAD PDF: **803.8s until stopped**, incomplete (`EXTRACTION_TIMING_REPORT.json`).

## Memory

`phase37_performance_optimization/MEMORY_PROFILE.csv` — sample ~430–560 MB during Step 1 (build 743471f933e348c0).
