# Phase 5 — Critical evidence resolution

Run remains **REVIEW_REQUIRED**. GPT-OSS stayed off. Phase 4 files were left in `oncology_phase4_deterministic/`. This run is in `oncology_phase5_deterministic/`.

Baseline hashes, flags and the Phase 4 counts are in `oncology_phase5_baseline/BASELINE.json`.

Protocol SHA-256 `4e25d093ca277e29f06574024b8fb6677931a39cd2e3e3a79758a1dea32b6806`. Tables SHA-256 `c38ac71525454e81ca85abf31dfab4ecf84a9c58f57f3ebd70497cd047e529f8`. Canonical study `MED1-202201`. Template `Clinical_Study_Report_template_Version 2.0`. Selection prompt `CSR_SELECT_V1`. Model `deterministic`. Flags: population map on, LLM off, sections 11–14.

## 1. Claim dispositions

2,249 builder claims. Critical review set: **80** (24 unverified + 56 partial). Phase 4 critical set was 612.

| Disposition | Count | Why |
| --- | ---: | --- |
| ACCEPT_AS_SUPPORTED | 1,489 | 1,026 already linked copies, plus 463 exact copies whose provenance link was missing and has now been recorded. |
| ACCEPT_WITH_CORRECTION | 4 | A protocol sentence was glued to a heading. The sentence matches the source; the heading tail is not part of the claim. |
| REMOVE_UNSUPPORTED_TEXT | 501 | Running headers, signature lines, evidence ids and other non-clinical fragments. Removed from the critical clinical set. |
| RETAIN_AS_MANUAL_REQUIRED | 136 | Bracketed placeholders. |
| RETAIN_AS_REVIEW_REQUIRED | 80 | 56 claims whose numbers are not all in the containing source, and 24 short fragments that are not safe to auto-match (`Treatment: 1 day`, `Prohibited concomitant medication`, `missed evaluations`, `Outcome measures`, and similar). |
| Template text | 38 | Template instructions, not clinical claims. |

No contradicted or foreign-source claims. A similar sentence was not treated as support. Records are in `claim_audit.json`.

## 2. Sponsor

Protocol page 47, §16.10: “The study is financially sponsored by the Department of Internal Medicine I.”

No `Legal sponsor`, `Name of sponsor`, or `Sponsor name` label was found. Page 35 uses “the sponsor” only for reporting obligations and does not name an organisation.

Decision: the department is a **financing unit**, not the legal sponsor. The synopsis no longer says `[to be entered]`. It states that the legal sponsor is not identified and quotes the financing sentence. The title-page sponsor name was not filled with the department.

Status: **REVIEW_REQUIRED**.

## 3. Per-table validation

Parent document identity is MATCH via DOI `10.1016/s2468-1253(26)00163-9`. None of the tables repeats `MED1-202201`. That absence is recorded on every row as `TABLE_STUDY_ID_ABSENT`. No table contains a contradictory study id.

| Artifact | Pages | Domain | Decision | Clinical claims |
| --- | --- | --- | --- | --- |
| Supplementary table 1, endoscopist characteristics | 2 | Operator characteristics | Document provenance | Yes, this domain only |
| Supplementary table 2, ADR by centre | 3 | Efficacy | Document provenance | Yes |
| Supplementary table 3, SSL detection by centre | 4 | Efficacy | Document provenance | Yes |
| Supplementary table 4, ADR by endoscopist | 5–6 | Efficacy | Document provenance | Yes |
| Supplementary table 5, SSL detection by endoscopist | 7–8 | Efficacy | Document provenance | Yes |
| Supplementary table 6a, sensitivity analysis | 9 | Efficacy | Document provenance | Yes |
| Supplementary table 7, ADR by genotype | 10 | Efficacy | Document provenance | Yes |
| Supplementary table 8, SSL detection by genotype | 11 | Efficacy | Document provenance | Yes |
| Supplementary table 9, colorectal cancer cases | 12 | Efficacy | Document provenance | Yes |
| Supplementary table 10, procedure characteristics | 13 | Procedure | Document provenance | Yes, procedure only |
| Supplementary table 11, detection by propofol use | 14 | Efficacy | Document provenance | Yes |
| Supplementary table 12, histology | 15 | Efficacy | Document provenance | Yes |
| CADLY2 investigator list | 16–17 | Administrative | Not a result table | No |

The Word export still contains 13 extracted grids because continuation pages and the investigator list are separate layout objects. They are the same 12 supplementary tables plus the investigator list, not 13 independent studies. No safety-result table is in the set. These tables do not support safety claims.

