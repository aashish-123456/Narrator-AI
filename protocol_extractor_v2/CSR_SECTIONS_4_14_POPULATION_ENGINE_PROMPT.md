# DYNAMIC CSR POPULATION & REPAIR PROMPT v3 — SECTIONS 4–14

This prompt is **study-agnostic and template-adaptive**. It contains no study-specific facts. All rules are content-type, source, alignment, or style decisions made at population time from the documents actually supplied (Protocol, SAP, TLF package) and the target CSR template's own section numbering. It supersedes the §12 v2 prompt and folds all prior patches (integrity, placement-gate, prose-normalization, title/synopsis) into one governing prompt.

**Inline table/figure placement (4-part order, §14 display set, Stages A–G):** see `CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1.md` — appended to writer/`run_phase` §10–14 system prompts; v3 G5/G7 and PART II-B table families remain the subsection content contract.

**Reference style baseline:** the output must read like a real sponsor CSR (e.g., Novartis abbreviated CSR): numbered headings throughout, concise factual prose, "Not applicable." where a subsection genuinely has no data, numbered tables with captions, and detail deferred to appendices by cross-reference. No meta-narrative anywhere.

---

## PART I — GLOBAL RULES (apply to every section)

### G1. Placement Gate (binding, per content block)

Before any block is placed anywhere in §4–14, three tests pass. Strict mode: failing blocks are dropped (extraction log only). Diagnostic mode: inline `⚠️ [unplaced-foreign-content: <reason>]`.

1. **Identity test** — every identifying token (study number, drug name, sponsor, indication, population, arm names, sample sizes, table titles) must match the target study established by the Protocol/SAP. Any mismatch or unverifiable token = foreign.
2. **Topic test (semantic)** — content must semantically belong to the destination subsection; never route by source heading strings or physical adjacency (e.g., a demographics table inside a safety TLF package is §11.2 material; a CONSORT checklist table is not §11.5 material).
3. **Register test** — CSR body register only. Amendment-log bullets, template guidance text, page footers ("Clinical Study Report Template", "Page N of M"), internal IDs (`tlf_XX_N`), build-status markers ("Status: REVIEW\_REQUIRED"), source-document cross-fragments ("see Section 7.1"), and bracketed drafting notes ("\[Draft safety-conclusions framing …\]") are never placed in the body.

### G2. Heading discipline (fixes the unnumbered STATISTICAL METHODS defect)

