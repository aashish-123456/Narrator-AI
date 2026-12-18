# Phase 38 — Stage A Report (Repository & Source Audit + Protected-File Checks)

Date: 2026-11-26 · Scope: **read-only**. No application code was modified. A CSR build (WINWORD + Python worker) was running during the audit and was deliberately left untouched.

## Stage A deliverables (written to `phase38_audit/`)
- `PROTECTED_HASH_VERIFICATION.txt`
- `SOURCE_COMPONENT_REGISTER.csv`
- `REPOSITORY_INVENTORY.md`
- `IMPLEMENTATION_STATUS.csv`
- `CSR_DEFECT_REGISTER.csv`
- `TEST_COVERAGE_MATRIX.csv`
- `PHASE38_STAGE_A_REPORT.md` (this file)

## Two GATING findings — Stage B is blocked until resolved

### BLOCKER 1 — Protected hash mismatch (`pip_bridge.py`)
- Baseline (prompt): `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`
- Current: `d647fb083e5ff9b87f3582ab8bd79ed81c5aa8bf24f7641f930c427feeb03b58`
- `pip_bridge.py` was **not** modified this session (read-only). It legitimately evolved in prior, authorized work (NVIDIA/OpenRouter/AnyRouter branches, JSON salvage/retry, cache). The baseline is **stale**, not corrupted.
- **Decision needed:** re-baseline to `d647fb08…` (accept current) **or** restore the exact `249979d2…` copy. The audit will keep `pip_bridge.py` do-not-modify either way.

### BLOCKER 2 — Composite source `Document C` missing
- The named `…Deucrictibant(4).pdf` does **not** exist on disk.
- A same-title copy **without** `(4)` IS present (5.9 MB; study **PHA022121-C306**, Protocol **Amendment 4.1**, dated **17 Jan 2025**) and was used for the synopsis verification earlier.
- **Decision needed:** provide the `(4)` copy, **or** approve the available non-`(4)` copy as the Document C substitute (I will document the substitution). Per the prompt, I will not silently substitute.

## Key audit conclusions
1. **The reported table defect is already addressed in current code but UNVERIFIED on output.** Document A (26 Nov, 13:14) was generated *before* several of today's fixes. The "six columns, no data rows / absent Hb-WBC-…" summary is the degenerate-grid defect that `summarize_table` + `_grid_is_degenerate` now suppress (emit a review-flag placeholder instead). It must be re-verified on a **fresh** build, not assumed fixed.
2. **The ethics-table-described-as-lab defect (DEF-002) is NOT fully fixed.** It requires the Phase 38 **Table Intelligence Contract** (§5.2) — a structured table object with `table_id` + `source_component_id` and an association gate so a summary is bound to its exact table, never by page proximity/family guess. This is the single most important NOT_IMPLEMENTED item.
3. **Most CSR_CHANGES_BY_SECTION.md items are implemented**; the IMPLEMENTED_NOT_VERIFIED ones need output verification on a fresh NVIDIA build. The genuinely NOT_IMPLEMENTED Phase 38 items: Table Intelligence Contract, identity-bound table→summary association gate, unified source-component registry + precedence matrix, NL section-correction workflow, and the TEST-TBL-001..012 suite.
4. **Test interpreter trap** must be honored in Stage E: run with the uv app interpreter + `venv` PYTHONPATH (not `.venv-1`, broken Pillow).

## Proposed Stage B+ plan (for approval)
- **Stage B:** full defect inventory by reading Document A (26 Nov) page-by-page vs Document B (13 Nov) vs template, and decomposing Document C into components (needs BLOCKER 2 resolved). Populate the defect/traceability registers with real page references.
- **Stage C:** implement the Table Intelligence Contract + identity-bound summary association (DEF-002) as an **additive** module; add TEST-TBL-001..012.
- **Stage D–F:** section-by-section corrections for the verified NOT/ PARTIAL items; regenerate.
- **Stage G–H:** fresh NVIDIA build + visual/evidence acceptance vs the 13 Nov reference.

**I will not modify any application code until both blockers are resolved and you approve the Stage B scope.**
