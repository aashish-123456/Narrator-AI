# Phase 4 — Evidence recovery and CSR completeness

Run completed `2026-10-16T07:50:22Z`. Deterministic opt-in export only. GPT-OSS selection stayed off.

**Package status: REVIEW_REQUIRED.** The CSR is not approved. Lower defect counts do not clear the remaining blockers.

Phase 3 artifacts were left in `oncology_phase3_deterministic/`. This run wrote `oncology_phase4_deterministic/`.

## 1. Source identity

| Document | Role | SHA-256 | Identity | Evidence |
| --- | --- | --- | --- | --- |
| `Oncology Study protocol..pdf` | Canonical protocol, pages 1–51 | `4e25d093ca277e29f06574024b8fb6677931a39cd2e3e3a79758a1dea32b6806` | Canonical anchor | Label `Trial Code: MED1-202201`. Cover DOI `10.1016/s2468-1253(26)00163-9`. |
| Embedded SAP | Pages 52–65 of the protocol PDF | Same file hash | Inherits the protocol | Logical source `EMBEDDED`. |
| `Oncology study tables..pdf` | Separate TLF, 17 pages | `c38ac71525454e81ca85abf31dfab4ecf84a9c58f57f3ebd70497cd047e529f8` | **MATCH** | Both covers carry the same supplement DOI. Reason `SHARED_SUPPLEMENT_DOI:10.1016/s2468-1253(26)00163-9`. Confidence 0.9. No protocol number in the table body. |

The TLF was not matched on filename or therapeutic area. An explicit foreign study id still overrides a shared DOI (regression test). No manual confirmation was applied.

Package gate: `VALID`, generation allowed. Quarantine list: empty.

Section 14 still marks each of the 13 tables `UNKNOWN` / `NO_IDENTITY_SIGNAL` because the table text itself does not contain `MED1-202201`. They are rendered under the document-level MATCH and flagged for review. They are not counted as silently validated study artifacts. Section 14 overall: **REVIEW_REQUIRED**.

## 2. Claim audit

Builder claims in `claim_audit.json`: 2,266.

| Classification | Count | Resolution |
| --- | ---: | --- |
| SUPPORTED | 1,028 | Retain. Exact source containment and linked evidence. |
| MISSING_PROVENANCE | 463 | Provenance linked from exact containment. Review requirement none. |
| UNVERIFIED | 556 | Blocked from narrative. No sufficient source. |
| PARTIALLY_SUPPORTED | 56 | Review. A number in the claim is absent from the containing source. |
| PLACEHOLDER | 124 | Review. Bracketed placeholder text. |
| TEMPLATE_TEXT | 38 | Retained as template text. Not treated as a clinical claim. |
| Unclassified | 1 | Review. |

Critical review set (unverified + partial + contradicted + foreign): **612**. Contradicted and foreign-source counts are zero. Similarity alone was not accepted as support.

Phase 3 reported 2,138 claims and 516 in one unsupported bucket, plus 51 unverified legacy paragraphs. Those 516 were not equivalent. This audit classifies every builder claim. The CSR stays REVIEW_REQUIRED because 612 claims still need review and 556 unverified study claims were blocked rather than approved.

## 3. Legacy paragraphs

Legacy exporter coverage: 933 material records, 883 supported by containment, 50 unmatched, coverage 0.946.

Reclassification of the 50 unmatched paragraphs:

| Classification | Count |
| --- | ---: |
| UNVERIFIED study text | 39 |
| TEMPLATE_TEXT | 8 |
| PLACEHOLDER | 3 |

Examples that stay in review: the signatory confirmation sentence, and objective bullets whose line breaks do not exactly contain a source record. Template lines such as TOC headings are not counted as unsupported clinical claims. `test_legacy_template_text_cannot_pass_as_supported_study_content` locks that split.

## 4. Safety evidence

Actual safety tables are **absent from the source package**, not missed in extraction.

`Oncology study tables..pdf` has 17 pages, 13 extracted tables, 0 embedded images, and no page text for adverse event, death, laboratory, vital sign, exposure, or SAE.

The protocol contains planned safety definitions. Section 12 renders that planned text where it matches (intensity, causality, SAE definition). Extent of exposure and incidence of adverse events say: “No directly matching source evidence was identified for this section.” No safety results were invented.

Requirement status: **NOT_AVAILABLE / REVIEW_REQUIRED**.

## 5. Abbreviations

Discovered 161. Listed 97. The abbreviation section and the QA report use the same registry from this package.

Six unresolved conflicts, each left blank of a chosen expansion and printed as “Unresolved conflict — review required”:

| Abbreviation | Candidate expansions in source | Classification |
| --- | --- | --- |
| SAE | Severe adverse event; serious adverse event | Genuine unresolved conflict. Clinically different. |
| HD-WLE | high definition white light endoscope; high-definition white light endoscopy | Unresolved wording difference. |
| HD-WL | high-definition white light; high-definition white-light | Unresolved hyphenation. |
| ESGE | European Society for Gastrointestinal Endoscopy; European Society of Gastrointestinal Endoscopy | Unresolved preposition. |
| IMISE | Institute for Medical Informatics, Statistics and Epidemiology; same name with a comma | Unresolved punctuation. |
| PPS | Per Protocol Set; Per-Protocol Set | Unresolved hyphenation. |