## 4. Safety inventory

Searched the protocol, the embedded SAP, and the tables PDF, including extracted tables, captions and narrative.

| Category | Outcome |
| --- | --- |
| Exposure | Absent. Section 12.1 says no matching source evidence. |
| Adverse events | Planned definitions only. No incidence table. |
| Serious adverse events | Planned definition only. No SAE counts. |
| Deaths | No death counts. |
| Laboratory results | No result table. |
| Vital signs | No result table. |
| Other safety evaluations | No result table. |

This is absence from the package, not a missed extraction. The tables file has 17 pages, 0 images, and no adverse-event, death, laboratory, vital-sign, exposure, or SAE result table. The missing source category is the actual safety TLF (exposure, AE, SAE, deaths, laboratories, vital signs). No zero-event or “no deaths” statement was written.

## 5. Abbreviations

Same registry as the exported abbreviation section.

| Abbreviation | Resolution |
| --- | --- |
| HD-WL | One meaning. Hyphenation only: high-definition white light. |
| ESGE | One meaning. “for” versus “of” in European Society of/for Gastrointestinal Endoscopy. |
| IMISE | One meaning. Comma only. |
| PPS | One meaning. Hyphenation only: Per-Protocol Set. |
| HD-WLE | Unresolved. Source expansions are “high-definition white light endoscopy” and “high definition white light endoscope”. The device and the procedure were not merged. |
| SAE | Unresolved. Source expansions are “serious adverse event” and “Severe adverse event” (evidence EV-000373 and EV-000385). No global replacement. |

64 abbreviations still have no source expansion. Each prints “Not defined in the available sources — review required.” No definition was invented.

## 6. Section 13

Page 61 contains two statements:

- “Observed disposition or baseline results are available for review. This statement does not estimate the analysed population.”
- “[REVIEW REQUIRED] Actual safety results are not in the identity-validated package. Planned protocol definitions are not results.”

No efficacy-success sentence and no safety-demonstrated sentence. Validator status: **REVIEW_REQUIRED**.

## 7. Remaining placeholders

| Field | Status | Search |
| --- | --- | --- |
| Study title, trial code, version date, product | Populated from labeled protocol text | Cover and trade name |
| Legal sponsor | REVIEW_REQUIRED | Full protocol. Financing unit only. |
| Investigators | Populated from the protocol name list | Synopsis / investigator section |
| Study period | SOURCE_INFORMATION_MISSING | Conduct dates are not a protocol planning field |
| Publication reference | SOURCE_INFORMATION_MISSING | Not a labeled CSR publication field |
| Ethics approval dates | MANUAL_REQUIRED | Not in the text layer |
| Analysed N | SOURCE_INFORMATION_MISSING | Not invented from table denominators |
| 136 bracketed claim placeholders | RETAIN_AS_MANUAL_REQUIRED | Left in review |

## 8. Tests

| Suite | Result |
| --- | --- |
| `tests_export_bridge.py` | 22 passed |
| `tests_csr_intelligence.py` | 18 passed |
| `tests_master_prompt.py` | 48 passed |
| `tests_regression.py` | 137 passed |
| `tests_frontmatter.py` | 49 passed |

274 passed, 0 failed.

## 9. Rendered CSR

- DOCX and PDF: `oncology_phase5_deterministic/ONCOLOGY_PHASE3_DETERMINISTIC.docx` and `.pdf`
- 71 pages, 71 PDF outline entries, no “Error! Bookmark not defined.”
- Cover still shows the protocol title, `MED1-202201`, and `02 April 2025`.
- Synopsis sponsor cell is the financing-unit review statement.
- Abbreviation pages show resolved expansions for ESGE, HD-WL, IMISE and PPS, and explicit conflict text for HD-WLE and SAE.
- Safety pages still state that exposure and incidence evidence were not found.
- Discussion is the baseline-availability sentence plus the safety gap.
- Section 14 still shows the source efficacy grids.

## 10. Remaining blockers

The CSR is not approved.

1. 24 short study fragments and 56 partially supported claims.
2. 136 manual placeholders.
3. Legal sponsor is unidentified.
4. SAE and HD-WLE stay unresolved.
5. 64 abbreviations have no source definition.
6. Actual safety results are not in the package.
7. Table study ids are absent even though document provenance is recorded.
8. Section 13 cannot support an efficacy or safety conclusion.
9. Study period, ethics dates, publication reference and analysed N are unresolved.
