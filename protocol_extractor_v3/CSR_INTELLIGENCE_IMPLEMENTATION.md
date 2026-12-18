# CSR intelligence implementation

This pass extends the existing extractor. It does not replace Gemma extraction, the study-package gate, the fixed CSR template, or `csr_export`.

GPT-OSS selection stays off unless a caller passes `use_llm=True`. The default pass does not call a model.

## 1. Architecture already in the repository

| Layer | Module | What it already did |
| --- | --- | --- |
| Extraction | `pip_bridge.py` | Gemma vision/text extraction. Unchanged. |
| Reasoning client | `csr_reasoning.py` | Isolated Ollama client for `gpt-oss:20b`. Flag `CSR_REASONING_ENABLED`. |
| Identity gate | `study_package_gate.py` | Protocol identity, embedded SAP, foreign quarantine. |
| Evidence registry | `evidence_registry.py` | In-memory `EvidenceItem` / `EvidenceRegistry`. Tables keep `table_data`. |
| Contracts | `csr_content_contracts.py` | Semantic heading families. Heading text, not the printed number, picks the family. |
| Retrieval and map | `csr_population_map.py` | Deterministic retrieval plus optional GPT-OSS. |
| Builder flag | `csr_population_adapter.py` | `USE_GPT_CSR_POPULATION_MAP` is `False`. |
| Assembly | `csr_section_builder.py`, `csr_export.py` | Deterministic section build and Word render. Unchanged. |
| Abbreviations in §4 | `csr_assembly.py` | Document-text abbreviation scan used by the current Word path. |

## 2. Modules reused and files touched

Reused without a behavior change to extraction or Word rendering:

- `evidence_registry.EvidenceItem`
- `csr_content_contracts.build_content_contract`
- `csr_population_map._retrieve`, `_deterministic_decision`, `_validate`
- `csr_assembly` abbreviation detectors
- `study_package_gate` (still the identity gate; this pass does not bypass it)

Edited:

- `csr_reasoning.py` — added `select_evidence` and `reconcile_abbreviations`. Existing populate prompts are unchanged. Prompt versions `CSR_SELECT_V1` and `CSR_ABBREVIATION_V1` were added.

Added:

- `evidence_store.py` — SQLite persistence and cache keys
- `csr_template_intelligence.py` — template tree and expected-content contracts
- `abbreviation_engine.py` — discovery, reconciliation, CSR list, QA
- `csr_selection.py` — selection schema and population-map row
- `csr_generation_validation.py` — pre-generation and post-render checks
- `csr_intelligence.py` — `run_intelligence_pass`
- `tests_csr_intelligence.py`
- `CSR_INTELLIGENCE_REVIEW_SAMPLE.docx` — structural review sample, not the regulatory template

## 3. Evidence registry persistence

`EvidenceStore` writes one row per evidence item. `full_text` is the search text. `structured_content` keeps the table grid or figure reference as JSON. A second copy of the same text is stored and marked `DUPLICATE_CONTENT`; it is not deleted.

Cache key inputs: package id, document hashes, template version, extraction schema version (`registry2_gridcontent`), prompt version, configuration fingerprint. Changing an amendment's text changes the document hash and therefore the cache key.

SQLite is the local implementation. The public methods are `save_registry`, `load_items`, `remember`, and `recall`. There is no PostgreSQL adapter and no vector index.

## 4. Template contract example

The stable id is the title path. The printed number is display only.

Two headings numbered `9.1` produce different contracts:

| Heading | Stable id differs | Sources | Fact status |
| --- | --- | --- | --- |
| Overall Study Design and Plan | yes | Protocol, SAP | Planned |
| Clinical Laboratory Evaluation | yes | Includes TLF | Actual results |

A custom heading such as `4.2 Device calibration procedure` gets its own id. It is not forced onto the design contract.

Contract fields include purpose, expected questions, content types, source priority, excluded concepts from the domain signature, missing-evidence behavior `NOT_AVAILABLE`, `contract_version=expected-contract-1`, and `human_review_required` when the heading is mixed or weakly classified.

Contract text is produced by the existing semantic family engine. `refine_contracts_with_model` does not overwrite a contract. That avoids an unvalidated model rewrite while the population flag is off.

## 5. Abbreviation registry

Candidates are read from evidence text, captions, footnotes, and table headers. Patterns reused from the current §4 scanner cover `expansion (ABBR)`, `ABBR (expansion)`, `ABBR: expansion`, and `ABBR = expansion`. A product-shaped token with no source expansion is `NOT_AN_ABBREVIATION`.

Worked reconciliation on one synthetic package:

| Abbreviation | Sources | Result |
| --- | --- | --- |
| RCT | Protocol parenthetical and SAP `RCT = randomized controlled trial` | One entry: `randomized controlled trial`. Both evidence ids kept. |
| AE | Protocol `adverse event`; TLF `analytic estimate` | `CONFLICT` / `UNRESOLVED`. Expansion left blank. |
| ADR | TLF header `ADR (adenoma detection rate)` | Defined from that header. |
| ALT | Used, never defined | Listed for review with no invented expansion. |
| MED1 | Device code, no expansion | Not expanded. |
| HIV | Foreign study id | Excluded. |
| RCT when the CSR text does not use it | Source only | Excluded from the CSR list. |

