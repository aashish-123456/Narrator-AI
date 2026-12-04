# Inference consolidation analysis (strategies A–E)

**Baseline (MEASURED):** 5,698 s extraction + ~304 s content (cached-extraction regime) ≈ 100 min
first build. Extraction = 99% of the cost; `TableIntelligence` (53 reads @ `max_tokens=8000`) is the
single largest line.

All runtime numbers below for **local gemma4:31b** are **ESTIMATES** (no local 31b benchmark was run;
the model does not fit 16 GB without swap — see caveat). They are directional, not promises.

## The strategies

### A. Current — individual serial requests (baseline)
- Requests: ~100+ extraction + ~20–40 content.
- Runtime: 95 min extraction + 1–5 min content (cloud, partly parallel). On **local serial 31b**: far worse (per-call CPU latency × count).
- Risk: none (current behaviour).

### B. One structured evidence-prep request per source document, then selective drafting
- Idea: for the **content** phase, resolve a single "evidence bundle" per source (Protocol/SAP/TLF) in
  one pass, then draft sections from that bundle (many sections become deterministic lifts needing 0 LLM).
- Requests: content calls ~20–40 → **~5–10**.
- Token saving: removes repeated protocol/metadata context (PROMPT_DUPLICATION_REPORT §B). ESTIMATE −40–60% content tokens.
- Runtime saving: content 304 s → ~120–180 s (ESTIMATE). **Does nothing for the 95-min extraction.**
- Truncation risk: low (bundles are structured). Accuracy risk: low. Complexity: medium.

### C. Grouped drafting / batched region reads
- Idea (content): group *compatible* sections (see `PROPOSED_CSR_EXECUTION_GRAPH.md`) into one call each
  with an explicit per-section schema. Idea (extraction): batch several *small* table/figure crops from
  one page into a single vision call to amortise the fixed system prompt + model warm cost.
- Requests: extraction table calls 53 → **~page-count-of-tables (fewer)**; content ~10 groups.
- Token saving: amortises system prompt; ESTIMATE −10–20% extraction tokens, more on content.
- Runtime saving: ESTIMATE extraction −15–30% **if** batching holds accuracy; content −30%.
- Risk: **output truncation** if a grouped call exceeds context/`max_tokens`; **clinical accuracy** risk
  if two dense tables are merged and the model conflates them → cap group size (≤2–3 small tables), never
  merge dense multi-column tables. Complexity: medium-high.

### D. Parallel evidence prep with a single local Gemma queue
- Idea: keep the parallel *scheduling* (producers can prepare crops/prompts concurrently) but force a
  **single active 31B inference** via one queue (safe for 16 GB). This is the `gather_regions` model
  already shipped for cloud, re-pointed at a 1-wide local semaphore.
- Requests: same count as A.
- Runtime saving: on local, concurrency ≠ speedup (one model instance). Benefit is **pipelining**:
  crop/encode of call N+1 overlaps inference of call N. ESTIMATE −5–15%.
- Risk: low. Complexity: low (set `PIP_VISION_CONCURRENCY=1`, add keep-alive).

### E. Incremental redraft using cached validated content
- Idea: `phase37_incremental` already hashes inputs; on rebuild, reuse validated sections/tables and only
  re-infer what changed.
- Requests: **near-zero on rebuilds** of an unchanged document.
- Runtime saving: huge for iteration (ESTIMATE 90%+ on a no-change rebuild); **zero for the first build**.
- Risk: staleness if the hash misses an input; mitigated by the existing protected-hash report. Complexity: low-medium (mostly built).

## What actually moves the 95 minutes (ranked)

1. **Cut per-call output budget on table reads.** `max_tokens=8000` forces long CPU generation. Most
   table grids need far less. ESTIMATE: 8000→3000 on the 53 reads ≈ **−30–50% of the dominant line**.
2. **Keep the model warm** (`keep_alive`) so 31b is not reloaded between the ~100 serial calls. ESTIMATE
   saves the cumulative reload tax (tens of seconds × reloads). Could be minutes.
3. **Zero-LLM for ruled tables** (already in place) — verify it is firing so only *hard* tables hit vision.
4. **Right-size the model to the hardware.** 31b does not fit 16 GB; it swaps. gemma3:12b (8.2 GB) fits
   and runs several× faster per call. (Flagged because Phase 2 asks for 31b specifically — see caveat.)
5. **Incremental (E)** for every build after the first.

## Caveat on "local gemma4:31b in 30 min"
MEASURED project history: gemma4:31b (≈18–20 GB) OOM/﻿swaps on this 15.7 GB box; the 95-min run used
**cloud** 31b. On local 31b, strategies 1–3 above are necessary but may **not** be sufficient to reach
30 min because each swapped call is minutes. The honest target hierarchy:
- **30 min, local, reliable** → most realistic with **gemma3:12b** + warm + reduced tokens + ruled-table skip.
- **30 min, local, 31b** → only plausible if (a) RAM is increased so 31b fits without swap, or (b) call
  count is cut hard (batching) AND tokens reduced AND model kept warm; still an ESTIMATE, needs a bench.
