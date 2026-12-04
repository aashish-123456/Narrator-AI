# Prompt duplication & overlap report

## Method
Compared the construction of every prompt in the call graph (system text, user text, attached
context/images) by reading the call sites. "Duplication" = identical *bytes* re-sent across calls;
"overlap" = different calls doing semantically related work on shared source material.

## A. Extraction phase (the 95-minute phase)

| What | Duplicated? | Detail |
|---|---|---|
| System prompt per agent | **YES, verbatim** | Every `TableIntelligence` call re-sends the same ~0.3 KB system prompt; same for `VisualExtractor`, `DiagramInterpreter`. 53+ tables × identical system text. |
| Region image (user content) | **NO — unique** | Each call sends a *different* cropped PNG. This is the real token/compute cost and it is not duplicated. |
| Whole-page raster re-render | **Partially avoided** | `Context.raster()` caches page PNGs per page (`_rasters` dict), so multiple regions on one page share one render. Good. |
| JSON response cache | **Dedups re-runs** | `CSR_JSON_CACHE` (pip_bridge) returns a prior identical request's response — helps *rebuilds*, not the first build. |

**Conclusion:** within extraction there is **little redundant input** to eliminate — the images are
genuinely distinct. The lever is *fewer/cheaper calls per region* and *not reloading the model*, not
de-duplication. (Exception: the repeated system prompt is tiny; batching several table crops into one
call would amortise it — see consolidation strategy C.)

## B. CSR content phase (the 54–304 s phase)

| What | Duplicated / overlapping? | Detail |
|---|---|---|
| Protocol objectives/design text | **OVERLAP** | `csr_synopsis._enrich` (§2) and `csr_builder` design/objective drafters (§8/§9.1) read the same protocol regions. Related, but outputs differ (synopsis table vs narrative). |
| Study metadata (title, sponsor, phase) | **OVERLAP** | Re-derived in title-page, synopsis, and several section drafters rather than resolved once. |
| Table summaries vs table extraction | **OVERLAP, not duplicate** | Extraction already read each table (grid); `summarize_table` reads it *again* to write a 10–15 line prose summary. Two passes over the same table. |
| System instructions per section drafter | **YES, verbatim** | ~10 section drafters each re-send similar CSR-writing system text. |

## C. Overlapping agents (do NOT merge blindly)

| Agent A | Agent B | Relationship | Safe to merge? |
|---|---|---|---|
| `TableIntelligence` (extraction) | `summarize_table` (content) | both consume the same table | **Partial** — summary could reuse the already-extracted grid as text context instead of re-imaging; keep as separate *prompt*, drop the re-read. |
| `csr_synopsis._enrich` | `csr_builder` objective/design drafters | shared protocol source | **No full merge** — synopsis = ICH table, drafters = narrative. Share a *resolved evidence bundle*, not one call. |
| `csr_reasoning` (GPT-OSS router) | deterministic evidence routers | both route evidence | **No** — reasoning is flag-gated and optional; deterministic path already places tables. |

## D. Calls whose results are discarded/overwritten

- `csr_claude_review` (export QC) can re-review sections already drafted; its edits may overwrite
  deterministic text — **optional, off by default**.
- RAG narrative gap-fill (`CSR_RAG_NARRATIVES`) only fills *empty* sections and "never overwrites a
  populated deterministic section" (per module docstring) — no discarded work, but an extra pass when on.
- Repair pass (`_REPAIR_STAGES`) re-runs extractors over *newly recovered* regions only — bounded to one
  pass; not a duplicate of the whole document.

## E. Net opportunity from de-duplication alone
**Small for extraction** (images are unique). **Moderate for content**: resolve study-metadata and a
per-source evidence bundle **once**, pass by reference to section drafters, and let `summarize_table`
reuse the extracted grid text instead of re-imaging. Estimated content-phase saving: a few of the
~20–40 content calls — i.e. seconds, not minutes. **The minutes are in extraction** (see
`INFERENCE_CONSOLIDATION_ANALYSIS.md`).