GPT-OSS comparison runs only when `use_llm=True` and the reasoning client is available. An expansion that is not in the candidate set is rejected.

## 6. Selection schema

System prompt version: `CSR_SELECT_V1` in `csr_selection.py`.

The model must return `target_heading_id`, selected narrative/table/figure/supporting ids, rejected evidence with a relationship, missing content, conflicts, confidence, and review flag.

Allowed relationships: `DIRECT`, `STRONGLY_RELATED`, `CONTEXTUAL`, `UNRELATED`, `CONTRADICTORY`, `WRONG_SECTION`, `WRONG_SUBDOMAIN`, `WRONG_FACT_STATUS`, `FOREIGN_STUDY`, `INSUFFICIENT_EVIDENCE`.

`validate_selection` drops any id outside the candidate set. An empty selection cannot keep a populate action; it becomes `NOT_AVAILABLE`.

Default `run_intelligence_pass(..., use_llm=False)` does not call the model. The authoritative ids are the existing deterministic retrieval decision, still marked for review.

## 7. Population map example

Package `STUDY-1`, heading `8` Study Objectives, prompt `CSR_SELECT_V1`:

- Selected evidence: `EV-000200` (Protocol: "The primary objective is to estimate the detection rate.")
- `narrative_generation_status`: `NOT_GENERATED`
- `claims`: `[]`
- `model_version`: `deterministic`
- `review_status`: `REVIEW_REQUIRED`

Heading `11.2` can select the demographics table even when its source heading is `Appendix outputs`. A table titled "Subject characteristics" whose body is an adverse-event count is rejected as the wrong subdomain.

A planned heading whose contract does not allow TLF, populated only with a result table, is `PLANNED_FACT_REPLACED` and blocks final. Section `9.7.1` with an actual TLF result is `RESULT_IN_METHODS` and blocks final.

## 8. Before and after

Narrative, heading 8:

- Before: the objective sentence is only an evidence row.
- After: the population record points at `EV-000200`. No new sentence is written, because narrative synthesis is not enabled.

Table, heading 11.2:

- Before: grid `Age | Sex` / `64 | Male 18` lives on the TLF item, including under a source heading that does not say "demographics".
- After: retrieval returns that item. The adverse-event table with a similar title is not selected. The stored grid still has both columns and both cells.

Abbreviations:

- Before: duplicate RCT definitions, two AE meanings, a foreign HIV definition, an undefined ALT, and code MED1.
- After: one RCT row with provenance, AE flagged unresolved, HIV absent, ALT missing a definition, MED1 not expanded.

## 9. Tests actually run

`tests_csr_intelligence.py`: 18 passed, 0 failed.

`tests_regression.py`: 137 passed, 0 failed.

`tests_master_prompt.py`: 47 passed, 1 failed. The failure is `test_synopsis_self_audit_gates_conduct`. `csr_synopsis.self_audit` flags empty methodology fields, so a synopsis that only fills the objective and leaves analysed-N for manual entry is not an empty issue list. This file was not part of the intelligence change.

Also passed: `tests_criteria_atomicity.py`, `tests_csr_section_integrity.py`, `tests_medical_officer.py`, `tests_sections_56.py`, and the script-style suites `tests_csr_llm_json.py`, `tests_population_prompts.py`, `tests_sections_llm_population.py`, `tests_subsection_tlf_coverage.py`, `tests_tlf_placement_gate.py`, `tests_tlf_render_v4.py`.

`tests_frontmatter.py` did not run: `pytest` is not installed for this interpreter.

## 10. Rendered artifact

`CSR_INTELLIGENCE_REVIEW_SAMPLE.docx` was opened back through python-docx.

Checked:

- Heading text for objectives is present.
- The results table still has header `n (%)` and cell `10 (50%)`.
- The footnote paragraph is still attached after the table.
- The abbreviation table contains `RCT` = `randomized controlled trial` with evidence id `EV-000300` in the registry row that produced it.

This is not the regulatory CSR template and it is not a PDF. No PDF converter was run, so page clipping, blank pages, and print layout were not inspected.

## 11. What is still human review

- Every deterministic population decision is `REVIEW_REQUIRED`.
- Unresolved abbreviation conflicts.
- Abbreviations used in the CSR with no source expansion.
- Headings whose contract confidence is low or whose fact status is mixed.
- Contradictory evidence. The selector is required to flag it rather than pick a convenient value.
- A package the identity gate marks `INVALID` cannot be marked final.

## 12. Not production-ready

The regulatory Word file is still built by the existing exporters. This pass does not yet feed `run_intelligence_pass` into that export. Claim-level provenance is empty because narrative synthesis is off. There is no PostgreSQL deployment and no rendered PDF check. Do not treat a generated CSR as final from this layer alone.
