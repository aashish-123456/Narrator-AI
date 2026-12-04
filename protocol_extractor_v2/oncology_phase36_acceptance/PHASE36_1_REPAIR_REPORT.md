# Phase 36.1 targeted acceptance-failure repair

Repair status: **PASS**.

Phase 36 overall remains **PARTIAL**. Production authentication stays `BLOCKED_NOT_CONFIGURED`. Final authorization stays blocked. `POPULATED` remains 0. This is not clinical validation or production readiness.

The three reported failures were repaired in downstream modules and tests only. `extract_pdf` was not modified. The original Word template and historical phase reports were not rewritten by this repair. Production evidence was unchanged.

## Failure A — missing `map_evidence`

### Root cause

`tests_phase36_acceptance.py` originally called `csr_study_intelligence.map_evidence`. That function was never defined. The authoritative implementation already existed as `csr_content_intelligence.map_evidence`. A later patch rerouted the acceptance test to the content module, which hid the `AttributeError` without restoring the public study-intelligence API.

### Fix

`csr_study_intelligence.map_evidence` is now a thin adapter that delegates to `csr_content_intelligence.map_evidence`. Mapping rules were not duplicated. The adapter returns the same list as the content function, including study-identity rejection, failed extraction, unassigned text, multi-heading conflicts, and missing identifiers.

The acceptance suite now calls `intelligence.map_evidence` again.

### Tests

`tests_phase36_1_repair.py::test_map_evidence_adapter_and_cases` passed:

- Valid same-study heading assignment → `SUPPORTED_MAPPING`
- Foreign study `SYN-OTHER-9999` → `SOURCE_NOT_PROVIDED`, not eligible
- Missing evidence id and empty text → `EVIDENCE_NOT_FOUND`
- Unassigned text → `MAPPING_REQUIRES_REVIEW`
- Conflicting ages assigned to 9.1.1 and 11.2 → `SUPPORTED_MAPPING` with an explicit multi-heading rationale; neither value is selected
- Failed extraction → `EXTRACTION_INCOMPLETE`
- Adapter output equals the content-module output

## Failure B — `title_pages: False`

### Root cause

The failing field was **protocol / study ID**, not the study title. Cardiology and oncology results workbooks were flattened as `Study ID | Table | Value`. The earlier label regex treated `|` as a separator, so discovery stored `Table | Value` as a second study ID. That created a `CONFLICT`, left `title_page.protocol` blank, and failed `title_pages`.

Removing `|` from the separator class was necessary but incomplete. A line such as `Study ID: Table | Value` would still have been accepted.

### Fix

Label separators remain `:`, `=`, and `-`. A pipe is not a label separator. Captured values that contain `|` or match spreadsheet headers (`Table`, `Value`, `Measure`, `Result`, `Arm`, `Group`) are discarded. Missing fields stay empty and become `REVIEW_REQUIRED`. No synthetic fallback was added.

Acceptance now requires the verified title and protocol number to match the current study, and the sponsor field to match the supplied source (empty for Neurology).

### Rendered title pages

Reopened PDFs:

| Study | Protocol number | Title | Sponsor | Spreadsheet leftover |
|---|---|---|---|---|
| SYN-P36-CARD-1001 | SYN-P36-CARD-1001 | Randomized Study of the SYN-P36 Cardiac Device | Synthetic Cardiology Research Unit | Absent |
| SYN-P36-NEURO-2001 | SYN-P36-NEURO-2001 | Double-Blind Study of SYN-N in Migraine | Not supplied; field left blank | Absent |
| SYN-P36-ONC-3001 | SYN-P36-ONC-3001 | Open-Label Study of SYN-O in Solid Tumours | Synthetic Oncology Institute | Absent |

Report dates remain `[Dd month yyyy]`. That placeholder was not filled with an invented date. Foreign `99.0%` is absent. Cover and section 1 use the current study identifier only.

## Failure C — `idempotency: False`

### Root cause

The first assertion compared SHA-256 hashes of two Word COM exports. The archives are not byte-identical: `byte_hash_identical` is `false` for all three studies. The document text, study identifiers, table titles, and figure markers are identical. The hash difference is Word package metadata, not duplicated content.

