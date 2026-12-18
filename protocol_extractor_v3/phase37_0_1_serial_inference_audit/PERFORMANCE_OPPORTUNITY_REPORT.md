# Performance opportunity report — the 9 final answers

Grounded in `csr_tool/_last_build_timing.json` (MEASURED) + code inspection (CODE-DERIVED). Runtime
projections for local 31B are **ESTIMATES** (no local 31B benchmark was run; protected requirement).

## 1. Total number of Gemma calls per build
**CODE-DERIVED, document-dependent.** For the 267-page Deucrictibant package:
- Extraction: ~**100+** (≈1/page classify + OCR on scanned pages + **53 table reads** + figures + diagrams + 2–4 structure).
- Content: ~**20–40** (≈10 section drafters + 1–5 synopsis + N table summaries + N figure narratives).
- Exact per-call input/output tokens: **NOT_MEASURED** (gateway does not export them today).
- **Total ≈ 120–140 Gemma calls**, of which ~75% are extraction.

## 2. The five calls that consume the most time
(Extraction = 5,698 s = 99%; within it, by `max_tokens` and count — ESTIMATE of ranking)
1. **`TableIntelligence` primary table reads — 53 × `max_tokens=8000`** → the dominant line.
2. `_recover_borderless` table recovery — `max_tokens=6000` (when borderless TLF present).
3. `DiagramInterpreter` — `max_tokens=4000` (study-design/CONSORT graphs).
4. `OCRConsensus` — vision OCR on any scanned pages (left serial).
5. Content: `protocol_title_synopsis` stage — **175 s MEASURED** (largest single content line).

## 3. Which calls repeat the same evidence
- **Extraction:** region images are unique; only the **system prompt repeats** (tiny). Page rasters are
  already cached (`Context._rasters`).
- **Content:** study metadata and protocol objective/design context are **re-derived** across title-page,
  synopsis and section drafters; `summarize_table` re-reads tables already extracted. (See PROMPT_DUPLICATION_REPORT.)

## 4. Which tasks can be combined safely
- Content: resolve **study metadata once** + **one evidence bundle per source**, reused by all sections.
- Content: group **compatible** narrative sections (background; design+population; efficacy; safety) —
  **never** merge planned methods with results, never co-batch dense tables.
- Extraction: batch only **small** table/figure crops from the same page (≤2–3), to amortise system prompt.

## 5. Which tasks can be parallelized
- Cloud: all per-region vision (already done — `gather_regions`, `PIP_VISION_CONCURRENCY`).
- Local: **not truly** — one model instance serialises. Benefit is **pipelining** (encode next while
  inferring current) + keeping the model warm, not concurrency. Set local `PIP_VISION_CONCURRENCY=1`.

## 6. Which tasks must remain sequential
- Any two calls needing simultaneous 31B residency on 16 GB (all of them → single queue).
- Extraction **stages** (classification → layout → text → tables → visuals → captions → structure):
  each mutates the shared SQLAlchemy session; stage order is a real dependency.
- §11/§12 narrative depends on §14 table extraction completing first.

## 7. Proposed optimised call sequence
See `PROPOSED_CSR_EXECUTION_GRAPH.md`: warm-up → deterministic-first extraction → vision only for hard
regions (right-sized tokens, priority-ordered, checkpointed) → bundle-first content with deterministic
lifts and bounded grouped drafting → unchanged `fill_template`.

## 8. Expected token savings & runtime improvement (ESTIMATES — not benchmarks)
| Lever | Token effect | Runtime effect | Confidence |
|---|---|---|---|
| Right-size table `max_tokens` 8000→3000 | −30–50% on the dominant line | large | medium |
| `keep_alive` (no reload across ~120 calls) | none | medium–large | high (standard Ollama behaviour) |
| Ensure ruled-table 0-LLM path fires | removes easy tables from vision | large | medium |
| Bundle-first + grouped content | −40–60% content tokens | content 304 s → ~150 s | medium |
| Incremental rebuilds (existing) | ~0 on rebuild | 90%+ on no-change rebuild | high |
| Right-size model to RAM (gemma3:12b) | n/a | several× per-call | high |

**Net (ESTIMATE):** with warm + right-sized tokens + ruled-table skip, a **cloud/fitting-model** build
plausibly reaches ~20–30 min. For **local 31B on 16 GB**, these help but swap per call may keep it above
30 min — reaching 30 min local most reliably needs **more RAM** or **gemma3:12b**. Needs a one-off bench to confirm.

## 9. Smallest safe implementation plan (do after authorization)
Ordered by value/risk, each independently shippable, none touching protected files:
1. **Add `keep_alive`** to `OllamaProvider` local path (env `OLLAMA_KEEP_ALIVE`, default `-1`). *Lowest risk, high value.*
2. **Right-size table `max_tokens`** (env `PIP_TABLE_MAX_TOKENS`, default 3000; retry larger only on truncation). *Low risk.*
3. **Verify/record** that ruled tables take the 0-LLM path; add a per-build Gemma-call + token counter to `AgentRun` export. *Observation; no behaviour change.*
4. **Single local queue** (`PIP_VISION_CONCURRENCY=1` + warm-up ping). *Low risk.*
5. **Content:** resolve metadata once + per-source evidence bundle; convert the remaining LLM lifts that
   are already deterministic-capable to 0-LLM. *Medium risk — guard with regression suite.*
6. **(Optional) grouped drafting** for compatible sections. *Higher risk — behind a flag, validate parity.*

> Protected & untouched: `extract_pdf`, `pip_bridge.py`, the Word template, `fill_template`, auth, POPULATED rules.
> No full 95-minute build was run for this audit.