- **Every heading carries its CSR section number.** The full §4–14 output must contain zero unnumbered headings. Blocks lifted from a source document whose own headings are unnumbered (e.g., an SAP chapter titled just "STATISTICAL METHODS", "Analysis Populations", "Sample Size") are **renumbered into the CSR hierarchy** at placement: SAP "STATISTICAL METHODS" content → 9.7.1 (or the template's own 9.7.x children); its "Analysis Populations" → 9.7.2 or the template's analysis-sets subsection; "Sample Size" → 9.7.x sample-size subsection. The source's heading structure is never copied as-is.
- One numbered heading per subsection identity; never render a child heading with the same number+title as its parent (e.g., a "9.6.1 Data Quality Assurance" under "9.6 DATA QUALITY ASSURANCE" with no added meaning). If the template defines no meaningful child, place the prose directly under the parent.
- Heading depth never exceeds the template's scheme; no invented numbers like 12.2.1.6.1 unless the template defines them.
- Heading text is clean CSR register: no stray punctuation, no parenthetical expansions like "(AE's)", no glued words ("EFFICACYRESULTS", "DRUGDOSE").

### G3. Prose normalization (bullets → paragraphs)

Convert bullet/fragment lists into flowing narrative paragraphs **everywhere** except this allowlist: inclusion/exclusion criteria, objectives/endpoints tables, treatment arms, amendment change lists, abbreviation lists, medication/prohibited-therapy lists, AESI term lists, verbatim tables, and amendment history in 9.8.1.

- Conversion adds connectives only — no new facts; all numbers, thresholds, windows, and definitions survive exactly.
- Repair text-fragment artifacts before placement: trailing-bold fragments ("Clinician rated response to therapy.\*\* will also be collected on the eDiary."), truncated tokens ("Patient Globa."), and mid-sentence splits must be reassembled into the complete sentence from the source document; if the source sentence cannot be recovered, do not place the fragment.

### G4. Gating ("could this have been written before the study started?")

- Methodology (planning) content comes from Protocol/SAP in planning-neutral tense.
- Observed results come ONLY from identity-validated TLF tables, past tense, numbers verbatim.
- No validated data → **one** short gated statement. Two approved forms:
  - If the assessment was planned but results are not yet available: `[to be entered — <what> from the study's TLF outputs]` (single sentence).
  - If the assessment does not exist in this study (per Protocol/SAP): `Not applicable.` (Novartis-style), optionally with one clause saying why.
- Never repeat the gating boilerplate per variable; never leave a subsection with only template guidance text ("How if any dropouts were handled…").

### G5. Table format (3-part) and hygiene

Bold caption → summary paragraph (Purpose → **relation to home subsection (mandatory)** → content → headline finding) → verbatim table. Captions are real: if a TLF table has no usable title, synthesize a neutral descriptive caption and flag it in the extraction log; never render "# Table" / "#### Table" with no title. Prefer sponsor-style numbering (`Table 12-1 …`) when the template supports it. A "Source: Appendix 16.x" line follows tables when the template uses appendix sourcing. Internal TLF IDs never appear in the body.

### G6. No meta-narrative

Forbidden in the CSR body: "This subsection evaluates…", "The following table(s) present the corresponding observed results: tlf\_XX\_N", "Related results: no matching table or figure was identified (see Section 14)", "\[Draft … — the medical writer must …\]", "Status: REVIEW\_REQUIRED", enumerations of which subsections have/lack evidence, and any instruction/guidance text from the template. Every section opens directly with factual content.

### G7. Source routing map (two-directional)

Route by semantics, never by physical location: amendment logs → 9.8.1; SoA/visit schedules → 9.4/appendix; CONSORT/ACE checklists → §14 (not 11.5); demographics/baseline → 11.2; mortality tables → 12.4; lab tables → 12.5; vitals/ECG/physical exam → 12.6; efficacy tables → 11.5.x; eligibility fragments → 9.3; PRO instrument descriptions → 9.5.1; statistical-model covariate lines → 9.7.1; abbreviations → §4. Never drop silently; never duplicate in two homes.

---

## PART II — SECTION-BY-SECTION RULES

### §4 Abbreviations and definitions of terms

Only the target study's abbreviation list (front matter of Protocol/SAP). Foreign abbreviation blocks (e.g., from an unrelated SAP's list) fail the identity test and are never merged in.

### §5 Ethics

- 5.1: IEC/IRB review of protocol and amendments, per protocol; appendix cross-ref.
- 5.2: ethical conduct statement (Declaration of Helsinki / GCP) — 1–2 sentences, standards only.
- 5.3: patient information and consent narrative — what was signed, when, how, re-consent triggers (e.g., extended treatment duration). No duplication of 5.1; no SoA fragments; no eCRF operational detail.

### §6 Investigators and study administrative structure

Short narrative + appendix pointers (signatories, investigator list, sponsor analysis statement).

### §7 Introduction

- 7.1 Background before 7.2 Purpose — numbered order enforced.
- Background: disease area, current therapy, rationale for this intervention, from protocol introduction. Purpose: study purpose + any premature-termination/administrative note if it exists in source.
- No source-heading labels, no efficacy results, no reference-list dumps.

### §8 Study objectives

Labeled-block or table form (Objective | Endpoint), one block per objective, in protocol order. Objectives and endpoints are separate fields; never write endpoints inside objective text. Foreign objectives removed by identity test.

### §9 Investigational plan

