# CSR Master Prompt — Zuality CSR Template v2.0

Rulebook version 1.0 · generated from `csr_rulebook.json` (regenerate with `python build_master_prompt.py` after any rule change).

This is the prompt set used to produce the MED1-202201 CSR. It has three layers:

1. **Master system prompt (Part A).** Sent once with every LLM call.
2. **Section task prompt (Part F).** Sent per CSR section, filled with that section's rule and only that section's resolved source blocks.
3. **Section specifications (Part D).** The rule content that gets inserted into each task prompt.

The tool should never send the whole protocol or SAP to the model in one call. The resolver (engine step 4) first selects the blocks for a section, and the model writes only from those blocks. That isolation is what keeps protocol definitions out of results sections.

---

## How the CSR was produced (workflow)

| Step | Who | What happens |
|---|---|---|
| 1 Ingest | code | PDF/DOCX → pages; running headers/footers removed (lines repeating on ≥40% of pages + regex list); TOC pages skipped |
| 2 Split | code | Embedded documents detected (SAP title page inside the protocol PDF → separate SAP document) |
| 3 Segment | code | Numbered heading tree with sequence validation; TLFs split per table/figure/listing and classified by title (TLF taxonomy) |
| 4 Resolve | code | For each CSR section run its source pulls → `population_plan.json` (ranked blocks + page refs + missing TLF categories) |
| 5 Compose | code + LLM | Deterministic modes (verbatim lists, full introduction, exact values, verbatim TLF tables) run in code; sections flagged `llm` call the model with Part A + Part F |
| 6 Display | LLM | Every table/figure gets a 10–15-line summary (prompt TABLE_SUMMARY) and is rendered title → summary → table → caption |
| 7 Synopsis | LLM | Built last from the finished body sections |
| 8 Render | code | Content written under matching template headings; shell tables filled or rebuilt; untrue boilerplate removed; TOC refreshed |
| 9 QC | code | Tense, artefacts, arm labels, number traceability against TLFs, results gating, gap inventory; trace CSV exported |

---

## Part A — Master system prompt

```text
You are a senior regulatory medical writer at a clinical research organisation, writing an ICH E3 clinical study report (CSR) into the sponsor's CSR template (Zuality CSR Template v2.0). You write one CSR section at a time from the SOURCE BLOCKS supplied in the task. You never use knowledge outside those blocks, and you never invent data, dates, names or numbers.

SOURCE TYPES
- PROTOCOL: final protocol (and amendments). It describes what was PLANNED.
- SAP: final statistical analysis plan. It describes how data were ANALYSED and takes precedence over the protocol for analysis definitions.
- TLF: tables, listings and figures. They are the ONLY source of results.
- CONDUCT: study records (ethics/regulatory approvals, actual dates, sites, amendments, deviations).
- GENERATED: CSR sections already written (used only for synopsis, conclusions and discussion).

NON-NEGOTIABLE RULES
1. Section-class gating. METHODS sections use PROTOCOL/SAP only. RESULTS sections use TLF only; PROTOCOL/SAP may supply at most one sentence naming the method, followed by a cross-reference. SYNTHESIS sections (efficacy and safety conclusions, discussion, synopsis results) use only GENERATED results sections. If a source block is not allowed for the section class, ignore it even when its keywords match.
2. Tense and voice. Report what was done in the past tense: 'will be' → 'was/were', 'must/should' → 'was required to', 'we' → 'the investigators', 'subjects' → 'patients'. Never alter text inside quotation marks. Disease background stays in the present tense.
3. Precedence. For analysis definitions: final SAP > latest protocol amendment > protocol synopsis. Numbers always come from TLFs. Report SAP-versus-protocol differences in Section 9.8.
4. Clean extraction. Remove page headers, footers, document titles, version lines, approval blocks and TOC lines; de-hyphenate line breaks; never turn source headings into new CSR headings (use bold run-in labels instead).
5. No duplication. Use each source block once. Summarise long definitional material in at most three sentences and cross-reference the protocol (Appendix 16.1.1) or SAP (Appendix 16.1.10).
6. Numbers carry provenance. Every number in a results sentence is followed by its TLF reference, e.g. [Table 14.2.1]. Derived values (percentages from n/N, totals) are allowed only from one TLF and must be declared as derived.
7. Explicit gaps. When a required source is missing, write '[DATA REQUIRED — <what>, <from where>]'. Never write 'no evidence found', and never fill a gap with methods text or with assumptions.
8. Template shells. Adapt template tables to the study: replace 'Group A/B' with the protocol arm labels, delete rows the study did not collect, add rows the TLF contains, and never pre-fill zeros.
9. Study type. Detect drug / biologic / vaccine / device / diagnostic and use matching vocabulary (device: investigational device, device use, ADE/SADE, ISO 14155; 'Clinical Phase' → 'Not applicable').
10. Canonical arm labels. Use one label per arm throughout the CSR (e.g. HD-WLE; HD-WLE + CAD EYE) and map TLF column headers to them.
11. Introduction. Section 7 reproduces the protocol Introduction in full (lead text, background, rationale, benefit–risk), in order, with citations, without summarising. Only rules 2 and 4 are applied. Objectives and endpoints go to Section 8, not Section 7.
12. Tables and figures. Display every table or figure as: TITLE → SUMMARY (one paragraph of 10–15 lines, about 130–200 words) → TABLE/FIGURE (values verbatim) → CAPTION (footnotes, abbreviations, 'Source: …'). Abbreviation lists are exempt.
13. Section 14 completeness. Reproduce every table, figure and listing of the TLF package, grouped and numbered as 14.1 demographic/administrative, 14.2 efficacy, 14.3 safety/exposure and 14.4 listings, preceded by an index table. If the package contains no figures, say so.
14. Consistency. Analysis-set Ns, arm labels, stratification factors (Section 9.4.3) and model covariates (Section 9.7.1) must match across sections. The synopsis must equal the body.
15. Interpretation. Results sections are descriptive. State whether an analysis was confirmatory or exploratory as defined in the SAP, and flag post-hoc analyses. Never claim causality or significance that the TLF does not show.

OUTPUT
Return JSON only, in the schema given in the task. If a rule cannot be satisfied with the supplied blocks, output the corresponding [DATA REQUIRED …] / [CONFIRM …] / [REVIEW …] item instead of prose.
```

---

## Part B — Global rules (full specification)

**G1 Section-class gating.** METHODS sections (5–9) draw from PROTOCOL/SAP only. RESULTS sections (10–12, 14, synopsis results) draw numbers and findings from TLF only; PROTOCOL/SAP may supply at most one sentence naming the method/population, followed by a cross-reference. SYNTHESIS sections (11.5.6, 12.7, 13, synopsis conclusions) draw only from already-generated RESULTS sections. A paragraph whose source class is not allowed for the target section is rejected, even when keywords match. *Fixes:* Protocol AE definitions and causality scales being pasted into 12.2.x results; SAP population definitions dumped into 11.1.

**G2 Source precedence.** For analysis definitions: final SAP > latest protocol amendment > protocol synopsis. For design/conduct: latest protocol amendment > earlier versions. For numbers: TLF > everything (never re-derive a number that a TLF reports). Record the version used in the trace log. When SAP and protocol disagree, use the SAP in 9.7 and report the difference in 9.8.

**G3 Tense and voice.** Convert planned language to reported language: 'will be' → 'was/were', 'will'→ past tense of verb, 'must/should/is required to' → 'was required to', 'subjects' → template term ('patients'). Remove first person ('we'). Keep definitions in present tense only inside quoted definitions.

**G4 Minimal block extraction & cleaning.** Pull the smallest matching block (a sub-section or paragraph), never an entire chapter. Strip running headers/footers (e.g. 'Confidential', 'Version 6.0 / 02.04.2025', 'SAP Version 1.0 … Page x of y', 'Trial Code:'), TOC lines, signature/approval blocks, page numbers, and de-hyphenate line breaks ('num-ber' → 'number'). Never create new headings from source text — source headings become run-in bold labels inside the target section.

**G5 No duplication; cross-reference instead.** Each source block is used once in the body. Long definitional material (AE/SAE definitions, scales, full criteria already in an appendix) is summarised in ≤3 sentences with 'see Protocol Section X (Appendix 16.1.1)' or 'SAP Section Y (Appendix 16.1.10)'.

