# Phase 36.10 report

**PARTIAL.** The synthetic evidence-to-renderer path passed. ELCA-1016 was not generated. Fourteen of 19 checklist rows passed. That is not rounded to 80%.

## Root cause of the Phase 36.9 shell

`fill_template` in `csr_export.py` copies the Word template and inserts text only when the caller supplies section objects. The first Phase 36.9 call passed `page=None` and `tlf_items=[]`. `package_docs` ran the identity gate and did not carry section text. Word then wrote a 28-page copy of the template. The study identifier and the table value were still in the fixture PDFs; they were never handed to an insert function.

The existing insert points are `objectives` under the Study Objectives heading (`_sap_html`) and TLF items under §11.5 plus the §14 display set (`_tlf_html`). This phase uses those functions. It does not add a second renderer.

## Data flow

Source PDF text layer
→ `csr_section_package.collect_evidence`
→ `csr_evidence_coverage.classify_section`
→ section package with a content version
→ `render_inputs` (`CSRItem` objectives, one TLF item, a §11.5 bundle whose validation status is `DRAFT`)
→ `csr_export.fill_template`
→ DOCX and PDF
→ text inspection.

A section is inserted only when its coverage stage is `AWAITING_REVIEWER`. Conflict rows and the missing exposure section stay in the package and are omitted from the inserted text.

## Changed files

| File | Purpose |
|---|---|
| `csr_section_package.py` | Section contract, evidence selection, render inputs, completeness decision |
| `tests_phase36_10_content.py` | Focused contract and artifact tests |
| `phase36_10_acceptance/_render.py` | Two disposable Word renders |
| `csr_page_extraction.py` | Page-level OCR overlay for Phase 36.11 |
| `tests_phase36_11_ocr.py` | OCR, coverage, crash, and synthetic regression tests |

`pip_bridge.py` and the original CSR template were not edited.

## Fixture

| Item | Value |
|---|---|
| Study | `SYN-P369-8801` |
| Statement | `A study of the synthetic device. Endpoint: synthetic response.` |
| Table | `Arm A` / `1/10 (10.0%)`, source line in `synthetic_tlf.pdf` |
| Conflict | `Mean age was 64 years.` and `Mean age was 70 years.` on heading 11.2 |
| Missing | Heading 12.1 has no evidence |
| Foreign | `EV-FOREIGN`, study `A-101-WART-303` |
| Content version | `3e9bbf3faedff687f3cd91f891f5ab7f280083e2d8978bd630fb5dce8f581a33` |

## Expected versus observed

Both `SYN-P3610_a` and `SYN-P3610_b` are 28-page PDFs. The DOCX XML and the PDF text contain the study identifier, the statement, and `1/10 (10.0%)`.

Observed placement:

- Heading 8, Study Objectives: `Draft, not approved.`, `Protocol Number: SYN-P369-8801`, and the statement.
- Heading 11.5, Efficacy Results: one Word table, `Table 14.1 Synthetic counts`, cells `A` and `1/10 (10.0%)`, footnote `Draft, not approved. Source: synthetic_tlf.pdf.`
- Heading 14: the same table once, tagged `Home subsection: §11.5 Efficacy Results`.

The value count is 2 in each PDF. The second render did not add a third copy. The §14 copy is the existing display-set mirror.

`A-101-WART-303`, `ELCA-1016`, and `Mean age` are absent. No `<p ` markup is in the PDF text. Heading 12.1 says `No directly matching source evidence was identified for this section.` It does not say that zero events occurred. Heading 12.7 keeps the existing unavailable-results sentence. `POPULATED` is false.

Document decision: `BLOCKED`, because 11.2 is `INSUFFICIENT_OR_CONTRADICTORY` and 12.1 is `EVIDENCE_NOT_FOUND`. Sections 8 and 11.5 are `AWAITING_REVIEWER`. `content_complete` is false. A text sample without the study identifier and table value is classified `SHELL`.

## Traceability

| Claim | Evidence | Source | Page |
|---|---|---|---|
| Protocol number and statement | `EV-PROTOCOL-ID`, `EV-PROTOCOL-STATEMENT` | `synthetic_protocol.pdf` | 1 |
| Table | `EV-TLF-TABLE` | `synthetic_tlf.pdf` | 1 |
| Ages 64 and 70 | `EV-AGE-64`, `EV-AGE-70` | `synthetic_protocol.pdf` | 1 |
| Foreign protocol | `EV-FOREIGN` | `foreign_sap.pdf` | 1 |

The age rows and the foreign row are in `generation.json`. They are not in the inserted draft.

## Tests

| Command | Exit | Passed | Failed |
|---|---|---|---|
| `python tests_phase36_10_content.py` | 0 | 8 | 0 |
| `python tests_phase36_9_security.py` | 0 | 4 | 0 |
| `python tests_phase36_5_review.py` | 0 | 4 | 0 |
| `python phase36_10_acceptance/_render.py` | 0 | two renders | 0 |

Skipped: `tests_regression.py`, because an export-bridge test has written the production evidence database before. Historical phase acceptance suites were not rerun because they overwrite saved artifacts.

## Protected hashes

| File | SHA-256 | Result |
|---|---|---|
| `pip_bridge.py` | `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec` | unchanged |
| CSR template | `c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77` | unchanged after both renders |

## Requirements

| Requirement | Status | Evidence |
|---|---|---|
| Evidence reaches the intended section | PASS | Statement under heading 8 |
| Study identifier location | PASS | Same heading, both PDF and DOCX |
| Table value in the table | PASS | §11.5 grid and §14 mirror |
| Traceability | PASS | Evidence ids in `generation.json` |
| Foreign study excluded | PASS | Absent from both artifacts; mixed package cannot generate |
| Missing evidence stays missing | PASS | 12.1 has the no-source sentence |
| Conflict stays unresolved | PASS | 11.2 stage `INSUFFICIENT_OR_CONTRADICTORY`; ages absent |
| Incomplete extraction blocks completion | PASS | `EXTRACTION_FAILED` decision test |
| Template shell classification | PASS | Text without the fixture values is `SHELL` |
| Repeat render does not duplicate | PASS | Table count 2 and 2 |
| DOCX and PDF content | PASS | XML and PDF inspection |
| `POPULATED` stays closed | PASS | Decision and security tests |
| Protected hashes | PASS | Both hashes match |
| Security and review guards | PASS | 4 and 4 |
| ELCA-1016 CSR | BLOCKED | No same-study SAP/TLF; extraction incomplete |
| OIDC operational | BLOCKED | `BLOCKED_NOT_CONFIGURED` |
| Clinical review | NOT_VERIFIED | No authorized reviewer |
| Same-study ELCA SAP and TLF | BLOCKED | Uploaded SAP and TLF are foreign |
| 60-page vision rerun | NOT_RUN | Prohibited on this CPU |

14 passed, 3 blocked, 1 not verified, 1 not run.

## Remaining blockers

- ELCA-1016 extraction is still partial. Page 3 is handled in Phase 36.11 and is not a completed protocol.
- No same-study SAP or TLF is available, so ELCA generation stays blocked.
- OIDC is `BLOCKED_NOT_CONFIGURED`. No secrets file was created.
- Clinical review is `NOT_VERIFIED`.
- The host has Intel Iris Xe graphics and cannot hold `gemma4:31b`. The vision job was not started.
- `POPULATED` remains false. A rendered draft is not an accepted CSR.
