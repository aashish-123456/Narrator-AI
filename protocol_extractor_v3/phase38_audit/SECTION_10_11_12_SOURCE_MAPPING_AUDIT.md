# Phase 38 — §10/§11/§12 Source-Mapping Audit (does the tool work the way the spec requires?)

Date 2026-11-27 · Read-only trace of current code. Compares the requested Protocol→planned / SAP→methods / TLF→actual mapping against what the tool does today.

## Verdict in one line
**Partially.** Actual-result TLF **tables** ARE routed into the correct §11/§12 subsections by clinical family. BUT the §10/§12 **narrative prose is built from the protocol's PLANNED framework by design** (explicitly forbidden from stating actual counts), analysis-set populations (PEAS/SEAS/PPAS) are **not** modelled, and the **participants-vs-attacks** distinction is **not** implemented. So the tool does not yet treat §10/§11/§12 as "primarily actual study results."

## What MATCHES the spec
- **TLF tables routed by clinical family (not page proximity).** `csr_section11.efficacy_tlf_routing` (demographics→11.2, compliance→11.3, duration→11.4, efficacy→11.5) and `csr_assembly.*_tlf_routing`: `exposure_tlf_routing` (12.1), `ae_tlf_routing` (12.2), `sae_tlf_routing` (12.3), `death_tlf_routing` (12.4), `labs_tlf_routing` (12.5), `vitals_tlf_routing` (12.6). These place the real result tables in the right subsections.
- **Classify-before-routing at the SUMMARY level (spec rule 2 & 7).** `csr_table_intelligence.classify_table_family` + `prompt_clause_for_family` + `summary_should_be_suppressed` are wired into `csr_assembly.summarize_table` (lines ~2191–2304): a lab-narrative on an ethics/site/objectives/SoA table is rejected → `SUMMARY_NOT_GENERATED_EXTRACTION_INCOMPLETE`. This directly targets the "ethics table described as lab table" defect.
- **No-fabrication guards (spec rule 8).** The protocol narrative engines explicitly never invent counts.
- **Study identity gate.** `study_package_gate` / `study_context` reject foreign-study TLF tables before routing.

## What is PARTIAL
- **Table→summary association (spec rule 7).** Family-aware classification + post-check exist, but there is **no formal `table_id` + `source_component_id` contract** binding a summary to one exact table object; association is still by name/content heuristics, not a stable identity key. (This is Phase 38 §5.2's Table Intelligence Contract — only the summary-safety half is built.)
- **Supplementary appendix S1–S11 routing.** Routing is generic-by-family; there is **no explicit S1→§9.5 / S2→§10.1|§11.2 / S3→§11.2 / S4→§10.2 / S6→§11.3 / S7→§11.4-AMRA / …** mapping as the spec lists. The engine would place an S-table only if its family signal matches.
- **§12 narrative vs actuals.** §12.1 exposure, §12.2.1 AE summary, §12.3 SAE, §12.4 deaths are **protocol-PLANNED framework** narratives (csr_builder guards: "do NOT state any actual counts"). The actual counts live only in the routed TLF tables, not synthesised into the prose.

## What is MISSING (vs the spec)
- **§10 is protocol-planned, not TLF-actual.** `extract_study_population` builds 10.1 disposition / 10.2 deviations from the protocol's planned phases/rules; code comment: *"never actual counts … no actual patient counts fabricated from a protocol."* The spec requires actual screened/randomized/treated/completed/discontinued counts from the TLF. **No disposition-TLF→§10.1 narrative path exists.**
- **Analysis-set populations not modelled (spec rule 3).** `PEAS / SEAS / PPAS / Safety Analysis Set / PK Analysis Set` appear only as a §2 synopsis guard (`csr_synopsis.py`), nowhere in §10/§11/§12. There is **no population-verification step** ensuring a table's denominator matches its claimed analysis set, so a PEAS table could be narrated as "all randomized."
- **Participants-vs-attacks not separated (spec rule 4).** No `treated attacks / per-attack / number of attacks` handling anywhere in the build path. For this RAPIDe-3 crossover study, the engine cannot currently distinguish participant counts from treated-attack counts.
- **SAP version-delta not tracked.** The gate checks study identity, but does **not** record/flag that the SAP cites Protocol **Amendment 4 (15 Jan 2025)** while the protocol component is **Amendment 4.1 (17 Jan 2025)**. No version-reconciliation artifact.
- **Table extraction status vocabulary (spec §6).** `_grid_is_degenerate` + `SUMMARY_INCOMPLETE` exist, but the richer state machine (`SOURCE_IDENTIFIED → … → VISUAL_QA_PASSED / SOURCE_MISSING`) is not implemented.

## Root cause of the mismatch
The build path was designed around an upload that is a **protocol/SAP (planning) document**, with actual results arriving as **separate TLF files** that get routed as tables. Your composite package bundles Protocol+SAP+TLF/appendix together, so the "planned-narrative + routed-result-tables" split leaves §10/§12 prose planned while the actuals sit in tables — exactly the behaviour the spec wants changed.

## Recommended next step (no code changed yet)
Turn this into the **Sections 10–12 implementation spec**: (1) a Table Intelligence Contract with `table_id`+`source_component_id`+`table_family`+`analysis_population`; (2) disposition/exposure/AE/SAE/lab **result-synthesis** engines that read the routed TLF tables into the narrative (actuals, not planned); (3) an analysis-set + participants-vs-attacks model; (4) S1–S11 explicit routing with population checks; (5) SAP-vs-amendment version reconciliation; (6) the TEST-TBL-001..012 + population/attacks tests. Blocked on: the `(4)` source file (you're providing it) for the real S-table identities/pages.
