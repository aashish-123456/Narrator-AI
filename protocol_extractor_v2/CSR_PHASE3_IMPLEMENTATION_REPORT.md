# CSR Phase 3 implementation and validation report

Final disposition: **REVIEW_REQUIRED**. Generation succeeded, but this artifact is not an approved final CSR.

## 1. Changed execution flow

The opt-in production path is:

1. `pip_bridge.extract_pdf` performs fresh Protocol/TLF extraction.
2. `study_package_gate.assess_package` validates the package, including TLF identity when a TLF is present.
3. Existing title-page, synopsis, assembly, TLF and figure builders produce the legacy renderer inputs.
4. `csr_export.fill_template` calls `csr_export_bridge.prepare` only when `CSR_USE_POPULATION_MAP` is enabled.
5. `evidence_registry.build_registry` and `EvidenceStore.save_registry` persist the current-package evidence.
6. `csr_contract_coverage.coverage_report` and `csr_template_intelligence.build_contracts` interpret the actual template headings.
7. `csr_intelligence.deterministic_decisions` is used by default; `csr_population_map.build_population_map` is used only when `CSR_INTELLIGENCE_USE_LLM` is explicitly enabled.
8. `csr_export_bridge._drop_invalid` removes missing, foreign-study and incompatible fact-status selections.
9. `csr_section_builder.build_section_contents`, claim provenance and abbreviation reconciliation run over the validated map.
10. `csr_export_bridge._build_export_bundles` maps evidence back to original `CSRItem`/figure objects. The exporter therefore preserves source grids, values, captions and footnotes.
11. Sections 11 and 12 consume authoritative bundles when explicitly enabled. Section 11.5 narrative uses actual TLF prose only. Duplicate legacy/new artifact insertion is suppressed.
12. Section 13 calls the existing `section13_synthesis.build_section13` validator. Only validated claims are rendered, with claim-level provenance. GPT-OSS proposals remain disabled unless explicitly requested.
13. Section 14 uses the complete source artifact set, with intelligence identity/completeness auditing.
14. The existing Word exporter saves DOCX/PDF. `csr_export_bridge.finalize` records decisions, mapping audit, provenance, abbreviation QA and post-save structural checks.

Default production behavior is unchanged. `CSR_INTELLIGENCE_SECTIONS=11,12,13,14` controls rollout. GPT-OSS selection remains off unless separately enabled.

## 2. Changed modules

- `csr_contract_coverage.py`: conservative heading normalization, ambiguity reporting and full 75-node contract review output.
- `csr_template_intelligence.py`: deterministic semantic profiles for generic/low-confidence regulatory headings.
- `csr_export_bridge.py`: per-section rollout, persistent registry, validated artifact mapping, duplicate suppression, Section 14 audit, claim/abbreviation QA and complete audit serialization.
- `csr_export.py`: opt-in bridge invocation, bundle routing and package assessment that requires TLF identity when TLF input is present.
- `csr_claim_provenance.py`: claim-level provenance for copied, combined, artifact and unsupported builder content.
- `tests_export_bridge.py`: normalization, rollout, duplication, provenance and incompatible fact-status regression tests.
- `tests_master_prompt.py`: corrected synopsis conduct-gating expectation.
- `scripts/dump_template_headings.py`: actual-template heading inventory.
- `scripts/run_oncology_phase3.py`: reproducible fresh deterministic oncology extraction/export.

## 3. Template contract coverage

Actual regulatory template result:

- Heading-style nodes: 75
- Contracts: 75
- Missing, duplicate/ambiguous, unsupported, incomplete or low-confidence contracts: 0
- Incorrect expected-content-type findings: 0
- Unresolved interpretations: 0
- Ambiguous normalized matches: 0

Recorded conservative repairs:

- `EFFICACYRESULTS AND TABULATIONS OF PATIENT DATA`
- `DRUGDOSE AND RELATIONSHIP TO RESPONSE`
- `INCIDENCE OFADVERSE EVENTS`

Original displayed titles remain unchanged. Stable IDs are based on semantic title paths, not printed numbers. The complete per-node review (purpose, sources, content types, artifact policy, missing-evidence behavior, confidence and unresolved issues) is in `oncology_phase3_deterministic/contract_coverage_report.json` and the `contract_coverage.contract_review` array in `phase3_report.json`.

## 4. Per-section integration

- Section 11: **ENABLED**. Validated population bundles are authoritative for mapped efficacy content.
- Section 12: **ENABLED**. Safety subdomains are selected independently; missing actual evidence remains explicit.
- Section 13: **ENABLED_VALIDATED_SYNTHESIS**. The rendered discussion passed its validator (`PASS`) but contains only the supported population statement. It does not add an efficacy or safety conclusion, and the CSR remains `REVIEW_REQUIRED`.
- Section 14: **VALIDATED_COMPLETE_REGISTRY**. All 13 source TLF tables are inventoried, not only those used in narrative sections.

Selection examples:

- Section 11.5 selected Protocol evidence `EV-000058`, `EV-000148`, `EV-000150` and 15 actual TLF evidence objects including `EV-000789`, `EV-000800` and `EV-000815`.
- Section 11.5.2.1 retained Protocol/SAP method evidence and rejected actual TLF `EV-001089` as `WRONG_FACT_STATUS`.
- Sections 12.1, 12.2.2, 12.3, 12.4 and 12.5 selected no unconfirmed actual artifacts; candidates were retained in the rejection ledger as `UNCONFIRMED_SUBDOMAIN` or wrong-domain evidence.
- Artifact mapping audit: 29 decisions; 9 mapped and 20 duplicate insertions suppressed.

