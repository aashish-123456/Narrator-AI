# Phase 6 — Critical Evidence Closure and CSR Finalization Readiness

## Final status

**REVIEW_REQUIRED.** The document is not final. GPT-OSS 20B and Qwen remained disabled.

Phase 4 and Phase 5 directories were not changed. Phase 6 output is isolated in
`oncology_phase6_deterministic/`.

## Reproducible baseline

- Canonical study: `MED1-202201`
- Protocol SHA-256: `4e25d093ca277e29f06574024b8fb6677931a39cd2e3e3a79758a1dea32b6806`
- Tables SHA-256: `c38ac71525454e81ca85abf31dfab4ecf84a9c58f57f3ebd70497cd047e529f8`
- Template: `Clinical_Study_Report_template_Version 2.0`
- Prompt: `CSR_SELECT_V1`
- Population engine: deterministic
- Flags: population map on, LLM off, Sections 11–14 enabled
- Pre-change tests: 274 passed, 0 failed
- The final repeat export used the compatible extraction cache only after a forced Phase 6 extraction
  of these exact hashes.

## Claim closure

All 80 Phase 5 critical claims have records in `claim_resolution_ledger.json`, including complete
before text, blank after text, target heading, page-level source searches, registry candidates,
numeric tokens, units, denominators, timepoints, qualifiers, populations, decision and reason.

The 56 claims previously described as numerical are not numerical clinical results:

- 22 copies of the supplement publication citation; its numeric tokens are a year, date and DOI.
- 14 truncated SAP introductory paragraphs repeated under unrelated headings.
- 9 SAP table-of-contents fragments whose numbers are page numbers.
- 11 protocol table-of-contents/schedule fragments whose numbers are page or visit labels.

The other 24 are headings, table labels, schedule labels or extraction fragments. Examples are
`Treatment: 1 day`, `Screening / Randomization`, `missed evaluations` and `Outcome measures`.

Disposition for all 80: `REMOVE_UNSUPPORTED_TEXT`. They are retained in the ledger, but not treated
as factual clinical claims or expanded into prose. Human review is not mandatory for their removal.

Final builder audit:

| Classification | Count |
| --- | ---: |
| SUPPORTED | 1,036 |
| MISSING_PROVENANCE linked to exact source | 463 |
| NON_MATERIAL | 499 |
| TEMPLATE_TEXT | 38 |
| PLACEHOLDER | 124 |
| Critical clinical claims | 0 |

The 124 placeholders remain review items. The legacy exporter still has 40 unverified material
paragraphs, 4 placeholders and 8 template paragraphs. Test success does not clear those legacy
records.

## Provenance

`claim_provenance_audit.json` records the final audit, unsupported IDs, legacy coverage, Evidence
Registry path and package cache key. `population_map.json` contains the current deterministic
heading decisions. Document identity and artifact identity remain separate.

## Artifact identity and table completeness

The tables document remains MATCH through the shared supplement DOI. No table is represented as
containing `MED1-202201`; each artifact retains `TABLE_STUDY_ID_ABSENT`.

Phase 6 reproduced an artifact-discovery defect:

- Source supplementary tables 3, 4 and 5 exist on PDF pages 4–8.
- The standard extracted set omits those pages.
- A controlled recovery using the existing Gemma table path produced duplicate endoscopist rows
  during visual validation.
- The reconstructed tables were therefore quarantined and removed from the final CSR.

The final CSR contains the unchanged 13 Phase 5 extracted grids. It does not contain the faulty
reconstruction. Missing tables S3, S4 and S5 remain explicit blockers. Details are in
`artifact_identity_register.json`.

## Safety evidence

`safety_evidence_gap_register.json` records the search scope, hashes, derivative leads and one gap
per required category:

- Exposure
- Adverse events
- Serious adverse events
- Deaths
- Laboratory results
- Vital signs

The supplied source package contains no observed result artifact for any category. Protocol/SAP
definitions are planned material only. Prior generated JSON/Markdown files were inspected only as
leads and were not accepted as source evidence. The exact missing artifacts are actual safety TLFs
or listings for those six categories.

## Abbreviations

`abbreviation_conflict_register.json` contains occurrence-level source page, context, candidate
expansion and evidence ID where available.

- SAE remains context-dependent: the package contains both `serious adverse event` and
  `Severe adverse event`.
- HD-WLE remains context-dependent: `endoscopy` denotes the procedure and `endoscope` the device.
- No global replacement was made.
- 63 abbreviations remain undefined in the available sources and are explicitly marked for review.

## Sponsor identity

`sponsor_identity_review.json` records Protocol page 47:

> The study is financially sponsored by the Department of Internal Medicine I.

No explicit legal-sponsor designation was found. The financing department is not promoted to legal
sponsor. The synopsis retains the distinction and requests manual confirmation.

## Section 13

Section 13 contains only:

- an explicit statement that observed disposition/baseline material is available for review and
  does not estimate the analysed population; and
- an explicit limitation that actual safety results are absent and planned definitions are not
  results.

It does not claim study success, efficacy benefit, analysed N, absence of harm or demonstrated
safety. Status: `REVIEW_REQUIRED`.

## Final rendering and validation

- DOCX: `ONCOLOGY_PHASE3_DETERMINISTIC.docx`
- PDF: `ONCOLOGY_PHASE3_DETERMINISTIC.pdf`
- 71 PDF pages
- 71 PDF outline entries
- TOC field updated, no field-update errors
- No `Error! Bookmark not defined.`
- Cover title, `MED1-202201`, and `02 April 2025` are visible
- Sponsor uncertainty is visible in the synopsis
- Safety gaps are visible in Section 12
- Section 13 limitations are visible
- Existing source tables retain their original grids, values and footnotes
- No recovered model table is present
- No observed overlap or clipping on the inspected cover, synopsis, TOC, abbreviations, safety,
  discussion, Section 14 and appendix pages

## Tests

| Suite | Final result |
| --- | ---: |
| `tests_export_bridge.py` | 23 passed |
| `tests_csr_intelligence.py` | 18 passed |
| `tests_master_prompt.py` | 48 passed |
| `tests_regression.py` | 137 passed |
| `tests_frontmatter.py` | 49 passed |
| **Total** | **275 passed, 0 failed** |

The increase from 274 to 275 is the supplementary-caption/recovery regression test.

## Remaining blockers

1. Actual safety evidence is absent for all six required categories.
2. Legal sponsor identity requires manual confirmation.
3. SAE and HD-WLE remain context-dependent conflicts.
4. 63 abbreviations remain undefined in the supplied sources.
5. 124 placeholders and 40 unverified legacy material paragraphs remain.
6. Supplementary tables S3, S4 and S5 are missing from the final CSR because attempted recovery
   failed numerical-fidelity validation.
7. Individual tables do not contain the canonical study ID, although their parent document matches.
8. Section 13 cannot contain complete efficacy, safety or overall conclusions.
9. Study period, ethics approval dates, publication reference and analysed N remain unavailable.

## Semantic-reasoning readiness

The deterministic foundation is suitable for a later, separately controlled evaluation of
reasoning over already validated evidence. It is **not ready for approval-oriented semantic
completion**: a reasoning model cannot supply the missing safety artifacts, legal sponsor,
undefined terminology or omitted source tables. GPT-OSS and Qwen were not run.
