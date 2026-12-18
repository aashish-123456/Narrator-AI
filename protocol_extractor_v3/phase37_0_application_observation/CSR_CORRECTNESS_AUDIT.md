# CSR correctness audit

**Generated:** 2026-11-23T05:38:43Z

## Reference artifact evidence

`phase_csr_completeness/PHASE_FINAL_REPORT.md` (2026-11-19):

- Output DOCX **134 KB**, **9 Word tables**, many TLF rows **NOT_EMBEDDED** in `TABLE_FIGURE_REGISTRY.csv`.
- Phase 5 assembly **PARTIAL**; clinical acceptance **BLOCKED** on reviewer gate.

## Failure origin hypotheses (attributed)

| Symptom | Earliest stage | Downstream |
|---------|----------------|------------|
| Missing §11–§12 tables | Word `fill_template` routing / gated TLF set | Thin results sections |
| Thin §9.3 eligibility | Protocol extraction or LLM truncate | Wrong CSR narrative |
| SAP methods as results | Mapping/prompt guard | Regulatory critical — deterministic checks needed |
| Foreign study tables | `study_package_gate` or gate bypass | Wrong numerics |

## Safeguard checklist (code intent vs observed)

| Rule | Status |
|------|--------|
| Distinct analysis populations | Modeled in prompts; **verify per build** |
| Denominators in tables | Depends on TLF markdown fidelity |
| Missing AE → zero claims | Review required; not fully automated |
| Provenance per claim | Partial — summaries lack universal cite anchor |
| Planned vs observed | Synopsis guards; **not exhaustive** |

See `CSR_DEFECT_ATTRIBUTION.csv` and copied integrity CSVs.