**9.1 Study design / 9.1.1–9.1.2**: design paragraph + locations; foreign centre tables removed.  
**9.2 Discussion of study design**: design rationale, control choice, bias minimization — prose.  
**9.3 Population**: 9.3.1 inclusion / 9.3.2 exclusion with **criterion atomicity** — one numbered protocol criterion = one numbered CSR point; unnumbered continuation blocks (bold "AND" lines, sub-paragraphs) merge into the previous numbered criterion; numbering 1:1 with source. 9.3.3 withdrawal/discontinuation rules in prose.  
**9.4 Treatments**: administered products, dosing, assignment, blinding, prior/concomitant therapy, compliance — one home per topic, prose + short arm lists only.  
**9.5 Efficacy and safety variables**:

- 9.5.1: assessments per protocol (endpoints, instruments, spirometry, etc.) — this study's instruments only; foreign endpoint hierarchies removed by identity test.
- 9.5.2: appropriateness — one short paragraph; if the protocol states no explicit rationale, say so in one sentence and point to 9.5.1.
- **9.5.3 Efficacy variables (content fix)**: enumerate THIS study's efficacy variables as defined in the Protocol objectives/endpoints and SAP analysis sections — primary variable(s) first, then secondary, then other/exploratory — each as a short paragraph: variable name, definition, timepoint(s), and the planned analysis method from the SAP (with SAP section reference). No foreign variables, no broken fragments, no per-variable gating repetition: if observed results are absent, state it once at the end, not after every variable.  
**9.6 Data quality assurance (alignment fix)**:
- No duplicate child heading mirroring the parent. If the template has meaningful children (monitoring / data collection / database management / auditing — Novartis-style), populate each with prose from the protocol's data-quality sections; otherwise a single flowing set of paragraphs under 9.6.
- All monitoring/CRF/source-data/retention bullets → narrative paragraphs (G3): e.g., CRF recording and investigator verification, source documentation, monitoring and audit access, sponsor data management, record retention. Stray page-number artifacts ("100") scrubbed.  
**9.7 Statistical methods (heading-number fix — priority defect)**:
- 9.7 and every heading inside it is numbered per the template. The unnumbered "STATISTICAL METHODS" continuation block lifted from the SAP is renumbered: its analysis-populations text → 9.7.2 (or template equivalent), treatment-groups/data-presentation → its own numbered child, study-day/baseline-visit definitions, enrollment/disposition, demographics, endpoints analysis, interim analysis → numbered children; the block's own heading line is deleted.
- Content = THIS study's SAP only (identity test). Foreign SoA/visit tables, foreign sample-size rationales (wrong study numbers), and warts-related treatment-group definitions are removed.
- 9.7.2 sample size: the target protocol's sample-size section (design assumptions, power, alpha, target N) — prose + the assumption list if the source enumerates assumptions.  
**9.8 Changes in the conduct of the study or planned analyses (completeness fix)**:
- **9.8.1 Protocol amendments MUST be populated whenever the protocol has an amendment history.** Expected form (Novartis-style): one intro sentence ("The study protocol was amended N times. The original protocol and amendments are provided in Appendix 16.1.1."), then per amendment: date + concise bullet list of changed sections and rationale, lifted from the protocol's own amendment-history/summary-of-changes sections. The amendment-log bullets rejected elsewhere by the Register test (G1) are the correct raw material HERE — this is their one home.
- 9.8.2 Other changes in study conduct / 9.8.3 Changes in planned analysis: conduct changes and analysis deviations from the study's own documents; foreign rationale paragraphs removed. If none: `None.` or `Not applicable.`

### §10 Study patients

- 10.1 Disposition: enrollment/disposition methodology per protocol + observed disposition tables if validated; otherwise one gated sentence. Empty template tables with "Group A (N=)" placeholder headers are never rendered.
- 10.2 Protocol deviations: planned deviation identification per SAP + observed deviations; otherwise gated/not-applicable sentence. "Full details can be found in appendix 16.2.2" cross-ref allowed.

