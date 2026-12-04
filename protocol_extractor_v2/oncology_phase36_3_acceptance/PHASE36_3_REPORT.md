# Phase 36.3 template integrity and evidence-gated population

Phase status: **PARTIAL**.

This is an engineering integrity audit of the three synthetic packages. It is not clinical validation, regulatory authorization, or production readiness.

## Status by layer

| Layer | Status | Evidence |
|---|---|---|
| Code tests | PASS | 359 passed, 0 failed in focused + safe suites |
| End-to-end workflow | PARTIAL | Fresh DOCX/PDF generated for all three studies |
| Rendered-document quality | PARTIAL | Diagnostic leaks removed; Table IV/V zeros remain but are flagged |
| Evidence and validation | PARTIAL | Conflicts, missing sponsor, unresolved dates retained |
| Clinical review | NOT_VERIFIED | No qualified reviewer |
| Production security | BLOCKED | OIDC unconfigured |

`POPULATED` remains **0**. That is a correct gate outcome, not an implementation bug.

## Baseline

- Phase 36.2 report and CARD/NEURO/ONC CSRs were inspected first.
- `pip_bridge.py` SHA-256 `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec` matched.
- `extract_pdf` was not modified.
- Original template unchanged.
- Phase 36.2 artifacts were not overwritten.

## Defect A — Table IV / Table V placeholder zeros

**Origin.** Both tables are literal content in the original Word template. `fill_template` leaves them in place for the writer (`csr_export.py` §10 comment). The zeros (`LOST TO FOLLOW UP (0)`, Table V `0` cells) are template placeholders, not source-derived counts and not calculated results.

**Fix.** The template was not edited and the tables were not deleted. A labelled review notice was inserted after §10.1 and §10.2:

`Draft, not approved. Table IV/V cells are template placeholders. They are not verified study results and are not zero-event findings.`

Inspected in the fresh PDFs: CARD p19/p21, NEURO p19/p20, ONC p19/p20.

## Defect B — why `POPULATED` is zero

Traced from `csr_population_engine` / `csr_content_intelligence` drafts through `csr_full_template._final_status` and `assess_sections`.

`POPULATED` is assigned only when `accepted_for_population` is true after empty validation findings. `draft_section`, `assess_sections`, and the population engine all force `accepted_for_population=false` and `reviewer_approved=false`. Insertion is a separate status. There is no authenticated reviewer (OIDC blocked).

This is a deliberate rule, not a wiring defect. Zero `POPULATED` is retained.

Gate-decision matrix, 75 headings × 3 studies = **225**, mutually exclusive:

| Primary reason | Count | Meaning |
|---|---|---|
| SOURCE_NOT_PROVIDED | 211 | No same-study evidence assigned to the heading |
| HUMAN_REVIEW_REQUIRED | 9 | Candidate or draft exists; gate not accepted |
| UNRESOLVED_CONFLICT | 3 | CARD 9.1.1 / 11.2 / 11.4 ages 64 vs 70 |
| EXTRACTION_INCOMPLETE | 1 | CARD 9.6 failed empty source |
| EXPLICITLY_NOT_APPLICABLE | 1 | CARD 11.5.4 scoped NA |
| ACCEPTED / POPULATED | 0 | Authenticated review required |

## Defect C — CARD §12.3 diagnostic leakage

**Cause.** `fill_template` inserted `_NO_SOURCE_MSG` (“No directly matching source evidence was identified for this section.”) as body text when the insertable TLF list had no SAE table. CARD still had an SAE draft from EV-P34-SAE, so the processing sentence sat under the clinical draft.

**Fix.** Downstream sanitizer `csr_document_integrity.sanitize_diagnostics` deletes those processing sentences from the rendered CSR. The finding remains in `SECTION_DIAGNOSTIC_LEAKAGE.csv`.

Inspected CARD p26: SAE draft `2/20 (10.0%)` remains; the no-source sentence is gone. The same filter cleared the §12.2.3 treatment-related processing sentence. The §12.2.4 appendix pointer was kept because it is required template language, not a processing diagnostic.

## Defect D — ethics boilerplate

Template §5 still states Helsinki, ICH GCP, and written informed consent. That is required generic template language, not study-source evidence. It was not removed. `ETHICS_TEXT_AUDIT.csv` classifies it as `REQUIRED_GENERIC_TEMPLATE` / `TEMPLATE_REQUIRES_CONFIRMATION`, `verified_study_fact=false`. Empty ethics-committee date cells remain `STUDY_SPECIFIC_UNSUPPORTED`.

## Regression fixtures retained

- CARD ages 64 vs 70 unresolved; neither selected.
- ONC planned N 30 vs 36 remains `CONFLICT`.
- AE `8/20 (40.0%)` and SAE `2/20 (10.0%)` keep their sources.
- `SYN-OTHER-9999` / `99.0%` excluded.
- 11.5.4 NA only on CARD with explicit source.
- Deviation “1 of 20” remains under CARD §10.2.
- 9.6 failed extraction is not a zero-event claim.
- Neurology sponsor not invented.
- Report date remains `[Dd month yyyy]`; title pages `complete=false`.

## Models

- Extraction `gemma4:31b` at `http://127.0.0.1:11434`: configured; this run `llm_calls` 0; equivalence PASS.
- Drafting `gemma4:latest`: EXECUTED locally for all three studies.
- Embeddings `nomic-embed-text:latest`: NOT_RUN; not required by labelled-package retrieval.
- External inference: none.

## Tests

Focused: `python tests_phase36_3_integrity.py` — 5 passed.

Also run: Phase 36.2 quality (9), Phase 36.1 repair (4), phases 9–16, `tests_regression.py` (137), `tests_export_bridge.py` (23), `tests_csr_intelligence.py` (18), `tests_master_prompt.py` (48), `tests_csr_section_integrity.py` (6), `tests_frontmatter_direct.py` (49).

Combined: **359 passed, 0 failed**.

Not run, with reason:

- `tests_phase17` through `tests_phase35` — would rewrite historical artifacts.
- `tests_phase36_acceptance.py` / `tests_phase36_2_acceptance.py` — would overwrite prior phase outputs.
- `tests_frontmatter.py` — pytest is not installed.
- Production OIDC — BLOCKED.
- Qualified clinical review — NOT_RUN.

Protected differences: 0. Template unchanged: true. `pip_bridge.py` unchanged: true. Production database unchanged: true.

## Remaining limitations

- Table IV/V placeholder zeros are still visible in the template tables. They are now explicitly flagged, not removed.
- Ethics boilerplate still reads as if the study was conducted; confirmation is required.
- Production authentication is unconfigured.
- No qualified clinical review was performed.
- Word COM archives are not byte-identical across reruns.

`POPULATED` is still 0. These drafts are not approved and do not authorize a CSR.