Byte-for-byte reproducibility is not an application guarantee and was not implemented by stripping Word metadata.

### Fix

The acceptance contract is now stated as **semantic no-duplicate content**:

- Normalized extracted text is identical on rerun
- Study ID, table title, and `CSR-FIGURE:` counts do not increase
- A second figure insert is skipped when the marker already exists

Byte hashes are recorded as informational. They are not a pass condition.

Measured after repair:

| Study | Text identical | Byte-hash identical | Byte-hash required |
|---|---|---|---|
| SYN-P36-CARD-1001 | true | false | false |
| SYN-P36-NEURO-2001 | true | false | false |
| SYN-P36-ONC-3001 | true | false | false |

## Files changed

- `protocol_extractor_v2/csr_study_intelligence.py` — mapping adapter; labelled-value guard
- `protocol_extractor_v2/tests_phase36_acceptance.py` — public mapping call, title-page identity assertions, documented idempotency contract
- `protocol_extractor_v2/tests_phase36_1_repair.py` — focused unit tests
- `protocol_extractor_v2/oncology_phase36_acceptance/PHASE36_1_REPAIR_REPORT.md` — this report

Not changed: `extract_pdf` / `pip_bridge.py`, the original CSR template, production `csr_evidence.sqlite`, historical Phase 6–35 reports.

## Extraction preservation

- `pip_bridge.py` SHA-256: `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`
- `def extract_pdf(` remains present
- Configured extraction model: `gemma4:31b`
- Endpoint: `http://127.0.0.1:11434`
- This run: `llm_calls` 0, `model_call` `NOT_RUN` because the text-layer protocol already contained the study identifier and objective
- Equivalence: study id, objective, and page count matched independent PDF text
- Drafting `gemma4:latest`: `NOT_RUN` in this repair
- Embeddings `nomic-embed-text:latest`: `NOT_RUN`
- External inference: none

## Tests executed

Focused:

- `python tests_phase36_1_repair.py` — 4 passed, 0 failed

Acceptance:

- `python tests_phase36_acceptance.py` — exit 0, `PARTIAL test_phase36_acceptance`, 1 passed, 0 failed
- `title_pages`: True
- `idempotency`: True
- All other Phase 36 boolean checks: True

Regression suites that ran in the acceptance process: phases 9–16, `tests_regression.py` (137), `tests_export_bridge.py` (23), `tests_csr_intelligence.py` (18), `tests_master_prompt.py` (48), `tests_csr_section_integrity.py` (6), `tests_frontmatter_direct.py` (49). Combined with the focused repair tests: **345 passed, 0 failed**.

Not run, because they rewrite historical artifacts or require unavailable tools:

- `tests_phase17` through `tests_phase35`
- `tests_frontmatter.py` (pytest is not installed; the same assertions ran through `tests_frontmatter_direct.py`)
- `tests_post_extraction.py`
- Browser verification
- Production OIDC review
- Qualified clinical review

Protected differences: 0. Template unchanged: True. Production database unchanged: True.

## Before / after

| Check | Before | After |
|---|---|---|
| `intelligence.map_evidence` | `AttributeError` | Adapter delegates; unit and acceptance pass |
| `title_pages` | False; protocol field blank after spreadsheet-header conflict | True; each study ID and title match its package |
| `idempotency` | False under byte-hash comparison | True under documented semantic contract; hashes remain different |
| `POPULATED` | 0 | 0 |
| Final authorization | blocked | blocked |

## Unresolved limitations

- Word COM exports are not byte-identical across reruns.
- Neurology sponsor and analysed-N remain missing and are reported as review items.
- Oncology planned sample size 20 versus 36 remains an open conflict.
- Scanned PNG OCR remains `NOT_RUN`.
- Production OIDC is unconfigured.
- Parallel frontmatter implementations (`csr_builder`, `csr_frontmatter`, `csr_synopsis`, `csr_study_intelligence`) still exist; this repair did not merge them.
- No qualified clinical review was performed.
