# Token waste analysis

**Generated:** 2026-11-23T05:38:43Z

## High-impact waste vectors (assessment)

| Vector | Mechanism | Mitigation class |
|--------|-----------|------------------|
| Re-extract + vision | `force=True` or cache miss | Content-addressed extract cache (exists: hash) |
| Per-table fresh summary | Full Step 1 rebuild | Incremental planner + session cache (partial exists) |
| Scanned misclassification | Short text → scanned → VLM OCR | Page profiler tuning / hybrid rules |
| Duplicate JSON prompts | Independent modules | Central gateway + prompt registry |
| Claude review on all | `CSR_CLAUDE_REVIEW=1` | Targeted QC only |
| Reasoning router + heuristics | Both run | Single decision layer |

**Measured token rows:** see `TOKEN_CONSUMPTION_AUDIT.csv` (partial sample only).

**NOT_MEASURED:** Total tokens per full E2E CSR on PHA022121 package.