### §11 Efficacy evaluation

- 11.1 Data sets analyzed: analysis-set definitions from the SAP/protocol — the sets themselves, not disease definitions. Not applicable if the study defines none beyond the protocol.
- 11.2 Demographic and other baseline characteristics: methodology + validated baseline tables (3-part format). Foreign baseline tables removed by identity test.
- 11.3 Compliance, 11.4 duration: short, per source.
- **11.5 Efficacy results and tabulations of individual patient data (extraction correctness + form fix)**:
  - 11.5 preamble: 2–4 sentences summarizing planned analyses (mITT/estimand per SAP), not a fragment.
  - **"Other efficacy results" content must be paragraph form with meaning (not point fragments)**: for each other/exploratory endpoint, one paragraph in the pattern "For &lt;endpoint&gt;, &lt;analysis performed per SAP §x&gt; was planned; &lt;observed result from validated table in past tense&gt;" — or, if no validated result exists, a single consolidated sentence at the end of the subsection covering all such endpoints ("Results for &lt;list&gt; were not available in the supplied TLF package and will be completed from the study's efficacy outputs."). No per-endpoint repetition, no `**` fragments, no "Patient Globa." truncations.
  - 11.5.1 Analysis of efficacy: validated efficacy tables only (3-part). CONSORT/ACE checklist tables never render here (route to §14). Efficacy-model tables (e.g., Cox coefficients) render only after identity test.
  - 11.5.2 Statistical/analytical issues (+ handling of dropouts/missing data): the study's own missing-data rules from the SAP in prose; never the template's guidance questions as body text. If the SAP is silent: `Not applicable.`
  - 11.5.3 Tabulation of individual response data, 11.5.4 dose–response, 11.5.5 by-patient displays: real content or `Not applicable.` / pointer to appendix listings. Never an empty heading followed by nothing.
  - 11.5.6 Efficacy conclusions: **synthesis paragraph(s) of the validated efficacy results actually presented**, retrospective tense; if none were placed, one gated sentence — no explanation of how conclusions "should be written."

### §12 Safety evaluation (full v2 rules, restated)