## 5. Section 14 completeness

- Included: 13 tables
- Excluded: 0
- Figures: 0
- Duplicate source artifacts: none inserted
- Identity gating: on
- Status: **REVIEW_REQUIRED**

All TLF artifact identities are `UNKNOWN` because the TLF file has no usable study identity signal. Original tables are rendered; extracted titles are generic `Table`, so regulatory identifiers/cross-references still require review.

## 6. Provenance

Builder provenance contains 2,138 claim records; 516 unsupported spans are explicitly marked for review. Legacy exporter coverage:

- Material paragraph records: 792
- Supported: 741
- Unverified: 51
- Coverage: 93.6%
- Complete: false

Example supported record:

```json
{
  "claim_id": "LEGACY-C00041",
  "claim_text": "6 INVESTIGATORS AND STUDY ADMINISTRATIVE STRUCTURE 10",
  "evidence_ids": ["EV-000798"],
  "source_document": "Oncology study tables..pdf",
  "source_page": 2,
  "source_type": "TLF",
  "fact_status": "ACTUAL",
  "transformation": "COPY_LEGACY",
  "validation_status": "SUPPORTED"
}
```

Unmatched material paragraphs are `UNVERIFIED/REVIEW_REQUIRED`; selecting an evidence object alone is not treated as sentence-level proof.

## 7. Abbreviation QA

- Candidates discovered: 161
- Inserted in Section 4: 100
- Source-only/excluded: 61
- Missing definitions in reconciliation: 67
- Duplicate occurrences consolidated: 109
- Foreign-study evidence excluded: yes
- Unresolved conflicts: `HD-WLE`, `ESGE`, `IMISE`, `SAE`, `PPS`, `HD-WL`
- Final DOCX scan scope: paragraphs, table cells, captions and represented footnotes
- Final-text undefined-candidate sample is retained in the report; review is required.

Conflicting or undefined terms have blank definitions rather than invented expansions.

## 8. Tests

Supported project environments were used:

- `tests_export_bridge.py`: 15 passed
- `tests_csr_intelligence.py`: 18 passed
- `tests_master_prompt.py`: 48 passed
- `tests_regression.py`: 137 passed
- `.venv-312` + `pytest tests_frontmatter.py`: 49 passed

Total: **267 passed, 0 failed, 0 skipped**. The export-bridge suite was run again after the final normalization-log change: 15 passed.

The previously failing `test_synopsis_self_audit_gates_conduct` passes. `tests_frontmatter.py` was run in the intended `.venv-312` environment; no arbitrary package installation was performed.

## 9. Fresh oncology artifacts and visual validation

Inputs:

- Extraction mode: forced fresh extraction (`force=True` for both PDFs)
- Run completion: `2026-10-16T06:49:52.121279+00:00`
- Protocol SHA-256: `4e25d093ca277e29f06574024b8fb6677931a39cd2e3e3a79758a1dea32b6806`
- TLF SHA-256: `c38ac71525454e81ca85abf31dfab4ecf84a9c58f57f3ebd70497cd047e529f8`
- Embedded SAP: Protocol pages 52–65
- Selection model: deterministic
- Prompt version: `CSR_SELECT_V1`

Outputs:

- `oncology_phase3_deterministic/ONCOLOGY_PHASE3_DETERMINISTIC.docx`
- `oncology_phase3_deterministic/ONCOLOGY_PHASE3_DETERMINISTIC.pdf`
- `oncology_phase3_deterministic/phase3_report.json`
- `oncology_phase3_deterministic/VISUAL_REVIEW.md`
- `oncology_phase3_deterministic/visual_review_final/`

The 64-page PDF was visually inspected at the cover, title page, table of contents, abbreviations, efficacy, safety, discussion, Section 14, a multi-page table, and appendices.

Observed defects:

- Cover and synopsis placeholders remain.
- Title page lacks expected study identity/sponsor fields.
- TOC contains broken `Error! Bookmark not defined.` cross-references.
- Section 4 has many blank unresolved definitions.
- Section 11.5 includes background/reference prose that is not result interpretation.
- Section 12 has planned safety framework text but no actual safety tables.
- Source PDF line-break artifacts and repeated AE statements remain.
- Section 14 titles are generic.
- Appendices are an inventory shell; source attachments are not embedded.
- No figure was extracted, so figure/caption placement could not be validated.

No clipping or overlap was observed on inspected pages. Wide tables retained four columns, continuation headers, confidence-interval columns and footnotes.

## 10. Approval blockers

The result remains **REVIEW_REQUIRED** because:

- TLF study identity is unresolved (`NO_IDENTITY_SIGNAL`).
- Claim provenance is incomplete.
- Abbreviation conflicts and undefined terms remain.
- Required cover/title/synopsis fields are incomplete.
- Safety result evidence is missing for populated subdomains.
- Efficacy placement quality requires review.
- Figure validation was impossible because no figures were extracted.
- TOC bookmarks and appendix embedding are incomplete.
- Section 13 contains only the validated population statement. Efficacy and safety conclusions remain unstated rather than inferred.

The deterministic package did not satisfy acceptance criteria, so a GPT-OSS comparison run was not performed. Outputs from deterministic and semantic runs were not mixed.