63 abbreviations used in the CSR have no expansion in the protocol, SAP, or TLF. Each prints “Not defined in the available sources — review required.” None was filled from general medical knowledge. Review status for every blank: **REVIEW_REQUIRED**.

## 6. Front matter

| Field | Result | Class |
| --- | --- | --- |
| Study title | Verbatim title under the Study Protocol label | Populated from protocol |
| Protocol / trial code | `MED1-202201` | Populated from the labeled trial code |
| Protocol version date | `02 April 2025` from `Version 6.0, 02.04.2025` | Populated from protocol |
| Finished product | CAD EYE | Populated from the labeled trade name |
| Sponsor | Synopsis still `[to be entered]` | **POPULATION_DEFECT**. Protocol §16.10 says the study is financially sponsored by the Department of Internal Medicine I. The sponsor extractor only accepts a `Sponsor:` label, so the sentence was not copied. |
| Investigators | Named list from the protocol | Populated from protocol text |
| Study period | `[to be entered]` | **SOURCE_INFORMATION_MISSING** |
| Publication reference | `[to be entered]` | **SOURCE_INFORMATION_MISSING** |
| Analysed N, first-patient dates | Not written | **SOURCE_INFORMATION_MISSING** |
| Ethics approval dates | `[To be completed…]` | **MANUAL_REQUIRED** |

## 7. Table of contents and bookmarks

Word updated 1 TOC field and all fields. Errors: none.

The PDF has 71 outline entries. Sampled targets:

| Heading | Outline page | Rendered page |
| --- | ---: | --- |
| 1 Title page | 3 | 3 |
| 4 Abbreviations | 9 | 9 |
| 12 Safety evaluation | 55 | 55 |
| 13 Discussion | 61 | 61 |
| 14 Tables, figures and graphs | 62 | 62 |

“Error! Bookmark not defined.” is absent. Printed page numbers match those headings. PDF outline navigation is present. Page-link annotations were not found on pages 1–12; navigation for those entries is the outline plus the printed page numbers.

Fused template headings (`EFFICACYRESULTS`, `INCIDENCE OFADVERSE EVENTS`, `DRUGDOSE`) were left as printed. The hierarchy was not renumbered.

## 8. Figures

| Source | Embedded images | Caption lines | CSR figures |
| --- | ---: | ---: | ---: |
| Protocol, 65 pages | 6 | 0 | 0 |
| TLF, 17 pages | 0 | 0 | 0 |

Protocol images: page 2 logos, page 3 signature scan (no text layer), page 53 SAP signature images. They are not captioned study figures and were not inserted as Section 14 figures. No synthetic figures were created.

## 9. Section 13

Rendered text, page 61:

> The analysed study population is described by the validated disposition and baseline evidence (see Section 10).

No efficacy conclusion and no safety conclusion were written. Safety tables are absent, and the efficacy tables remain per-artifact identity review. The validator status `PASS` applies to that population statement only. The section is not a complete discussion. Package status stays **REVIEW_REQUIRED**.

Heading 13 in `claim_audit.json` also records protocol paragraphs (consent, early termination, SAP classification notes). Those sentences are not the rendered conclusion.

## 10. Tests

| Suite | Result |
| --- | --- |
| `tests_export_bridge.py` | 18 passed |
| `tests_csr_intelligence.py` | 18 passed |
| `tests_master_prompt.py` | 48 passed |
| `tests_regression.py` | 137 passed |
| `tests_frontmatter.py` | 49 passed |

270 passed, 0 failed, 0 skipped. Interpreter: uv CPython 3.12, with front matter on `.venv-312`.

## 11. Regenerated files and visual QA

- DOCX: `oncology_phase4_deterministic/ONCOLOGY_PHASE3_DETERMINISTIC.docx`
- PDF: `oncology_phase4_deterministic/ONCOLOGY_PHASE3_DETERMINISTIC.pdf` (71 pages)
- Claim records: `oncology_phase4_deterministic/claim_audit.json`
- Screenshots: `oncology_phase4_deterministic/visual/`

Visual check of the final PDF:

- Cover shows the protocol title, `MED1-202201`, and `02 April 2025`. No overlap.
- Synopsis title matches the protocol title. Sponsor, publication, and study period remain placeholders.
- Abbreviations show explicit review text for blanks and conflicts.
- Safety page states missing exposure and incidence evidence and shows planned definitions only.
- Discussion is the single population sentence.
- Section 14 renders the source tables, including the centre-level HD-WL / CADe table. Titles remain the generic word “Table”.
- Appendix 16 is the template shell.
- Wide-table columns and footnotes are readable on the inspected page. Line-break hyphenation from the source (`pro- cedure`) is still present.

## 12. Remaining REVIEW_REQUIRED items

The run is blocked from final approval by all of the following:

1. 556 unverified study claims and 56 partially supported claims.
2. 39 unverified legacy study paragraphs.
3. Six abbreviation conflicts, including SAE = severe versus serious, and 63 undefined abbreviations.
4. Actual safety tables are not in the package.
5. Sponsor placeholder despite the Department of Internal Medicine I financing sentence.
6. Study-period, publication, analysed-N, and ethics-date placeholders.
7. Section 14 tables have no embedded study id, so they stay in artifact-level review.
8. No captioned figures.
9. Section 13 has no efficacy or safety conclusion.
10. Appendix 16 is unpopulated template structure.
11. One builder claim has no classification.

Foreign and unknown documents did not enter the CSR. The TLF entered only after the supplement-DOI match and remains under per-table review.