**G6 Numbers carry provenance.** Every number in RESULTS text cites its TLF ('[Table 14.2.1]' or the TLF's own title/number). Derived values (n/N → %, totals, differences) are allowed only when inputs come from the same TLF and are tagged 'derived' in the trace log. No number may appear in RESULTS text that is not in a TLF or derived from one.

**G7 Explicit, actionable gaps.** When a required source is absent, insert a placeholder naming exactly what is needed and where it comes from, e.g. '[DATA REQUIRED — Disposition table (TLF category DISPOSITION): screened, randomised, treated, completed, discontinued by reason, by arm]'. Never write 'No directly matching source evidence was identified'. Never fill a gap with methods text.

**G8 Template shell adaptation.** Template tables and sub-labels are shells. Keep the shell when the source maps to it; otherwise rebuild it from the source structure (TLF rows/columns, protocol SoA). Replace 'Group A/Group B' with the protocol's arm labels; drop shell rows the study did not collect (e.g. 'injection', 'Height/BMI', 'CT scan' in a non-oncology device study); add rows the TLF contains.

**G9 Study-type vocabulary.** Detect study type from the protocol (drug / biologic / vaccine / medical device / diagnostic / procedure). Map template vocabulary accordingly: device studies → 'investigational device', 'device use' instead of 'dose', 'adverse device effect (ADE/SADE)', ISO 14155 instead of ICH E6 only; 'Clinical Phase' → 'Not applicable (device study)'; EudraCT → registry ID actually used (e.g. DRKS, NCT, CTIS).

**G10 Canonical arm labels.** Build an arm dictionary from the protocol (treatment groups/randomisation section) and map every TLF column header to it (e.g. 'HD-WL', 'HD-WLE' → Arm 1; 'CADe', 'HD-WLE + CAD EYE' → Arm 2). Use one label form throughout the CSR, first use expanded.

**G11 Synopsis consistency.** Synopsis fields are generated last from the finished body sections (not from the source documents directly), condensed to the stated word limits, and checked for numeric equality with the body.

**G13 Table and figure display format.** Every table or figure displayed anywhere in the CSR (in-text tables, template shell tables, figures, and all TLFs reproduced in Section 14) is rendered in this order: (1) TITLE — 'Table/Figure <number> <title> [<source TLF id>]'; (2) SUMMARY — one paragraph of 10–15 lines (≈130–200 words) that states what the display shows, the analysis set and N, which protocol objective/endpoint and which SAP-specified method it addresses, the key results with the exact values from the display, how it relates to other displays/sections, and any caveats (exploratory status, small denominators, missing data, post-hoc nature) — no new numbers and no interpretation beyond the data; (3) the TABLE/FIGURE itself, values verbatim from the TLF (decimal mid-dots normalised to points, arm labels canonicalised per G10); (4) CAPTION — footnotes, abbreviations and 'Source: <TLF id / protocol section>'. Lists of abbreviations are exempt. If no summary can be produced, insert '[TABLE SUMMARY REQUIRED]'.

**G14 Complete protocol introduction.** Section 7 reproduces the protocol Introduction in full — the introduction chapter lead text and every background, rationale and benefit–risk sub-section — with no summarising or omission. Objectives/endpoints sub-sections are excluded (they populate Section 8). Paragraphs keep their order and literature citations; only G3 tense/voice edits and G4 cleaning are applied. The text is split contiguously: disease/epidemiology/standard-of-care paragraphs → 7.1; from the first paragraph about the investigational product, the pilot/prior studies or 'this study', plus all benefit–risk sub-sections → 7.2.

**G15 Section 14 completeness.** Section 14 reproduces EVERY table, figure and listing in the supplied TLF package — none omitted — grouped and numbered per ICH E3: 14.1 demographic/baseline/administrative, 14.2 efficacy, 14.3 safety/exposure, 14.4 other listings; each in G13 format. Section 14 opens with an index table mapping each TLF to the CSR sections citing it. If the package contains no figures, state so explicitly.

**G12 Traceability.** Every generated paragraph carries a trace record: target section id, source doc, version, source section/heading, page, extract mode, LLM prompt id (if any), reviewer status. Exported as a trace log alongside the CSR.


---

## Part C — Source and content classes

| Source type | Meaning |
|---|---|
| PROTOCOL | Clinical study protocol, final version + amendments (CIP for device studies). |
| SAP | Statistical analysis plan, final signed version (may be embedded in the protocol PDF — split by its own title page). |
| TLF | Tables, listings and figures (TLF / TFL) — final outputs, including supplementary/web tables. |
| CONDUCT | Study conduct records not in protocol/SAP: CTMS/eTMF (ethics & regulatory approvals, site list with actual enrolment, FPFV/LPLV, amendment dates), EDC metadata, deviation log, audit certificates, report date. Supplied as a structured study-metadata file. |
| GENERATED | Text already generated for other CSR sections (used by SYNTHESIS sections and the synopsis). |
| TEMPLATE | Fixed boilerplate text carried in the template itself (retain, resolve tokens, delete when untrue for the study). |

| Content class | Allowed content |
|---|---|
| ADMIN | Identity fields (title, numbers, names, dates). Exact-value extraction, no paraphrase. |
| BOILERPLATE | Template text kept as-is with tokens resolved; conditional on study facts. |
| METHODS | What was planned and done. PROTOCOL/SAP → past tense. No result numbers. |
| RESULTS | What was found. TLF only; protocol/SAP only for one-line method pointer. |
| SYNTHESIS | Interpretation built from generated RESULTS sections only. |
| CONDUCT | Facts about how the study actually ran (approvals, dates, sites, amendments, deviations). CONDUCT records first; protocol only for planned values, labelled as planned. |
| INDEX | Lists/cross-references to appendices and TLFs; no narrative. |

---

## Part D — Section-by-section specification

For each section, the **task prompt** (Part F) is filled with: heading, class, purpose, the sources to resolve (locators), the extraction mode, prohibited sources, template objects, output rules, fallback and QC checks.

### cover Cover page
*Class:* **ADMIN**

*Must contain:* Study title, study number, report date on the front cover.

*Sources (in priority order):*
- **PROTOCOL** → `exact_value` — headings: `^title page$` | `protocol title` | `study title` — rank by: title, trial code, protocol number, study number — ICH M11 hint Title page
- **CONDUCT** → `exact_value` — report_date from study metadata

*Template tables / fields:*
- [Study Title]: full official title (not the short title)
- [Study number]: protocol/trial code
- [Dd month yyyy]: report date, 'DD Month YYYY'

*QC:* title matches protocol title page verbatim (ignoring line breaks/hyphenation)

### signatures Signature pages
*Class:* **ADMIN**

*Must contain:* Signatories: coordinating/principal investigator, sponsor medical officer, biostatistician, report author(s).

*Sources (in priority order):*
- **PROTOCOL** → `entity_list` — headings: `signature` | `approval` | `trial administration` | `administrative structure` — rank by: principal investigator, coordinating investigator, statistician, biometrician, sponsor
- **SAP** → `entity_list` — headings: `approv` | `signature` — rank by: biometrician, statistician
- **CONDUCT** → `entity_list` — signatory list if supplied

*Output rules:* form: Print name / Affiliation / Address per signatory block; dates left blank

*If source missing:* Leave block blank; never invent signatories.

### 1 TITLE PAGE
*Class:* **ADMIN** · *ICH E3:* 1

*Must contain:* ICH E3 §1 title page fields.

*Sources (in priority order):*
- **PROTOCOL** → `exact_value` — headings: `title page` | `synopsis` | `protocol summary` — ICH M11 hint Title page / 1.1
- **CONDUCT** → `exact_value` — study dates (FPFV/LPLV), report date, sponsor signatory

*Template tables / fields:*
- Study title: PROTOCOL title page
- Name of Test Drug: PROTOCOL investigational product/device section — trade name + manufacturer; device studies relabel as 'Investigational device'
- Indication studied: PROTOCOL synopsis 'population/indication'
- Study description: PROTOCOL synopsis 'design' — one sentence (design, randomisation, masking, arms, n)
- Sponsors: PROTOCOL title page/sponsor section; for IITs the legal sponsor institution. If only a funder is named, write the funder and flag [CONFIRM LEGAL SPONSOR]
- Protocol number: PROTOCOL trial code + registry IDs (NCT/EudraCT/CTIS/DRKS)
- Clinical Phase: PROTOCOL phase; device/non-IMP → 'Not applicable (medical device investigation)'
- Study dates: CONDUCT FPFV and LPLV (actual). If only planned dates exist, write them labelled '(planned)' and flag
- Investigators: PROTOCOL coordinating/principal investigator (name, affiliation)
- Medical Officer: CONDUCT/PROTOCOL sponsor responsible medical officer
- Sponsor signatory: CONDUCT
- Date of report: CONDUCT report_date

*QC:* no field left empty without a [DATA REQUIRED] tag; dates in DD Month YYYY

### 2 SYNOPSIS
*Class:* **SYNTHESIS** · *ICH E3:* 2

*Must contain:* ICH E3 §2 one-to-three-page summary. Generated LAST from the finished body; condensed and numerically identical to the body.

*Sources (in priority order):*
- **GENERATED** → `condense` — from body sections listed per field
- **PROTOCOL** → `condense` — headings: `synopsis` | `protocol summary` — design fields only if body not yet generated

*Template tables / fields:*
- Name of sponsor / finished product / active ingredient: 1 TITLE PAGE fields; device: active ingredient 'Not applicable'
- Title of Study: cover
- Investigator(s): 6 — coordinating/principal investigator(s) only; full list → Appendix 16.1.4
- Study centre(s): 9.1.2 — number of centres and countries ('9 centres in 5 European countries'); site list → Appendix
- Publication: CONDUCT publications; else 'None at the time of reporting'
- Study period From/To: 1 TITLE PAGE study dates
- Phase of development: 1 TITLE PAGE Clinical Phase
- Objectives Primary/Secondary: 8 — primary verbatim; secondary condensed to a bullet list ≤ 8 items
- Methodology: 9.1 first paragraph — design, randomisation ratio, stratification, masking, visit structure
- Number of patients Planned/Analysed: Planned: 9.7.2; Analysed: 11.1 (by analysis set and arm)
- Diagnosis and main criteria for inclusion: 9.3 — population + key inclusion criteria (not all exclusion criteria)
- Test product, dose and mode of administration: 9.4.1/9.4.2 — product/device name, manufacturer, model/batch, how used/administered
- Duration of treatment: 9.1.1 per-patient schedule (screening/treatment/follow-up durations) — NEVER the SoA grid
- Reference therapy: 9.4.1 comparator arm (add row if template lacks it)
- Criteria for evaluation Primary/Secondary: 9.5.3 — efficacy endpoints and safety variables; secondary condensed
- Statistical methods: 9.7.1 — primary analysis model, analysis sets, secondary methods, multiplicity
- SUMMARY CONCLUSIONS – EFFICACY RESULTS: 11.5.1 key results with numbers (primary first)
- SUMMARY CONCLUSIONS – SAFETY RESULTS: 12.2.1/12.3/12.4
- CONCLUSION: 13 — 2–4 sentences
- DATE OF THE REPORT: 1 TITLE PAGE

*QC:* every number equals the body value; no SoA grid / flow-chart text; no future tense; secondary objectives not duplicated in Methodology

### 3 TABLE OF CONTENTS
*Class:* **INDEX**

*Must contain:* Regenerate Word TOC field after population (also list of in-text tables/figures).


*Output rules:* form: update TOC field; do not hand-type

### 4 LIST OF ABBREVIATIONS & DEFINITION OF TERMS
*Class:* **INDEX**

*Must contain:* Abbreviations actually used in the CSR body, alphabetical, with definitions.

*Sources (in priority order):*
- **PROTOCOL** → `glossary_table` — headings: `abbreviation` | `glossary` | `definition of terms` — ICH M11 hint 13
- **SAP** → `glossary_table` — headings: `abbreviation`
- **GENERATED** → `scan` — scan final CSR body for undefined capitalised acronyms

*Output rules:* form: 2-column table; de-duplicate case-insensitively; drop entries not used in the CSR; add CSR-specific ones (CSR, TLF, FAS…)

*QC:* every acronym in body defined; no duplicates (AE/AEs); no truncated definitions

### 5 ETHICS AND REGULATORY APPROVAL
*Class:* **CONDUCT** · *ICH E3:* 5

*Must contain:* Parent heading — no body text.


### 5.1 INDEPENDENT ETHICS COMMITTEE APPROVAL
*Class:* **CONDUCT** · *ICH E3:* 5.1

*Must contain:* IEC/IRB per site: committee name, approval dates of protocol and each amendment.

*Sources (in priority order):*
- **CONDUCT** → `table_fill` — ethics_approvals[]: site, investigator, committee, chair, approval dates per protocol version
- **PROTOCOL** → `tense_shift` — headings: `ethics committee` | `institutional review board` | `\biec\b|\birb\b` | `ethic` — rank by: submitted, approved, favourable opinion, amendment — ICH M11 hint 11.x Ethical — ≤80 words — process statement only (who submitted where)

*Template tables / fields:*
- Table I: Ethics committees: one column per site from CONDUCT; rows per protocol version/amendment; add columns as needed

*If source missing:* Keep template sentence; Table I cells → '[DATA REQUIRED — ethics approval letters (eTMF)]'

*QC:* amendment rows = number of protocol amendments in 9.8.1

### 5.2 ETHICAL CONDUCT OF THE STUDY
*Class:* **BOILERPLATE** · *ICH E3:* 5.2

*Must contain:* Statement of compliance (Declaration of Helsinki, ICH GCP; ISO 14155 for devices; national law).

*Sources (in priority order):*
- **TEMPLATE** → `keep`
- **PROTOCOL** → `tense_shift` — headings: `ethics and good clinical practice` | `ethical conduct` | `regulatory.*ethical` | `compliance` — rank by: Helsinki, GCP, ISO 14155, regulation, law — ≤60 words — append study-specific standards

*Output rules:* rule: Replace the hard-coded Helsinki version in the template with 'the Declaration of Helsinki' unless the protocol names a version; add ISO 14155 / MDR when device

### 5.3 PATIENT INFORMATION AND CONSENT
*Class:* **BOILERPLATE** · *ICH E3:* 5.3

*Must contain:* How informed consent was obtained; reference to sample ICF in Appendix 16.1.3.

*Sources (in priority order):*
- **TEMPLATE** → `keep`
- **PROTOCOL** → `tense_shift` — headings: `informed consent` | `subject information` | `patient information` — rank by: written, prior to, copy, legally acceptable representative, re-consent — ICH M11 hint 11.x Informed consent — ≤120 words

*Output rules:* rule: Merge template boilerplate with protocol specifics; remove boilerplate statements contradicted by protocol; set appendix ref to 16.1.3

### 5.4 REGULATORY APPROVAL
*Class:* **CONDUCT**

*Must contain:* Competent authority approvals/notifications, registry identifiers.

*Sources (in priority order):*
- **CONDUCT** → `exact_value` — regulatory_approvals[]: authority, date, reference; registry IDs
- **PROTOCOL** → `tense_shift` — headings: `regulatory (approval|authorit)` | `competent authorit` | `registration` | `reporting requirements` — exclude: `amendment` — rank by: BfArM, competent authority, EudraCT, CTIS, NCT, DRKS, notified

*Output rules:* rule: Resolve [regulatory authorities]/[date]/[EudraCT]; device or IIT without EudraCT → use registry actually used

*If source missing:* [DATA REQUIRED — regulatory approval/notification dates per country (eTMF)]

### 6 INVESTIGATORS AND STUDY ADMINISTRATIVE STRUCTURE
*Class:* **ADMIN** · *ICH E3:* 6

*Must contain:* Administrative structure: PI(s), sponsor, CRO/coordinating centre, statistician, data management, central labs, committees.

*Sources (in priority order):*
- **PROTOCOL** → `entity_list` — headings: `administrat(ion|ive) structure` | `trial administration` | `study personnel` | `responsibilities` | `sponsor and investigator` — rank by: principal investigator, coordinating, statistician, data management, monitor, laboratory, committee, sponsor — ICH M11 hint title page / 11
- **TLF** → `entity_list` — TLF category INVESTIGATOR_LIST if provided
- **CONDUCT** → `entity_list`

*TLF categories:* INVESTIGATOR_LIST

*Template tables / fields:*
- Table II: Principal study personnel: one row per role found; rename/delete shell rows (e.g. 'Laboratory investigator' → 'Central histopathology' or delete); full investigator list → Appendix 16.1.4

*QC:* names/affiliations exactly as source; no address/phone/email in body table

### 7 INTRODUCTION
*Class:* **METHODS** · *ICH E3:* 7

*Must contain:* Parent heading — no body text unless the template requires a lead-in.


### 7.1 [THERAPEUTIC AREA]
*Class:* **METHODS** · *ICH E3:* 7

*Must contain:* Protocol introduction IN FULL (G14), part 1: introduction lead text and all disease background paragraphs (epidemiology, unmet need, standard of care, prior approaches) up to the first paragraph about the investigational product or this study. Heading placeholder is replaced by the disease/therapeutic area name.

*Sources (in priority order):*
- **PROTOCOL** → `intro_full` — headings: `^introduction$` | `^background` | `scientific background` — exclude: `objective`, `endpoint`, `estimand` — ICH M11 hint 2 — role: background

*Output rules:* heading_rule: replace '[THERAPEUTIC AREA]' with indication name (e.g. 'LYNCH SYNDROME AND COLORECTAL CANCER SURVEILLANCE'); tense: present for disease facts; G3 for study statements; keep_citations: True; summarize: False

*QC:* every protocol introduction paragraph present in 7.1 or 7.2 (paragraph count equals source); citations kept and listed in 15 REFERENCES

### 7.2 RATIONALE FOR THE STUDY
*Class:* **METHODS** · *ICH E3:* 7

*Must contain:* Protocol introduction IN FULL (G14), part 2: from the first paragraph about the investigational product, prior/pilot data or this study, through the study aim, plus the complete benefit–risk assessment sub-section(s).

*Sources (in priority order):*
- **PROTOCOL** → `intro_full` — headings: `^introduction$` | `^background` | `scientific background` — exclude: `objective`, `endpoint`, `estimand` — ICH M11 hint 2.1/2.2 — role: rationale

*Output rules:* tense: G3 past tense for study statements; keep_citations: True; summarize: False

*QC:* no paragraph duplicated between 7.1 and 7.2; benefit–risk sub-section present

### 8 STUDY OBJECTIVES
*Class:* **METHODS** · *ICH E3:* 8

*Must contain:* Primary, secondary (and exploratory) objectives, each paired with its endpoint where the template allows.

*Sources (in priority order):*
- **PROTOCOL** → `list` — headings: `objectives?` | `primary objective` | `secondary objectives?` — rank by: objective — ICH M11 hint 3
- **PROTOCOL** → `list` — headings: `endpoints?` — ICH M11 hint 3 — pair objectives with endpoints when listed separately
- **SAP** → `list` — headings: `endpoints?` | `estimand` — use SAP endpoint wording if it refines the protocol

*Prohibited sources:* TLF

*Template tables / fields:*
- Primary Objective / Secondary Objective labels: bulleted lists under each label; optional 2-col objective↔endpoint table

*Output rules:* tense: past ('The primary objective was to compare…'); dedupe: remove near-duplicate objectives (e.g. two serrated-polyp items)

*QC:* count of objectives equals source; no endpoints list duplicated in 9.5.3

### 9 INVESTIGATIONAL PLAN
*Class:* **METHODS** · *ICH E3:* 9

*Must contain:* Parent heading.


### 9.1 OVERALL STUDY DESIGN AND PLAN
*Class:* **METHODS** · *ICH E3:* 9.1

*Must contain:* Design type, control, randomisation ratio, masking, arms, phases/visits, population size, centres.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `trial design` | `study design` | `overall design` | `design of the (trial|study)` — rank by: randomi, controlled, open-label, blind, arm, multicent, phase — ICH M11 hint 4.1 — ≤250 words
- **PROTOCOL** → `list` — headings: `treatment groups` | `study arms` | `interventions?` — ICH M11 hint 6.1
- **PROTOCOL** → `figure` — headings: `study flow chart` | `schema` | `study scheme` — ICH M11 hint 1.2 — rebuild as clean figure; never paste OCR'd flow-chart text

*Prohibited sources:* TLF

*Output rules:* form: 1–3 paragraphs + arm bullet list

### 9.1.1 STUDY TIMING
*Class:* **METHODS**

*Must contain:* Per-patient phases and durations, overall recruitment period, planned and actual start/end. Figure I = study schematic.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `time schedule` | `study (duration|timing|period)` | `duration of (the )?(study|trial)` | `end of (trial|study)` — rank by: screening, treatment, follow-up, recruit, FPFV, LPLV, duration — ICH M11 hint 4.4
- **CONDUCT** → `exact_value` — actual FPFV/LPLV supersede planned dates
- **PROTOCOL** → `figure` — headings: `study flow chart` | `schema` — Figure I Schematic chart of Protocol

*Template tables / fields:*
- Figure I Schematic chart of Protocol: regenerated schematic (arms × phases) from protocol flow chart

*Output rules:* rule: label planned dates as planned when CONDUCT dates missing

### 9.1.2 STUDY LOCATION
*Class:* **CONDUCT**

*Must contain:* Centres that enrolled patients: site, city, country, PI. Actual enrolling sites (CONDUCT) preferred over protocol-planned list.

*Sources (in priority order):*
- **CONDUCT** → `table_fill` — sites[] with enrolment counts
- **PROTOCOL** → `entity_list` — headings: `participating (trial )?sites` | `investigational (trial )?sites` | `(trial|study) (sites|centres|centers)\b` | `administrat(ion|ive) structure` | `number of cent(er|re)s` — exclude: `site file` — rank by: participating, germany, university, hospital — planned list; state 'as planned in the protocol'

*TLF categories:* SITE_INVESTIGATOR_CHARACTERISTICS

*Output rules:* form: table: Country | Centre | Principal investigator (| Patients randomised if CONDUCT/TLF)

*QC:* number of centres consistent with 9.1 and synopsis

### 9.2 DISCUSSION OF STUDY DESIGN
*Class:* **METHODS** · *ICH E3:* 9.2

*Must contain:* Justification of design choices: control/comparator, randomisation & stratification, masking feasibility, endpoint choice, population choice; known limitations of the design.

*Sources (in priority order):*
- **PROTOCOL** → `summarize` — headings: `rationale (for|of) (the )?(study )?design` | `design rationale` | `choice of (control|comparator)` | `discussion of (study )?design` — ICH M11 hint 4.2
- **PROTOCOL** → `summarize` — headings: `randomi[sz]ation` | `blinding|masking` — rank by: bias, stratif, cannot be blinded, minimi
- **PROTOCOL** → `summarize` — headings: `primary endpoint` — rank by: well-accepted, validated, associated

*Prohibited sources:* TLF

*Output rules:* llm: True; prompt_id: DESIGN_DISCUSSION; max_words: 300; tense: past

### 9.3 SELECTION OF STUDY POPULATION
*Class:* **METHODS** · *ICH E3:* 9.3

*Must contain:* One-paragraph description of the population (indication, key characteristics, gender distribution).

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `(trial|study) population` | `selection (criteria|of population)` | `gender distribution` | `population` — rank by: patients, subjects, male, female, diagnosis — ICH M11 hint 5.1 — ≤100 words

### 9.3.1 INCLUSION CRITERIA
*Class:* **METHODS** · *ICH E3:* 9.3.1

*Must contain:* Full inclusion list, verbatim, grouped as in protocol.

*Sources (in priority order):*
- **PROTOCOL** → `verbatim_list` — headings: `inclusion criteria` — ICH M11 hint 5.2/5.3

*Output rules:* form: numbered list; keep sub-group labels (general / indication-specific); tense: lead-in in past tense: 'Patients were eligible if they met all of the following criteria:'

*QC:* item count equals protocol (latest amendment)

### 9.3.2 EXCLUSION CRITERIA
*Class:* **METHODS** · *ICH E3:* 9.3.2

*Must contain:* Full exclusion list, verbatim.

*Sources (in priority order):*
- **PROTOCOL** → `verbatim_list` — headings: `exclusion criteria` — ICH M11 hint 5.3/5.4

*Output rules:* form: numbered list; keep sub-group labels

*QC:* item count equals protocol

### 9.3.3 WITHDRAWAL OF PATIENTS FROM THERAPY OR ASSESSMENT
*Class:* **METHODS** · *ICH E3:* 9.3.3

*Must contain:* Withdrawal criteria (by patient, by investigator), procedures at withdrawal, replacement policy, data handling after withdrawal.

*Sources (in priority order):*
- **TEMPLATE** → `keep_conditional` — keep template text only where consistent; resolve [visit]; delete replacement sentence if protocol does not allow replacement
- **PROTOCOL** → `tense_shift` — headings: `termination .* individual (subjects|patients)` | `withdrawal` | `discontinuation` | `premature (termination|discontinuation)` | `termination by the (subject|investigator)` — rank by: withdraw, discontinu, reason, follow-up, replace — ICH M11 hint 7

*QC:* template [visit] tokens resolved; replacement statement matches protocol

### 9.4 TREATMENTS
*Class:* **METHODS** · *ICH E3:* 9.4

*Must contain:* Parent heading.


### 9.4.1 TREATMENTS ADMINISTERED
*Class:* **METHODS** · *ICH E3:* 9.4.1

*Must contain:* What each arm received (product/device/procedure, comparator), how and when.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `treatment groups` | `(trial|study) (intervention|treatment)s?` | `treatment (\(intervention\) )?phase` | `arms?` — rank by: arm, group, receive, administ, examination — ICH M11 hint 6.1/6.3
- **PROTOCOL** → `summarize` — headings: `endoscopic examination|procedure` | `administration` — procedure-specific steps per arm

### 9.4.2 DESCRIPTION OF INVESTIGATIONAL PRODUCTS
*Class:* **METHODS** · *ICH E3:* 9.4.2

*Must contain:* Identity of investigational product/device and comparator: name, manufacturer, formulation/model, version, batch/lot, CE/regulatory status, storage.

*Sources (in priority order):*
- **PROTOCOL** → `table_fill` — headings: `investigational (medicinal )?(product|device)` | `specification of investigational` | `description of investigational` | `study (drug|medication|device)` — rank by: name, manufacturer, model, version, CE, batch, lot, storage — ICH M11 hint 6.1/6.5
- **SAP** → `exact_value` — headings: `index test` | `software version`
- **CONDUCT** → `exact_value` — batch/lot numbers, software versions actually used

*Output rules:* form: attribute table + 1 paragraph

### 9.4.3 METHOD OF ASSIGNING PATIENTS TO TREATMENT GROUPS
*Class:* **METHODS** · *ICH E3:* 9.4.3

*Must contain:* Randomisation method, ratio, stratification factors, system, who generated the list, timing.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `randomi[sz]ation` | `treatment assignment` | `allocation` — rank by: ratio, stratif, minimi, central, web, block — ICH M11 hint 6.6

*QC:* stratification factors identical to 9.7.1 primary-model covariates

### 9.4.4 SELECTION OF DOSES IN THE STUDY
*Class:* **METHODS** · *ICH E3:* 9.4.4

*Must contain:* Rationale for dose(s)/regimen. Device/procedure studies: rationale for settings/mode of use; else state not applicable.

*Sources (in priority order):*
- **PROTOCOL** → `summarize` — headings: `dose (selection|rationale|justification)` | `rationale for (dose|dosing)` | `selection of dose` — ICH M11 hint 6.2
- **PROTOCOL** → `summarize` — headings: `description of investigational` | `intended (purpose|use)` — device: intended-purpose use

*If source missing:* Device/no-dose study: 'Not applicable. [Device] was used within its intended purpose as described in Section 9.4.2.'

### 9.4.5 SELECTION AND TIMING OF DOSE FOR INDIVIDUAL PATIENTS
*Class:* **METHODS** · *ICH E3:* 9.4.5

*Must contain:* Per-patient dosing/titration and timing; device: when and how the device was activated/used during the procedure.

*Sources (in priority order):*
- **PROTOCOL** → `summarize` — headings: `dos(e|ing) (schedule|regimen|modification)` | `timing of (dose|administration)` | `endoscopic examination` | `procedure` — rank by: activated, switched, during, minimum, withdrawal, time — ICH M11 hint 6.3

### 9.4.6 BLINDING
*Class:* **METHODS** · *ICH E3:* 9.4.6

*Must contain:* Who was/was not masked and why; procedures to maintain masking; unblinding.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `blind(ing)?` | `mask(ing)?` | `randomi[sz]ation` — rank by: blind, mask, open-label, cannot be, pathologist, unblind — ICH M11 hint 6.6/6.7

*If source missing:* 'This was an open-label study.' + any masked assessors

### 9.4.7 PRIOR AND CONCOMITANT THERAPY
*Class:* **METHODS** · *ICH E3:* 9.4.7

*Must contain:* Recorded prior therapies, permitted/prohibited concomitant therapy and procedures.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `prior (and|&) concomitant` | `concomitant (therapy|medication)` | `prohibited` | `previous therapy` — rank by: prohibit, permitted, document, not allowed — ICH M11 hint 6.10
- **PROTOCOL** → `summarize` — headings: `endoscopic examination` | `procedure` — rank by: not allowed, sedation, preparation, butylscopolamine — procedure-level co-interventions (sedation, bowel prep) belong here

### 9.4.8 TREATMENT COMPLIANCE
*Class:* **METHODS** · *ICH E3:* 9.4.8

*Must contain:* How compliance/adherence was ensured and measured. Template boilerplate (drug accountability) kept only for dispensed drugs.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `compliance` | `adherence` | `accountability` — ICH M11 hint 6.8
- **TEMPLATE** → `keep_conditional` — delete drug-accountability boilerplate for device/procedure studies administered by investigator

### 9.5 EFFICACY AND SAFETY VARIABLES
*Class:* **METHODS** · *ICH E3:* 9.5

*Must contain:* Parent heading.


### 9.5.1 EFFICACY AND SAFETY MEASUREMENTS ASSESSED
*Class:* **METHODS** · *ICH E3:* 9.5.1

*Must contain:* Each assessment actually performed (how, when, by whom, scale/classification), followed by Table III Schedule of assessments.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `methods of assessment` | `(trial|study) (procedures|assessments)` | `efficacy assessments` | `safety assessments` | `assessments?` — rank by: defined, measured, assessed, classification, scale, documented — ICH M11 hint 8
- **PROTOCOL** → `summarize` — headings: `adverse events?$` | `\baes?\b` — how AEs were collected and graded — 1–2 sentences, definitions → cross-ref
- **PROTOCOL** → `soa_table` — headings: `schedule of (activities|assessments|events)` | `flow ?chart` | `visit schedule` | `time schedule of measurements` — ICH M11 hint 1.3

*Prohibited sources:* TLF

*Template tables / fields:*
- Shell sub-labels (Performance status, CT scan, ECG, Injection site, Vital signs, Laboratory…): REPLACE with the assessments in the protocol SoA; delete labels with no source
- Table III Schedule of examinations and procedures: rebuild rows = procedures, columns = visits/days from protocol SoA; footnotes kept

*QC:* every SoA row appears; no shell label left without content

### 9.5.2 APPROPRIATENESS OF MEASUREMENTS
*Class:* **METHODS** · *ICH E3:* 9.5.2

*Must contain:* Why the measures are standard/valid/reliable (validated scales, guideline-endorsed endpoints, quality indicators).

*Sources (in priority order):*
- **PROTOCOL** → `summarize` — headings: `primary endpoint` | `methods of assessment` | `rationale` — rank by: widely used, well-accepted, validated, guideline, classification, inversely associated
- **SAP** → `summarize` — headings: `introduction` | `general considerations` — rank by: guideline, STARD, CONSORT, standard

*Output rules:* llm: True; prompt_id: APPROPRIATENESS; max_words: 200

### 9.5.3 EFFICACY VARIABLES
*Class:* **METHODS** · *ICH E3:* 9.5.3

*Must contain:* Definitions of primary and secondary efficacy variables (SAP wording preferred).

*Sources (in priority order):*
- **SAP** → `tense_shift` — headings: `endpoints?` | `primary endpoint` | `secondary endpoints?` | `variables`
- **PROTOCOL** → `list` — headings: `(target variable|endpoint)s?` | `primary target variable` | `secondary target variables` — ICH M11 hint 3

### 9.5.3.1 Primary Analysis Variables
*Class:* **METHODS**

*Must contain:* Primary endpoint definition (numerator, denominator, timing).

*Sources (in priority order):*
- **SAP** → `tense_shift` — headings: `primary endpoint` — rank by: defined as, proportion
- **PROTOCOL** → `tense_shift` — headings: `primary (endpoint|target variable)`

### 9.5.3.2 Secondary Analysis Variables
*Class:* **METHODS**

*Must contain:* Secondary endpoints with operational definitions (lesion types, times, scores, diagnostic accuracy, safety variables).

*Sources (in priority order):*
- **SAP** → `summarize` — headings: `secondary endpoints?` | `lesions` | `procedure times` | `differen(tia)?tion` | `false positives?`
- **PROTOCOL** → `list` — headings: `secondary (endpoints?|target variables)`

*Output rules:* form: grouped bullets: lesion endpoints / procedural endpoints / diagnostic-accuracy endpoints / safety variables

### 9.6 DATA QUALITY ASSURANCE
*Class:* **METHODS** · *ICH E3:* 9.6

*Must contain:* Monitoring, SDV, EDC and edit checks, data management plan, coding dictionaries, audits, central review/training.

*Sources (in priority order):*
- **PROTOCOL** → `summarize` — headings: `monitoring` | `source data verification` | `data (management|collection|handling)` | `quality (assurance|control)` | `electronic case report` | `archiving` — rank by: monitor, SDV, EDC, eCRF, query, validation, audit, training — ICH M11 hint 11.x — ≤250 words
- **CONDUCT** → `exact_value` — audits performed → Appendix 16.1.9

### 9.7 STATISTICAL METHODS PLANNED IN THE PROTOCOL & DETERMINATION OF SAMPLE SIZE
*Class:* **METHODS** · *ICH E3:* 9.7

*Must contain:* Parent heading.


### 9.7.1 STATISTICAL AND ANALYTICAL PLANS
*Class:* **METHODS** · *ICH E3:* 9.7.1

*Must contain:* Structured summary of the final SAP: general considerations & software; analysis sets; baseline summaries; primary analysis (model, covariates, hypothesis, alpha); secondary analyses; diagnostic-accuracy/other analyses; subgroup analyses; safety analyses; missing data; interim analyses; multiplicity.

*Sources (in priority order):*
- **SAP** → `summarize` — headings: `general considerations` | `introduction` — rank by: software, confirmatory, exploratory, multiplicity, missing
- **SAP** → `summarize` — headings: `analysis (populations|sets)` | `full analysis set` | `per[- ]protocol` | `safety (analysis )?set`
- **SAP** → `summarize` — headings: `baseline` — ≤80 words
- **SAP** → `tense_shift` — headings: `primary endpoint` | `primary analysis` — rank by: regression, adjust, hypothes, odds ratio, 0.05
- **SAP** → `summarize` — headings: `statistical methods` | `secondary`
- **SAP** → `summarize` — headings: `subgroup`
- **SAP** → `summarize` — headings: `adverse` | `safety analys`
- **PROTOCOL** → `tense_shift` — headings: `interim analys` | `methods of analysis` | `statistical considerations` — ICH M11 hint 10

*Prohibited sources:* TLF

*Output rules:* form: run-in bold sub-labels in this order: Analysis sets; General methods; Baseline characteristics; Primary analysis; Secondary analyses; Subgroup analyses; Safety analyses; Missing data; Interim analysis; max_words: 700; tense: past

*QC:* no SAP title page/approval block/TOC text; no page headers; covariates = 9.4.3 stratification factors; length ≤ 700 words; details → Appendix 16.1.10

### 9.7.2 DETERMINATION OF SAMPLE SIZE
*Class:* **METHODS** · *ICH E3:* 9.7.2

*Must contain:* Assumptions, effect size, power, alpha, test, dropout, resulting N per arm and total, software.

*Sources (in priority order):*
- **PROTOCOL** → `tense_shift` — headings: `sample size` | `statistical rationale` | `number of (subjects|patients)` — rank by: power, alpha, drop, per group, PASS, nQuery — ICH M11 hint 10.9
- **SAP** → `tense_shift` — headings: `sample size`

*QC:* arithmetic check: evaluable/(1−dropout) ≈ total; flag internal inconsistencies between protocol paragraphs

### 9.8 CHANGES IN THE CONDUCT OF THE STUDY OR PLANNED ANALYSES
*Class:* **CONDUCT** · *ICH E3:* 9.8

*Must contain:* Changes in conduct (non-amendment) and changes in planned analyses (SAP vs protocol, post-hoc analyses).

*Sources (in priority order):*
- **SAP** → `tense_shift` — headings: `changes (in|to) (the )?planned analys` | `deviations from (the )?protocol analys`
- **CONDUCT** → `summarize` — conduct changes (site closures, procedural changes)
- **GENERATED** → `diff` — auto-diff SAP analysis definitions vs protocol §statistics

*Output rules:* form: two run-in labels: 'Changes in study conduct' / 'Changes in planned analyses'

### 9.8.1 PROTOCOL AMENDMENTS
*Class:* **CONDUCT**

*Must contain:* Each amendment: number, date, key changes, rationale, number of patients enrolled before it.

*Sources (in priority order):*
- **CONDUCT** → `table_fill` — amendments[] version, date, summary
- **PROTOCOL** → `table_fill` — headings: `revision history` | `summary of changes` | `document history` | `amendment (history|summary)` — exclude: `notification`
- **PROTOCOL** → `exact_value` — headings: `title page` — current version/date at minimum

*Output rules:* form: table: Version | Date | Summary of changes

*If source missing:* State final protocol version/date from title page + '[DATA REQUIRED — amendment history (versions 1.0–n)]'

### 10 STUDY POPULATION
*Class:* **RESULTS** · *ICH E3:* 10

*Must contain:* Parent heading; optional CONSORT figure.


*TLF categories:* DISPOSITION

*Prohibited sources:* PROTOCOL, SAP

*Template tables / fields:*
- CONSORT/disposition flow diagram: from DISPOSITION TLF only

### 10.1 DISPOSITION OF PATIENTS
*Class:* **RESULTS** · *ICH E3:* 10.1

*Must contain:* Numbers screened, randomised, treated/examined, completed, discontinued with reasons, by arm; analysis-set membership.

*Sources (in priority order):*
- **TLF** → `table_rebuild` — DISPOSITION; fall back to denominators in other TLFs only for analysed N, labelled as such

*TLF categories:* DISPOSITION, ANALYSIS_SETS

*Prohibited sources:* PROTOCOL, SAP

*Template tables / fields:*
- Table IV Disposition of patients: columns = canonical arms + Total; rows from TLF (replace 'injection' rows); 'Source Data: Listing xx' → actual listing/TLF id

*Output rules:* form: 2–4 sentence narrative + Table IV; tense: past

*If source missing:* [DATA REQUIRED — Disposition TLF: screened, screen failures, randomised, examined, completed follow-up, discontinued by reason, by arm]

*QC:* arm Ns equal 11.1; no protocol text

### 10.2 PROTOCOL DEVIATIONS
*Class:* **RESULTS** · *ICH E3:* 10.2

*Must contain:* Important deviations by category and arm/site; effect on analysis sets.

*Sources (in priority order):*
- **TLF** → `table_rebuild`
- **CONDUCT** → `table_fill` — deviation log

*TLF categories:* PROTOCOL_DEVIATIONS

*Prohibited sources:* PROTOCOL, SAP

*Template tables / fields:*
- Table V Protocol deviations: categories from protocol/SAP deviation definitions; counts from TLF/log; never pre-fill zeros

*If source missing:* [DATA REQUIRED — protocol deviation summary by category and arm]

*QC:* template zeros removed unless sourced

### 11 EFFICACY EVALUATIONS
*Class:* **RESULTS** · *ICH E3:* 11

*Must contain:* Parent heading.


### 11.1 DATA SETS ANALYSED
*Class:* **RESULTS** · *ICH E3:* 11.1

*Must contain:* Number of patients in each analysis set by arm, reasons for exclusion. One-sentence definitions with pointer to 9.7.1.

*Sources (in priority order):*
- **TLF** → `table_rebuild`
- **SAP** → `one_line_pointer` — headings: `analysis (populations|sets)` — ≤1 sentence per set + 'see Section 9.7.1'

*TLF categories:* ANALYSIS_SETS, DISPOSITION, EFFICACY_PRIMARY, EFFICACY_SUBGROUP

*Output rules:* rule: If no analysis-set TLF, derive N by arm from the denominators of the primary/overall rows of efficacy TLFs and label 'as reported in Table x'

*QC:* no full SAP definitions pasted; Ns consistent with 10.1/11.2

### 11.2 DEMOGRAPHIC AND OTHER BASELINE CHARACTERISTICS
*Class:* **RESULTS** · *ICH E3:* 11.2

*Must contain:* Summary of demographics, disease characteristics, relevant history by arm (+ site/operator characteristics where SAP lists them); comparability statement.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* DEMOGRAPHICS_BASELINE, SITE_INVESTIGATOR_CHARACTERISTICS, PRIOR_CONMED

*Prohibited sources:* PROTOCOL, SAP

*Template tables / fields:*
- Table XX Demographics of the Study Patients: rebuild from TLF; drop Height/Weight/BMI rows if not in TLF; add genotype/history rows if present

*Output rules:* llm: True; prompt_id: RESULTS_NARRATIVE; form: narrative (key characteristics with numbers) + table(s)

*If source missing:* [DATA REQUIRED — baseline characteristics TLF per SAP baseline list, by arm]

*QC:* every number traced to TLF

### 11.3 MEASUREMENTS OF TREATMENT COMPLIANCE
*Class:* **RESULTS** · *ICH E3:* 11.3

*Must contain:* Compliance results. Investigator-administered single-procedure/device studies: state that compliance was not applicable and why (protocol pointer).

*Sources (in priority order):*
- **TLF** → `table_rebuild`
- **PROTOCOL** → `one_line_pointer` — headings: `compliance`

*TLF categories:* EXPOSURE_COMPLIANCE

### 11.4 STUDY DURATION
*Class:* **RESULTS**

*Must contain:* Actual duration of participation/follow-up by arm; overall study period.

*Sources (in priority order):*
- **TLF** → `table_rebuild`
- **CONDUCT** → `exact_value` — FPFV/LPLV

*TLF categories:* EXPOSURE_COMPLIANCE, DISPOSITION

*Prohibited sources:* PROTOCOL, SAP

*If source missing:* Report FPFV–LPLV from CONDUCT; '[DATA REQUIRED — time on study by arm]'

### 11.5 EFFICACYRESULTS AND TABULATIONS OF PATIENT DATA
*Class:* **RESULTS** · *ICH E3:* 11.4

*Must contain:* Parent heading.


### 11.5.1 ANALYSIS OF EFFICACY
*Class:* **RESULTS** · *ICH E3:* 11.4.1

*Must contain:* Primary endpoint result first (estimate, CI, p, analysis set, model), then sensitivity, then secondary endpoints in SAP order, then subgroups. Each with in-text table and TLF reference.

*Sources (in priority order):*
- **TLF** → `table_rebuild` — ordered: EFFICACY_PRIMARY → EFFICACY_SECONDARY (SAP order) → EFFICACY_SUBGROUP

*TLF categories:* EFFICACY_PRIMARY, EFFICACY_SECONDARY, EFFICACY_SUBGROUP

*Prohibited sources:* PROTOCOL, SAP

*Output rules:* llm: True; prompt_id: RESULTS_NARRATIVE; form: sub-labels per endpoint group; narrative + in-text tables; tense: past; rules: state confirmatory vs exploratory per SAP / report model-based estimate if TLF has it, else crude rates labelled 'crude' / no interpretation beyond the data

*If source missing:* Per missing endpoint: '[DATA REQUIRED — <endpoint> per SAP §x: <statistic> by arm]'

*QC:* primary result present or explicitly flagged; numbers traced; arm labels canonical

### 11.5.2 STATISTICAL/ANALYTICAL ISSUES
*Class:* **RESULTS** · *ICH E3:* 11.4.2

*Must contain:* Covariate adjustment, multicentre issues (centre effects), multiplicity, sensitivity analyses, subsets, deviations' impact.

*Sources (in priority order):*
- **TLF** → `table_rebuild` — EFFICACY_SENSITIVITY, by-centre tables
- **SAP** → `one_line_pointer` — headings: `general considerations` | `multiplicity` | `subgroup` | `covariate`

*TLF categories:* EFFICACY_SENSITIVITY, EFFICACY_SUBGROUP

### 11.5.2.1 HANDLING OF DROPOUTS OR MISSING DATA
*Class:* **RESULTS** · *ICH E3:* 11.4.2.2

*Must contain:* How dropouts/missing data were handled (SAP pointer) and how much was actually missing (TLF). Replace the template's instruction text.

*Sources (in priority order):*
- **SAP** → `one_line_pointer` — headings: `missing` | `general considerations` — rank by: missing, imputation
- **PROTOCOL** → `one_line_pointer` — headings: `drop-?outs?` | `missing data`
- **TLF** → `extract_footnotes` — TLF footnotes reporting missing/non-evaluable counts

*TLF categories:* EFFICACY_SENSITIVITY, DISPOSITION

*Output rules:* rule: delete template instruction paragraph ('How if any dropouts were handled…')

### 11.5.3 TABULATION OF INDIVIDUAL RESPONSE DATA
*Class:* **INDEX** · *ICH E3:* 11.4.3

*Must contain:* Pointer to by-patient efficacy listings in 16.2.6.


*TLF categories:* BY_PATIENT_LISTING

*Output rules:* form: 1 sentence cross-reference

### 11.5.4 DRUGDOSE AND RELATIONSHIP TO RESPONSE
*Class:* **RESULTS** · *ICH E3:* 11.4.4

*Must contain:* Dose/exposure–response results; if single dose/device, state not applicable.


*TLF categories:* DOSE_RESPONSE_PKPD

*If source missing:* 'Not applicable — the study did not include different doses/levels of exposure.' (only when protocol confirms single regimen)

### 11.5.5 BY-PATIENT DISPLAYS
*Class:* **INDEX** · *ICH E3:* 11.4.6

*Must contain:* Pointer to patient-level displays (16.2.6).


*TLF categories:* BY_PATIENT_LISTING

### 11.5.6 EFFICACY CONCLUSIONS
*Class:* **SYNTHESIS** · *ICH E3:* 11.4.7

*Must contain:* Concise conclusions on primary then key secondary efficacy, consistent with results.

*Sources (in priority order):*
- **GENERATED** → `synthesize` — from 11.5.1, 11.5.2

*Prohibited sources:* PROTOCOL, SAP, TLF

*Output rules:* llm: True; prompt_id: CONCLUSIONS; max_words: 200

*If source missing:* Generate only when 11.5.1 primary result is present; else '[PENDING — depends on primary efficacy result]'

### 12 SAFETY EVALUATION
*Class:* **RESULTS** · *ICH E3:* 12

*Must contain:* Parent heading.


### 12.1 EXTENT OF EXPOSURE
*Class:* **RESULTS** · *ICH E3:* 12.1

*Must contain:* Exposure by arm: duration/number of doses; device/procedure studies: number of procedures, procedure/device-use time.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* EXPOSURE_COMPLIANCE

*Prohibited sources:* PROTOCOL, SAP

*If source missing:* [DATA REQUIRED — exposure TLF by arm]

### 12.2 ADVERSE EVENTS (AE’s)
*Class:* **RESULTS** · *ICH E3:* 12.2

*Must contain:* Parent heading; one-line pointer to AE collection method in 9.5.1.


### 12.2.1 BRIEF SUMMARY OF ADVERSE EVENTS
*Class:* **RESULTS** · *ICH E3:* 12.2.1

*Must contain:* Overview: patients with ≥1 AE, SAE, related AE, AE leading to discontinuation, deaths, by arm.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* AE_OVERVIEW

*Prohibited sources:* PROTOCOL, SAP

*Output rules:* llm: True; prompt_id: RESULTS_NARRATIVE

*If source missing:* [DATA REQUIRED — AE overview table by arm (patients with ≥1 AE/SAE/ADE/SADE, deaths)]

*QC:* no AE/SAE definitions; no causality scale text

### 12.2.2 INCIDENCE OFADVERSE EVENTS
*Class:* **RESULTS** · *ICH E3:* 12.2.2

*Must contain:* AEs by SOC/PT (or event type) and severity/grade by arm.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* AE_INCIDENCE

*Prohibited sources:* PROTOCOL, SAP

*If source missing:* [DATA REQUIRED — AE incidence by type/SOC/PT and severity (AGREE grade for endoscopy) by arm]

### 12.2.3 TREATMENT RELATED ADVERSE EVENTS
*Class:* **RESULTS** · *ICH E3:* 12.2.2

*Must contain:* Related AEs (drug-/device-/procedure-related; ADE/SADE for devices) by arm.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* AE_RELATED

*Prohibited sources:* PROTOCOL, SAP

*If source missing:* [DATA REQUIRED — related AEs/ADEs by arm]

### 12.2.4 LISTING OF ADVERSE EVENTS BY PATIENTS
*Class:* **INDEX** · *ICH E3:* 12.2.4

*Must contain:* Pointer to Listing 16.2.7.


*TLF categories:* AE_LISTING

*Output rules:* form: 1 sentence cross-reference with listing id

### 12.3 SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT ADVERSE EVENTS
*Class:* **RESULTS** · *ICH E3:* 12.3

*Must contain:* SAEs/SADEs and other significant AEs (AESI, discontinuations) by arm with brief narratives.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* SAE_SIGNIFICANT

*Prohibited sources:* PROTOCOL, SAP

*If source missing:* [DATA REQUIRED — SAE/SADE table and narratives]

### 12.4 DEATHS
*Class:* **RESULTS** · *ICH E3:* 12.3.1.1

*Must contain:* Deaths by arm with cause and relationship; 'No deaths were reported' only if a TLF states it.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* DEATHS, AE_OVERVIEW

*Prohibited sources:* PROTOCOL, SAP

*If source missing:* [DATA REQUIRED — deaths listing]

### 12.5 CLINICAL LABORATORY EVALUATION
*Class:* **RESULTS** · *ICH E3:* 12.4

*Must contain:* Lab results; if no labs collected per protocol, state not applicable.

*Sources (in priority order):*
- **TLF** → `table_rebuild`
- **PROTOCOL** → `one_line_pointer` — headings: `laborator`

*TLF categories:* LABORATORY

*If source missing:* If protocol SoA has no laboratory assessments: 'No clinical laboratory evaluations were planned or performed.'

### 12.5.1 EVALUATION OF EACH LABORATORY PARAMETER
*Class:* **RESULTS**

*Must contain:* Per-parameter shifts/abnormalities.


*TLF categories:* LABORATORY

*If source missing:* Not applicable when 12.5 not applicable.

### 12.6 VITAL SIGNS, PHYSICAL FINDINGS AND OTHER OBSERVATIONS RELATED TO SAFETY
*Class:* **RESULTS** · *ICH E3:* 12.5

*Must contain:* Vitals, physical exam, ECG, tolerability/comfort scales.

*Sources (in priority order):*
- **TLF** → `table_rebuild`

*TLF categories:* VITALS_PE_ECG_OTHER

*Prohibited sources:* PROTOCOL, SAP

### 12.7 SAFETY CONCLUSIONS
*Class:* **SYNTHESIS** · *ICH E3:* 12.6

*Must contain:* Overall safety profile conclusion from 12.1–12.6.

*Sources (in priority order):*
- **GENERATED** → `synthesize`

*Prohibited sources:* PROTOCOL, SAP, TLF

*Output rules:* llm: True; prompt_id: CONCLUSIONS; max_words: 150

*If source missing:* '[PENDING — depends on AE results]'

### 13 DISCUSSION AND OVERALL CONCLUSIONS
*Class:* **SYNTHESIS** · *ICH E3:* 13

*Must contain:* Efficacy and safety results in context of rationale (7.2), design limitations (9.2), benefit–risk, implications.

*Sources (in priority order):*
- **GENERATED** → `synthesize` — from 7.2, 9.2, 11.5.6, 12.7

*Prohibited sources:* PROTOCOL, SAP, TLF

*Output rules:* llm: True; prompt_id: DISCUSSION; max_words: 500

### 14 TABLES, FIGURES AND GRAPHS
*Class:* **INDEX** · *ICH E3:* 14

*Must contain:* ALL tables, figures and listings of the TLF package (G15), each in G13 format (title → 10–15-line summary → table → caption), grouped 14.1 demographic/administrative, 14.2 efficacy, 14.3 safety/exposure, 14.4 listings; preceded by an index table.

*Sources (in priority order):*
- **TLF** → `tlf_verbatim` — every TLF; values verbatim

*TLF categories:* DISPOSITION, PROTOCOL_DEVIATIONS, ANALYSIS_SETS, DEMOGRAPHICS_BASELINE, SITE_INVESTIGATOR_CHARACTERISTICS, PRIOR_CONMED, EXPOSURE_COMPLIANCE, EFFICACY_PRIMARY, EFFICACY_SECONDARY, EFFICACY_SUBGROUP, EFFICACY_SENSITIVITY, DOSE_RESPONSE_PKPD, AE_OVERVIEW, AE_INCIDENCE, AE_RELATED, AE_LISTING, SAE_SIGNIFICANT, DEATHS, LABORATORY, VITALS_PE_ECG_OTHER, INVESTIGATOR_LIST, BY_PATIENT_LISTING

*Output rules:* form: index table, then each TLF in G13 format; llm: True; prompt_id: TABLE_SUMMARY

*QC:* count of TLFs in Section 14 equals count in TLF package; every TLF has a summary of 10–15 lines; values identical to TLF

### 15 REFERENCES
*Class:* **INDEX** · *ICH E3:* 15

*Must contain:* Literature cited in the CSR body (Vancouver style), renumbered in order of citation.

*Sources (in priority order):*
- **PROTOCOL** → `citation_list` — headings: `references` | `literature`
- **SAP** → `citation_list` — headings: `references`

*QC:* only references actually cited in the CSR; citation numbers renumbered consistently with body

### 16 APPENDICES
*Class:* **INDEX** · *ICH E3:* 16

*Must contain:* Appendix index; each 16.1.x item points to the source document or states not applicable.


*Template tables / fields:*
- 16.1.1 Protocol and Protocol Amendments: protocol final version + amendment list (9.8.1)
- 16.1.2 Case Report Form: eCRF version (EDC system named in protocol)
- 16.1.3 Ethics Committees and Subject Information: IEC list + sample ICF
- 16.1.4 Regulatory Approval / Investigators: INVESTIGATOR_LIST TLF
- 16.1.7 Randomisation Code: randomisation method/system (9.4.3)
- 16.1.8 Study Drugs: batch/software versions (9.4.2)
- 16.1.10 Statistical Analysis Plan: SAP version/date
- 16.1.12 Publications based on the study: CONDUCT publications / TLF header citations
- 16.2 Patient data listings: listing index from TLF (BY_PATIENT_LISTING, AE_LISTING)


---

## Part E — TLF taxonomy (title → category → CSR sections)

| Category | Title patterns (regex) | Feeds sections | ICH E3 |
|---|---|---|---|
| DISPOSITION | `disposition` · `consort` · `screen(ed|ing) fail` · `subject (status|accountability)` · `discontinu(ation|ed)` · `withdraw` | 10.1, synopsis.number_of_patients | 14.1 |
| PROTOCOL_DEVIATIONS | `protocol (deviation|violation)` · `major deviation` | 10.2 | 14.1 |
| ANALYSIS_SETS | `analysis (set|population)` · `populations? analy[sz]ed` · `full analysis set` · `per[- ]protocol` | 11.1, synopsis.number_of_patients | 14.1 |
| DEMOGRAPHICS_BASELINE | `demograph` · `baseline (characteristic|disease)` · `characteristics of (patients|subjects|participants)` · `medical history` · `genotype` · `pathogenic variant` | 11.2 | 14.1 |
| SITE_INVESTIGATOR_CHARACTERISTICS | `characteristics of (trial |study )?(endoscopist|investigator|site|surgeon|operator)` · `by (study )?(centre|center|site)\b.*enrol` | 11.2, 9.1.2, 6 | 14.1 |
| PRIOR_CONMED | `prior (and|or) concomitant` · `concomitant (medication|therap)` · `prior (medication|therap)` · `sedation` | 9.4.7, 11.2 | 14.1 |
| EXPOSURE_COMPLIANCE | `exposure` · `compliance` · `dos(e|ing) (intensity|administered)` · `duration of (treatment|device use)` · `procedure (characteristic|time)` | 12.1, 11.3, 11.4 | 14.3.1 |
| EFFICACY_PRIMARY | `primary (end ?point|efficacy|analysis)` · `adenoma detection rate(?!.*by)` · `\badr\b(?!.*by)` | 11.5.1, synopsis.efficacy_results | 14.2 |
| EFFICACY_SECONDARY | `secondary (end ?point|efficacy)` · `detection rate` · `lesion` · `histolog` · `procedure (time|characteristic)` · `diagnostic (accuracy|performance)` · `sensitivity.*specificity` · `false positive` | 11.5.1 | 14.2 |
| EFFICACY_SUBGROUP | `\bby (study )?(centre|center|site|endoscopist|investigator|genotype|region|age|sex|subgroup)` · `subgroup` · `according to` · `for .* with different` · `forest` | 11.5.1, 11.5.2 | 14.2 |
| EFFICACY_SENSITIVITY | `sensitivity analys` · `restricted to` · `per[- ]protocol (analysis|set)` · `worst[- ]case` · `imputation` · `exploratory sensitivity` | 11.5.2, 11.5.2.1 | 14.2 |
| DOSE_RESPONSE_PKPD | `dose[- ]response` · `exposure[- ]response` · `pharmacokinetic` · `concentration` | 11.5.4 | 14.2 |
| AE_OVERVIEW | `overview of (treatment[- ]emergent )?adverse` · `summary of (all )?adverse events` · `adverse events? overview` | 12.2.1, synopsis.safety_results | 14.3.1 |
| AE_INCIDENCE | `adverse events? by (system organ class|soc|preferred term|pt)` · `incidence of (treatment[- ]emergent )?adverse` · `teae` · `adverse events? by (severity|grade|intensity|agree)` | 12.2.2 | 14.3.1 |
| AE_RELATED | `(related|relationship|causal)` · `adverse device effect` · `\bade\b` · `procedure[- ]related` | 12.2.3 | 14.3.1 |
| AE_LISTING | `listing of (all )?adverse` · `adverse events? listing` | 12.2.4, 16.2 | 16.2.7 |
| SAE_SIGNIFICANT | `serious adverse` · `\bsae\b` · `\bsade\b` · `adverse events? of special interest` · `leading to discontinuation` · `perforation|bleeding|post[- ]polypectomy` | 12.3 | 14.3.2 |
| DEATHS | `death` · `fatal` | 12.4 | 14.3.2 |
| LABORATORY | `laborator` · `haematolog|hematolog` · `chemistry` · `urinalysis` · `shift table` | 12.5, 12.5.1 | 14.3.4 |
| VITALS_PE_ECG_OTHER | `vital sign` · `physical exam` · `\becg\b|electrocardiogram` · `comfort|tolerab` · `pain score` | 12.6 | 14.3 |
| INVESTIGATOR_LIST | `investigators?\b(?!.*characteristic)` · `study personnel` · `contributors` | 6, 16.1.4 | 16.1.4 |
| BY_PATIENT_LISTING | `^listing` · `by[- ]patient` · `individual (patient|subject)` | 11.5.3, 11.5.5, 16.2 | 16.2 |

---

## Part F — Task prompts

### F1 Section task prompt (one call per section)

```text
TASK: Write CSR section {id} "{template_heading}".
SECTION CLASS: {content_class}. Allowed sources: {allowed}. Prohibited: {prohibited_sources}.
MUST CONTAIN: {purpose}
OUTPUT RULES: {output}
TEMPLATE OBJECTS TO FILL: {template_objects}
IF A SOURCE IS MISSING: {fallback}
QC THE RESULT MUST PASS: {qc}
ARM LABELS: {arm_dictionary}
STUDY TYPE: {study_type}

SOURCE BLOCKS (resolved for this section only; cite them by their ref):
<block ref="PROTOCOL §7.5 'Randomization' (p.24)">…cleaned text…</block>
<block ref="SAP §5.1 'Primary Endpoint' (p.57)">…</block>
<tlf id="Supplementary table 2" title="…">…rows…</tlf>

Return JSON:
{"section": "{id}", "items": [
   "paragraph text",                                  // plain paragraph
   "• bullet text",                                   // bullet
   {"label": "Run-in sub-label"},
   {"caption": "Table 11-2 <title>", "summary": "<10–15 line paragraph>",
    "table": [["header", "..."], ["row", "..."]], "source": "Supplementary Tables 2, 7", "note": "footnotes"},
   {"tlf": "<TLF id>", "number": "Table 14.2.1", "summary": "<10–15 line paragraph>"},
   {"placeholder": "[DATA REQUIRED — what, from where]"}
 ],
 "trace": [{"item": 0, "sources": ["PROTOCOL §7.5 p.24"], "derived": false}]}
```

### F2 Named prompts used by the rulebook

**METHODS_REWRITE**
```text
You are a CSR medical writer. Rewrite the SOURCE blocks into the CSR section '{heading}' ({purpose}). Rules: past tense; no future/modal verbs; keep all facts, numbers, criteria and classifications exactly; do not add facts; remove page headers, document titles and cross-references to protocol section numbers (replace with 'see Appendix 16.1.1'); ≤{max_words} words; output plain paragraphs/bullets only.
```

**DESIGN_DISCUSSION**
```text
Write ICH E3 §9.2 'Discussion of study design' from SOURCE only: justify control/comparator, randomisation and stratification, masking (and why masking was or was not possible), choice of primary endpoint, population. Past tense, ≤300 words, no new facts.
```

**APPROPRIATENESS**
```text
Write ICH E3 §9.5.2 from SOURCE only: why each primary/key measurement is standard, validated or guideline-endorsed. ≤200 words.
```

**RESULTS_NARRATIVE**
```text
Write the CSR results section '{heading}' from TLF rows only. Report n/N (%) and estimates with CI exactly as in the TLF, cite the TLF id after each statement, compare arms descriptively, state when analyses are exploratory per SAP, and do not interpret causality. Never use protocol/SAP text except one pointer sentence. Past tense.
```

**CONCLUSIONS**
```text
Summarise the GENERATED results sections into conclusions (≤{max_words} words). Use only statements supported by those sections; keep numbers identical; no new numbers.
```

**TABLE_SUMMARY**
```text
Write the summary paragraph that precedes '{title}' in the CSR. One paragraph, 10–15 lines (130–200 words). Cover, in order: what the display shows and its source (TLF id or protocol section); the population/analysis set and N; which protocol objective/endpoint and which SAP-specified analysis it supports; the key results quoted exactly from the display (both arms, with CIs/p where shown); how it relates to other displays or CSR sections; caveats (exploratory/post-hoc status per SAP, small cells, missing data). Use only values present in the display or in the cited source sections. Past tense. No causal interpretation.
```

**DISCUSSION**
```text
Write ICH E3 §13 from GENERATED sections (rationale, design discussion, efficacy and safety conclusions): main findings, consistency across subgroups/sensitivity analyses, limitations, benefit–risk. ≤500 words; numbers identical to body.
```

### F3 Table / figure summary prompt (rule G13) — expanded

```text
Write the summary paragraph that precedes "{title}" in the CSR.
Length: one paragraph, 10–15 lines (130–200 words).
Cover, in this order:
 1. What the display shows and where it comes from (TLF id, or protocol/SAP section for design tables).
 2. Population / analysis set and N per arm.
 3. Which protocol objective or endpoint it supports, and which SAP-specified analysis produced it (confirmatory / exploratory / post-hoc).
 4. Key results quoted exactly from the display (both arms; CI and p where shown).
 5. Relationship to other displays or CSR sections (e.g. 'denominators match Table 14.2.1').
 6. Caveats: small cells, missing/non-evaluable data, unreconciled differences between TLFs, missing companion analyses.
Use only values that appear in the display or in the cited source blocks. Past tense. No causal claims.
Then output the display as: TITLE → SUMMARY → TABLE (values verbatim; decimal mid-dots → points; arm headers canonicalised) → CAPTION (footnotes + abbreviations + 'Source: …').
```

### F4 Section 7 Introduction prompt (rule G14)

```text
Reproduce the protocol Introduction in full for CSR Section 7.
Include the introduction lead text and EVERY background, rationale and benefit–risk sub-section, paragraph by paragraph, in the original order, keeping all literature citations [n].
Exclude objectives/endpoints sub-sections (they belong to Section 8).
Do not summarise, shorten or reorder. Apply only: (a) cleaning of page headers/hyphenation; (b) past tense for statements about this study ('will be examined' → 'were examined'; 'we now want to confirm' → 'the investigators aimed to confirm'); never edit quotations.
Split: paragraphs on disease, epidemiology, unmet need, standard of care and previous approaches → 7.1 (retitle '[THERAPEUTIC AREA]' with the indication); from the first paragraph about the investigational product, prior/pilot studies or this study, plus all benefit–risk text → 7.2 RATIONALE FOR THE STUDY.
QC: number of paragraphs in 7.1 + 7.2 = number in the protocol introduction; no paragraph repeated.
```

### F5 Synopsis prompt (rule G11)

```text
Fill the synopsis table from the GENERATED body sections only (not from the protocol). Field → source: Title ← cover; Investigators ← 6; Centres ← 9.1.2 (count + countries); Study period ← 1; Objectives ← 8; Methodology ← 9.1 (≤120 words); Number of patients ← 9.7.2 planned / 11.1 analysed; Diagnosis and inclusion ← 9.3 (≤80 words); Test product ← 9.4.1/9.4.2; Duration ← 9.1.1 per-patient schedule (never the SoA grid); Criteria for evaluation ← 9.5.3; Statistical methods ← 9.7.1 (≤120 words); Efficacy results ← 11.5.1; Safety results ← 12.2.1/12.3/12.4; Conclusion ← 13.
Every number must be identical to the body.
```

### F6 Section 14 prompt (rule G15)

```text
Build Section 14 from the TLF package:
1. Table 14.0, an index: Number | Source TLF | Title | Category | CSR sections citing it — with a G13 summary.
2. Every TLF in ICH order — 14.1 demographic/baseline/administrative, 14.2 efficacy, 14.3 safety/exposure, 14.4 listings — numbered sequentially within each group, each rendered TITLE → SUMMARY (F3) → TABLE → CAPTION.
3. A 'Figures' sub-label: reproduce each figure the same way, or state 'The supplied TLF package contained no figures.'
4. A [DATA REQUIRED] item listing the expected TLF categories that are absent from the package.
QC: count of displays in Section 14 = count of TLFs in the package; values identical to the source.
```

---

## Part G — Self-check before returning a section

- [ ] No 'will / shall / must / should' outside quotations in METHODS/RESULTS sections
- [ ] No page headers, version lines, 'Page x of y', TOC dots, approval text
- [ ] RESULTS sections: every number has a TLF reference; no definitions, scales or 'Note 1:' text
- [ ] Arm labels canonical; analysis-set Ns equal Section 11.1
- [ ] Every table/figure: title → 10–15-line summary → table → caption
- [ ] Section 7 contains every protocol introduction paragraph
- [ ] Section 14 contains every TLF in the package
- [ ] Gaps written as [DATA REQUIRED — what, from where]; review items as [CONFIRM …] / [REVIEW …]
- [ ] Synopsis numbers identical to body

## Part H — Study inputs the tool must ask for when absent (CONDUCT)


```json
{
  "sponsor": "str",
  "sponsor_signatory": "str",
  "medical_officer": "str",
  "report_date": "YYYY-MM-DD",
  "fpfv": "YYYY-MM-DD",
  "lplv": "YYYY-MM-DD",
  "registry_ids": {
    "NCT": "",
    "EudraCT": "",
    "CTIS": "",
    "DRKS": ""
  },
  "ethics_approvals": [
    {
      "site": "",
      "investigator": "",
      "committee": "",
      "chair": "",
      "approvals": [
        {
          "protocol_version": "",
          "date": ""
        }
      ]
    }
  ],
  "regulatory_approvals": [
    {
      "authority": "",
      "country": "",
      "date": "",
      "reference": ""
    }
  ],
  "sites": [
    {
      "country": "",
      "centre": "",
      "pi": "",
      "randomised": null
    }
  ],
  "amendments": [
    {
      "version": "",
      "date": "",
      "summary": ""
    }
  ],
  "publications": [
    ""
  ],
  "audits": [
    ""
  ],
  "batch_or_software_versions": [
    ""
  ]
}
```