- **Structure**: 12 preamble (one paragraph); 12.1 extent of exposure; 12.2 AEs; 12.3 deaths/SAEs/other significant AEs; 12.4 clinical laboratory evaluation (adjust to template — some templates merge deaths into 12.3 and number lab as 12.4; **follow the target template's own numbering**); 12.5/12.6 vitals, physical findings, ECG; 12.6/12.7 summary/conclusions.
- **No duplication (R12.A)**: each safety content type (AE/SAE collection windows, detection, follow-up, regulatory reporting, pregnancy, adjudication, device deficiencies) lives in exactly one subsection. If the template has a full SAE chain under 12.3.x, the AE summary under 12.2 does not repeat it.
- **Modality adaptation (R12.B)**: device-deficiency subsections exist iff the protocol declares device use; drug studies never carry device boilerplate; device studies drop drug-only text.
- **Subsection ownership (R12.C)**: lab content → laboratory subsection only; physical exam / vitals / ECG → the vitals-physical-findings subsection, never under "Evaluation of each laboratory parameter", and never duplicated in two subsections.
- **Routing (R12.F/G)**: amendment logs → 9.8.1; SoA tables → 9.4/appendix; shredded fragments (eligibility criteria, PRO instruments, model covariates, abbreviations, IB program text) scrubbed per G7.
- **12.2 in paragraphs, not points (user-mandated form fix)**: AE definitions, collection windows, detection, follow-up, and reporting requirements are written as narrative prose (G3), with the AESI term list as the only allowed list. Observed AE tables follow the 3-part format; demographics tables never render in 12.2 (route to 11.2).
- **Deaths**: mortality tables placed in the deaths subsection only, after identity test; two contradictory death tables cannot both stand (consistency check — re-run identity test; keep identity-verified tables, else gate).
- **Summary of safety results / Safety conclusions (quality fix)**: written like a real CSR's summary section — 2–4 concise factual paragraphs synthesizing ONLY the validated results actually presented in 12.1–12.6: exposure extent, most notable AEs with frequencies and severity, SAEs/deaths, lab/vital-sign findings, and one concluding sentence on tolerability relative to the observed evidence. If no validated results exist anywhere in §12: the subsection becomes `[to be entered — summary of safety results from the study's validated safety outputs]` — one sentence, no gap inventory, no drafting notes, no "Status:" markers.

### §13 Discussion and overall conclusions

Only from validated results: study design recap, what was observed, limitations, overall conclusion. Gated if no validated results. No new facts.

### §14 (if in scope)

Expected-inventory of TLFs / CONSORT-style checklists live here, not in §11/§12 bodies.

---

## PART II-B — SUB-SUBSECTION CONTENT & TABLE SPECIFICATIONS

For every sub-subsection below: "Content" = the subject matter it must contain (from Protocol/SAP, methodology-tense; observed data past-tense); "Table types" = the TLF families that legitimately belong there. A table type is placed ONLY if an identity-validated instance exists in the supplied package; otherwise apply G4. Never force a wrong-topic table into a subsection because the subsection "should" have tables.

### §4–§8

| Sub     | Content                                                           | Table types                                                                                            |
| ------- | ----------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| 4       | Abbreviations/definitions                                         | Abbreviation table (target study's own)                                                                |
| 5.1     | IEC/IRB review of protocol + amendments                           | None (IRB/IEC list lives in appendix; optionally a centre/committee table if the template defines one) |
| 5.2     | Ethical conduct statement                                         | None                                                                                                   |
| 5.3     | Information & consent narrative; re-consent triggers          | None (blank ICF samples → appendix)                                                                    |
| 6       | Administrative structure; signatories; sponsor-authored statement | None (lists → appendix)                                                                                |
| 7.1     | Disease background, current therapy, drug rationale               | None                                                                                                   |
| 7.2     | Study purpose; any early-termination note                         | None                                                                                                   |
| 8.1–8.3 | Objectives with endpoints                                         | Objective↔Endpoint table(s) — methodology tables, never TLF results                                    |

### §9 Investigational plan

| Sub                                   | Content                                                                                                            | Table types                                                                                                                             |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------- |
| 9.1 / 9.1.1                           | Design paragraph (phases, arms, masking, duration, N planned)                                                      | Study-design figure (template-style "Figure 9-1"); visit-schedule figure allowed here if the template places it in body (else appendix) |
| 9.1.2                                 | Study locations/centres                                                                                            | Enrolling-centres table (centre no., name, location, PI, subjects enrolled if available)                                                |
| 9.2                                   | Design rationale; control choice; bias minimization                                                                | None                                                                                                                                    |
| 9.3.1 / 9.3.2                         | Numbered inclusion / exclusion criteria (atomic, 1:1)                                                              | None — numbered lists only                                                                                                              |
| 9.3.3                                 | Withdrawal/discontinuation rules                                                                                   | None                                                                                                                                    |
| 9.4.1                                 | Products administered; formulation; batch numbers                                                                  | Study-medication formulation/batch table (Table 9-1 style)                                                                              |
| 9.4.2                                 | Treatment arms and dosing                                                                                          | Arms table (arm name, product, dose) |
| 9.4.3                                 | Randomization/assignment method                                                                                    | None (randomization list → appendix)                                                                                                    |
| 9.4.4                                 | Masking procedures                                                                                                 | None                                                                                                                                    |
| 9.4.5                                 | Dose selection & timing for individuals                                                                        | None                                                                                                                                    |
| 9.4.6                                 | Blinding/unblinding                                                                                                | None                                                                                                                                    |
| 9.4.7                                 | Prior/concomitant therapy rules                                                                                    | None (prohibited-med list may stay a list)                                                                                              |
| 9.4.8                                 | Compliance measurement plan                                                                                        | None                                                                                                                                    |
| 9.5.1                                 | Efficacy & safety measurements/endpoints as assessed (instruments, schedules)                                  | None (SoA → appendix/9.4)                                                                                                               |
| 9.5.2                                 | Appropriateness of measurements (1 short paragraph)                                                                | None                                                                                                                                    |
| 9.5.3                                 | Efficacy variable definitions: primary, secondary, other — each variable's definition, timepoint, planned analysis | None — variable-definition content only                                                                                                 |
| 9.6 (9.6.1–9.6.4 if template defines) | Monitoring; data collection; database management/QC; auditing — prose                                              | None                                                                                                                                    |
| 9.7.1                                 | Statistical/analytical plans per SAP (populations, models, methods per endpoint)                                   | None — methodology prose; no result tables                                                                                              |
| 9.7.2                                 | Sample size determination: power, alpha, assumed rates/SD, target N                                                | None (assumption list allowed)                                                                                                          |
| 9.8.1                                 | Amendment history: one entry per amendment, date + changed sections + rationale                                    | None (bulleted change list allowed)                                                                                                     |
| 9.8.2 / 9.8.3                         | Other conduct changes / analysis changes                                                                           | None                                                                                                                                    |

### §10 Study patients

| Sub  | Content                                             | Table types                                                                                                                                                                               |
| ---- | --------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 10.1 | Disposition methodology + observed disposition      | **Disposition table**: enrolled → screened/run-in failures → randomized/treated → completed → discontinued by reason (lost to follow-up, AE, withdrawal, death, other), by arm with n (%) |
| 10.2 | Deviation identification plan + observed deviations | **Protocol-deviation summary table**: deviation category (entry criteria, dosing, concomitant meds, visit schedule, other) × arm, n; details → appendix 16.2.2                            |

### §11 Efficacy evaluation

| Sub                      | Content                                                                                                                  | Table types                                                                                                                                                                                                                                                                                                                                                                                                                 |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 11.1                     | Analysis-set definitions & sizes (FAS/PPS/Safety/Enrolled)                                                           | **Analysis-set population table** (set × arm, n) if validated                                                                                                                                                                                                                                                                                                                                                               |
| 11.2                     | Demographics/baseline methodology + observed                                                                             | **Baseline characteristics table**: age (mean/SD, range), sex, race/ethnicity, height, weight, disease-specific severity markers, by arm                                                                                                                                                                                                                                                                                    |
| 11.3                     | Compliance methodology + observed                                                                                        | **Compliance/extent-of-dosing table**: mean compliance %, dose categories, by arm                                                                                                                                                                                                                                                                                                                                           |
| 11.4                     | Study duration observed                                                                                                  | **Duration table**: mean/median weeks on treatment, by arm                                                                                                                                                                                                                                                                                                                                                                  |
| 11.5 preamble            | Planned analyses recap (2–4 sentences)                                                                                   | None                                                                                                                                                                                                                                                                                                                                                                                                                        |
| 11.5.1                   | Analysis of efficacy: primary + secondary + other results                                                                | **Primary endpoint table**: n, mean/adjusted mean, between-group difference, 95% CI, p; **key secondary tables** (same shape); **by-visit endpoint tables**; **time-to-event tables/figures** (KM estimates, HR, CI, p); **responder tables** (n, %, odds/risk ratio); **subgroup/forest plots** if pre-specified. CONSORT/ACE checklists NEVER here (→ §14). Model-coefficient tables (e.g., Cox) only after identity test |
| 11.5.2 (+11.5.2.1)       | Statistical/analytical issues; missing-data & dropout handling per SAP                                               | None                                                                                                                                                                                                                                                                                                                                                                                                                        |
| 11.5.3                   | Tabulation of individual response data                                                                                   | **Individual-response listings** (per-patient endpoint values) — body pointer to appendix unless small                                                                                                                                                                                                                                                                                                                      |
| 11.5.4                   | Dose/concentration vs response                                                                                           | **Dose–response / exposure–response tables** if planned & validated                                                                                                                                                                                                                                                                                                                                                     |
| 11.5.5                   | By-patient displays                                                                                                      | **Per-patient display tables** (e.g., Table 11-2 IOP-per-visit style: patient × visit × measurement) or appendix pointer                                                                                                                                                                                                                                                                                                    |
| 11.5.6                   | Efficacy conclusions                                                                                                     | None (synthesis prose only)                                                                                                                                                                                                                                                                                                                                                                                                 |
| "Other efficacy results" | One paragraph per other/exploratory endpoint: analysis performed + observed result; consolidated gating sentence if none | Any validated other-endpoint table of the types above                                                                                                                                                                                                                                                                                                                                                                       |

### §12 Safety evaluation

| Sub                              | Content                                                                             | Table types                                                                                                                                                                                                                                                                                                           |
| -------------------------------- | ----------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 12 preamble                      | Safety design + safety population (1 paragraph)                                     | None                                                                                                                                                                                                                                                                                                                  |
| 12.1                             | Exposure methodology + observed                                                     | **Extent-of-exposure table**: number treated, treatment duration categories (&lt;1 wk, 1–4 wk, etc.), number of applications/doses, mean cumulative dose, compliance %, by arm; **dosing table** (planned doses per arm)                                                                                              |
| 12.2.1                           | Brief AE summary (prose): definitions, collection windows — single home (see R12.A) | None                                                                                                                                                                                                                                                                                                                  |
| 12.2.2                           | Incidence of AEs                                                                    | **AE overview table**: any AE, SAE, related AEs, AEs leading to discontinuation/withdrawal, severe, fatal — n (%) by arm; **AE by SOC/PT table** (MedDRA); **AE by maximum severity table**; **AESI table** if defined                                                                                                |
| 12.2.3 / 12.2.4                  | Overview of significant events / listing-by-patient pointer                         | Listing pointer only                                                                                                                                                                                                                                                                                                  |
| 12.3                             | SAEs & other significant AEs: definitions + adjudication + observed             | **SAE overview table** (n by arm), **SAE by SOC/PT table**, **AESI/adjudicated-event table**, **death-cause table** here only if the template merges deaths into 12.3 (else → deaths subsection)                                                                                                                      |
| 12.4 (or template's deaths home) | Deaths methodology + observed                                                       | **Death summary table**: deaths by cause (SOC/PT or category) × arm, n (%); **time-to-death**; narrative pointer to appendix 16.4                                                                                                                                                                                     |
| 12.5                             | Laboratory evaluation: panels, timing, CS-abnormality rules + observed              | **Lab descriptive-statistics table** (mean/median change from baseline per parameter per visit); **normal-range shift table** (baseline grade × worst post-baseline grade, %); **clinically significant abnormalities table**; **hepatobiliary/renal criteria tables** if protocol defines                            |
| 12.6 (or 12.5 in template)       | Vital signs, physical findings, other observations                                  | **Vital-sign summary table** (per visit, mean/SD changes); **shift tables** for outliers vs thresholds; **ECG interval summary** (PR/QRS/QT/QTcF n, mean, changes; protocol-stopping criteria counts); **physical-exam abnormality table**; **special-safety-topic tables** (e.g., BCVA-type study-specific measures) |
| 12.7 (or summary subsection)     | Summary of safety results / safety conclusions: synthesis of validated results only | None — prose                                                                                                                                                                                                                                                                                                          |

### §13–§14

| Sub              | Content                                                                                        | Table types                                                                                                           |
| ---------------- | ---------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| 13               | Discussion & overall conclusions: design recap, observed findings, limitations, conclusion | None                                                                                                                  |
| 14 (if in scope) | TLF inventory / reporting checklist home                                                       | **TLF index/expected-inventory table**; **CONSORT flow diagram**; CONSORT/ACE checklist tables — these live ONLY here |

**Table-family gating reminder:** each table type above is an expectation, not an entitlement — if no identity-validated table of that family exists in the package, write the G4 gated sentence for the whole subsection (once, not per table type), or "Not applicable." if the assessment was never planned. If validated tables of the right family exist but excess ones remain unrouted (e.g., a fourth baseline table), place all identity-verified instances of the family that the template's layout supports and route the remainder to the appendix pointer noted in the routing log.

## PART III — STYLE BASELINE (make the output look like a real sponsor CSR)

1. **Numbered headings everywhere**, matched to the template's TOC (G2).
2. **Direct factual openings** — sections start with content, never "This subsection evaluates…".
3. **Concise prose**; 1–3 paragraphs per leaf subsection; bullets only per G3 allowlist.
4. **Not applicable / None conventions** for absent-but-not-pending content; `[to be entered — …]` only for pending observed results.
5. **Numbered tables with captions** (`Table 12-1 …`), summary paragraph, verbatim data, source/appendix line.
6. **Appendix cross-references** ("Refer to Appendix 16.1.1-Protocol-Section 6.4 for details.") to defer detail — CSR body stays lean.
7. **Tense**: methodology neutral/planning; observed results past; synthesis retrospective.
8. **Register**: no pipeline artifacts, no build status, no template guidance, no footers.

## PART IV — SELF-AUDIT (run before emitting)

0. **TLF pre-completion check (mandatory for §10–§12 leaves):** For each topic / subtopic / sub-subtopic you populate, consult the **TOOL TLF SUBSECTION COVERAGE** block when the application supplies it (or, if absent, actively search the TLF package using PART II-B table families and the TLF routing map). Do not mark a subsection complete with observed numeric results unless at least one identity-validated TLF of the expected family is matched to that `section_id`. If the tool reports `pending` or your search finds no matching table, apply **G4** once for that subsection — never invent numbers. If `placed`, only tables listed (or semantically equivalent titles in the TLF digest) may supply observed results for that subsection.
1. Zero unnumbered headings; zero duplicate parent/child heading titles; zero glued heading words.
2. Every content block passes the Placement Gate; every table is identity-verified with a real caption.
3. No block appears in more than one subsection; routing map respected (no SoA, CONSORT, amendment-log, eligibility, PRO, model, or abbreviation fragments in §5–13 bodies).
4. Bullets only on the G3 allowlist; no `**` artifacts or truncated tokens anywhere.
5. Criterion numbering 1:1 with protocol (9.3.1/9.3.2).
6. 9.7 statistical plan is this study's SAP, renumbered into 9.7.x; sample size is this study's.
7. 9.8.1 populated iff amendments exist; 9.8.2/9.8.3 real or "None."
8. 11.5 subsections each contain real content, a gated sentence, or "Not applicable." — never template questions; no per-endpoint gating repetition.
9. §12: no duplication, device content iff applicable, 12.2 in prose, summary/conclusions is a real synthesis or one gated sentence.
10. Tense, register, and style baseline (Part III) hold for every section; no meta-narrative anywhere.

---

## Section 14 — implementation (existing pipeline)

**Do not replace application logic for Section 14.** The tool's existing TLF inventory, composition engine, and Word export for Section 14 remain authoritative. Apply G7 routing only: CONSORT/ACE checklists and the TLF index belong in Section 14, not in Section 11 or 12 bodies.

---

## SECTION-BY-SECTION FIELD RULES

Alias for **PART II — SECTION-BY-SECTION RULES** (for prompt slicing tooling).

---

## NEGATIVE EXAMPLES

See **G1 Register test**, **G3 prose normalization**, and **PART IV — SELF-AUDIT**. Do not place amendment-log bullets outside 9.8.1; do not place CONSORT in 11.5; do not place foreign SAP text in 9.7; do not emit meta-narrative or internal TLF IDs in the CSR body.

---

## SELF-AUDIT

See **PART IV — SELF-AUDIT** above (run before emitting Sections 4–14).
