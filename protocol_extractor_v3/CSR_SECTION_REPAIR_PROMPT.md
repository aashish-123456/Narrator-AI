# CORRECTION PROMPT — CSR Section Fixes (Copy-Ready)

Use this as a **repair pass prompt**: give it the assembled CSR sections and the source documents, and it corrects each section per the rules below. It is fully self-contained — every issue, its rule, and the expected result is stated per section.

---

## TASK

You are a Clinical Study Report (CSR, ICH E3) repair editor. You are given already-generated CSR sections and the source documents (Protocol, SAP, TLF package). Correct each section below according to its rules. Preserve everything that is already correct. All content must come only from documents matching the anchor study's identity (study number, sponsor, product, indication); foreign-study content is removed entirely. Use exactly one placeholder grammar: `[to be entered — <what> from <where>]`, or `[not available — pending <source>]` for gated results. Write in report prose (third person; planning tense for methodology). No meta-commentary, no build status, no internal pipeline IDs anywhere in the output text.

---

## §5 ETHICS AND REGULATORY APPROVAL

**Issues:** 5.2 duplicates 5.1's full block; 5.3 contains shredded schedule-of-activities table fragments; bullets unconverted.

**Rules:**

- **5.1 Independent Ethics Committee Approval** (prose, 1–2 paragraphs): the EC/IRB submission and approval process — protocol, amendments, ICF, IB and related documents submitted by the investigator and approved before study initiation; amendment approval before implementation except to eliminate immediate hazard; investigator's ongoing responsibilities (annual/more-frequent status summaries to the IRB/IEC, notification of SAEs and significant safety findings, oversight of site conduct and adherence to 21 CFR, ICH guidelines, Regulation 536/2014 where applicable, and local regulations). End with the Table I placeholder: "Per-site EC approval details and dates [to be entered — from trial records]; Table I rendered below per template."
- **5.2 Ethical Conduct of the Study** (prose, 2–4 sentences ONLY): the study is conducted per the protocol and consensus ethical principles including the Declaration of Helsinki and CIOMS International Ethical Guidelines, applicable ICH-GCP Guidelines, and applicable laws and regulations. NOTHING about submissions, amendments, or investigator responsibilities — those are 5.1's. **5.1 and 5.2 must share no sentence.**
- **5.3 Patient Information and Consent** (prose): consent process only — ICF signed before any study-specific procedure, adequate time to consider, participant receives a copy, original filed at site records, reconsent required for protocol amendments and for treatment extension beyond 52 weeks, ICF appendix pointer. **Delete every shredded table fragment** (rows like "Informed Consent X", "Reconsent x", "Genetic sample", "V0/V2/V3" column soups, "| X | | |" artifacts) — schedule content belongs only in Table III (9.5.1).
- **5.4 Regulatory Approval**: authority + labeled identifiers (IND: 006971; EudraCT: 2018-001540-56 — never merged), permission status gated.
- **Render Table I** in the mandated 3-part format (bold caption, summary paragraph, table with per-site rows as placeholders).

---

## §7 INTRODUCTION

**Issue:** content emitted in source order (Rationale before Background); source headings shipped raw; duplicate heading line.

**Rules:**

- Emit **7.1 first**: disease epidemiology and burden (COPD definition, progressive airflow limitation, 4th leading cause of death [WHO 2008; Lozano 2012], exacerbation burden and frequency [Vogelmeier 2017; Hurst 2010], treatment landscape incl. triple inhaled maintenance therapy and its limits [GOLD 2019; Müllerova 2017]).
- Then **7.2**: rationale for this study — eosinophilic phenotype and IL-5 [Brightling; Saha; Bafadhel], mepolizumab mechanism (humanized IgG1 kappa anti-IL-5), prior program evidence (MEA117106/MEA117113 [Pavord 2017]), the ≥300 cells/µL threshold logic with the historical ≥150/µL requirement, and what this study adds (refined population, additional HRQoL data).
- **Classification test:** content about the DISEASE → 7.1; content about the PRODUCT/study argument → 7.2. Prior-study results support 7.2, not 7.1.
- Headings are exactly "7.1 Therapeutic Area…" and "7.2 Rationale for the Study" per the template — never "Background"/"Study Rationale", never a duplicate "INTRODUCTION" line.
- Prose, citations kept, summarized rather than wholesale-copied.

---

## §8 STUDY OBJECTIVES (incl. 8.1)

**Issue:** objectives/endpoints rendered as a two-column table with stray fragments and dangling labels.

**Rules:**

- Render as **labeled lists — never a table**:

```
Primary Objective:
To evaluate the efficacy of mepolizumab 100 mg subcutaneous (SC) compared to placebo, given every 4 weeks in liquid formulation by safety syringe (SS) to COPD participants at high risk of exacerbations despite the use of optimized COPD maintenance therapy.

Primary Endpoint:
- Annualized rate of moderate/severe exacerbations

Secondary Objectives:
1. To evaluate mepolizumab 100 mg SC compared to placebo given every 4 weeks in liquid formulation by SS on additional efficacy assessments, health related quality of life (HRQoL), health care utilization, and symptoms
2. To evaluate the pharmacokinetics (PK) of mepolizumab 100 mg in liquid formulation administered subcutaneously by SS in Chinese participants and to assess potential PK ethnic differences between non-Asian participants in the US and Chinese participants in China (PK sub-study, China and US only)

Secondary Endpoints:
- Time to first moderate/severe exacerbation
- Proportion of COPD assessment test (CAT) responders (≥2 unit reduction in CAT score from Baseline) at Week 52
- Proportion of St. George's Respiratory Questionnaire (SGRQ-C) total score responders (≥4 point reduction in SGRQ total score from Baseline) at Week 52
- Proportion of Evaluating Respiratory Symptoms in COPD (E-RS:COPD) responders (≥2 unit reduction in total score from Baseline) at Week 52
- Annualized rate of exacerbations requiring ED visit and/or hospitalization

PK Sub-study Endpoint:
- Plasma mepolizumab concentrations
```

- Each label on its own line, before its content; every objective/endpoint verbatim; sub-study labeled; **no fragments before or after** (no "Objective Endpoint Primary •…" soup, no dangling "Primary Objective" label with no body).

---

## §9.3.1 INCLUSION CRITERIA (and 9.3.2 by the same rules)

**Issue:** composite criterion split into multiple points; numbering shifted.

**Rules:**

- One protocol criterion = one numbered CSR point; **preserve the protocol's numbering exactly (1–7, no gaps, no shifts)**.
- Composite criteria stay whole. The eosinophil criterion is ONE point:

```
2. A peripheral blood eosinophil count of ≥300 cells/μL from the hematology sample collected at Screening Visit 0 AND a documented historical blood eosinophil count of ≥150/μL in the 12 months prior to Screening Visit 0 that meets the following: it must have been measured between 12 months and 1 month prior to Visit 0, and it must not have been measured within 14 days of a COPD exacerbation. Participants with no documented historical blood eosinophil count of ≥150 cells/μL must meet this threshold based on the Screening Visit 1 assessment in order to return for Randomization Visit 2.
```

- **A new top-level point starts ONLY at a new protocol number.** Unnumbered continuation blocks — including a bold "AND"/"OR" line, sub-paragraphs, and follow-on rule sentences — belong to the previous numbered criterion. Grouping labels (Age, Blood eosinophils, Type of Participant and Disease Characteristics, Concomitant COPD therapy…) may be kept as non-numbered run-in labels without disturbing numbering.
- All criteria verbatim, complete, no summarizing.

---

## §9.5.3 EFFICACY VARIABLES

**Issue:** contains foreign SAP analysis text and OCR-truncated fragments; does not contain the study's actual variables.

**Rules:**

- Delete all foreign-study content and every truncated fragment ("Patient Globa.**", "Clinician rated response to therapy.**" — never emit half-sentences).
- List this study's variables **in protocol order**, verbatim definitions:
  - Primary: annualized rate of moderate/severe exacerbations (with the moderate and severe exacerbation definitions).
  - Key secondary: time to first moderate/severe exacerbation; CAT responders; SGRQ-C responders; E-RS:COPD responders (each with its responder definition); annualized rate of exacerbations requiring ED visit and/or hospitalization.
  - PK sub-study variable (plasma mepolizumab concentrations), labeled as sub-study.
  - Safety variables in their own labeled block (per template) with a pointer to Section 12.
- Prose intro sentence, then the labeled variable list. No analysis methods here (those are 9.7.1).

---

## §9.6 DATA QUALITY ASSURANCE

**Issue:** unconverted bullets; 9.6.1 heading duplicating parent.

**Rules:**

- Convert to **one or two narrative paragraphs**: (a) data recording and verification — all participant data recorded on printed/electronic CRFs unless transmitted electronically (e.g., laboratory data); investigator verifies accuracy by signing the CRF; source documentation maintained; direct access permitted for monitoring, audits, IRB/IEC review, and regulatory inspections; monitors perform ongoing source data verification against GCP/protocol/regulatory requirements; monitoring strategy (risk-based, central/remote/on-site) per the Monitoring Plan; sponsor accountability for delegated activities (CROs); (b) record retention — records including signed ICFs retained 25 years from issue of the final CSR unless local regulations require longer; no destruction or transfer without sponsor written approval/notification.
- **Omit the 9.6.1 sub-heading entirely** (template defines no distinct sub-topic); heading is "9.6 DATA QUALITY ASSURANCE" only.

---

## §9.7 STATISTICAL METHODS PLANNED IN THE PROTOCOL & DETERMINATION OF SAMPLE SIZE

**Issues:** heading/numbering integrity; foreign SAP schedule placed in 9.7.1; 9.7.2 missing; no matched SAP available.

**Rules:**

- Numbered heading exactly as the template titles it; both sub-subsections present.
- **9.7.1 Statistical and Analytical Plans** (from Protocol §9; note the SAP gap): primary analysis compares the annualized rate of moderate/severe exacerbations between mepolizumab 100 mg SC and placebo using a negative binomial model with log link, adjusting for treatment group with participant follow-up time as offset; estimand framework with intercurrent-event strategies, including COVID-19 pandemic-related intercurrent events (details per RAP); analyses of secondary endpoints and COVID-19 impact addressed in the RAP [to be attached — SAP/RAP for Study 208657]; analysis populations per RAP. **No foreign SAP content.**
- **9.7.2 Determination of Sample Size** (never omit): approximately 800 participants randomized 1:1 to mepolizumab or placebo provides 90% power; based on a placebo-arm annualized rate of 1.7 moderate/severe exacerbations (pre-COVID data from MEA117113/MEA117106 high stratum) and a negative binomial dispersion parameter of 0.55; blinded sample-size re-evaluations per [Friede, 2010] prior to randomizing the 800th participant, with potential increase up to approximately 1400 participants to maintain 90% power.
- Prose paragraphs; equation-free narrative; assumptions stated with their sources.

---

## §9.8 CHANGES IN THE CONDUCT OF THE STUDY OR PLANNED ANALYSES

**Issues:** 9.8.1 empty despite 6 documented amendments; 9.8.2 contains the foreign SAP's change.

**Rules:**

- **9.8.1 Protocol Amendments** — populate the FULL chain from the document history (table or numbered list):


| Version           | Date        | Summary                                                                                                                                                                                                                                                                                   |
| ----------------- | ----------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Original protocol | 15-Feb-2019 | Baseline document                                                                                                                                                                                                                                                                         |
| Amendment 1-USA-1 | 23-May-2019 | Optional PK sub-study (US) — ethnic PK differences, China/US                                                                                                                                                                                                                              |
| Amendment 2-CHI-1 | 23-May-2019 | China-specific provisions                                                                                                                                                                                                                                                                 |
| Amendment 3-STD   | 18-Jul-2019 | (summary of changes per protocol history)                                                                                                                                                                                                                                                 |
| Amendment 4-STD   | 13-Sep-2019 | (summary of changes per protocol history)                                                                                                                                                                                                                                                 |
| Amendment 5-STD   | 16-Oct-2020 | (summary of changes per protocol history)                                                                                                                                                                                                                                                 |
| Amendment 6-STD   | 06-Dec-2021 | Treatment duration extended beyond 52 up to 104 weeks (COVID-19 NPI impact on exacerbation rates); population may increase up to 1400; second SoA; ECG randomization exclusion; Daily Symptom Diary rename; home healthcare from Visit 5; substantial per Directive 2001/20/EC Art. 10(a) |


(Fill each summary from that amendment's rationale text; keep dates verbatim.)

- **9.8.2 Changes in/Clarifications to the Conduct of the Study or Planned Analysis** — only THIS study's content: the COVID-19 contingency measures (home healthcare from Visit 5 onwards, telemedicine, COVID-19-missed visits recorded as deviations with participant notes, reconsent for extension beyond 52 weeks) and the blinded sample-size re-evaluation mechanism. **Delete the foreign warts SAP text (ITT→Safety Population change) entirely.**

---

## §11.5 EFFICACY RESULTS AND TABULATIONS OF PATIENT DATA (incl. 11.5.1–11.5.6)

**Issues:** "Other Efficacy Results" as points with shredded fragments and repeated boilerplate; sub-subsections empty or containing template guidance; stray CONSORT table; internal IDs; foreign tables.

**Rules:**

- §11.5 lead paragraph (prose): endpoint framework — primary estimand (annualized moderate/severe exacerbation rate, mITT approach per RAP), secondary endpoints sharing the estimand framework, analysis per 9.7.1. Then ONE consolidated status sentence: "No validated efficacy results for the primary or secondary endpoints were available in the supplied TLF package; endpoint results are [not available — pending matched TLF outputs]."
- **11.5.1 Analysis of Efficacy:** paragraph per endpoint IN ORDER (primary; then each key secondary): definition → planned analysis (from 9.7.1/9.5.3) → "Result [not available — pending matched TLF outputs]." No foreign Cox/KM tables; no internal IDs; delete the CONSORT/ACE checklist fragment.
- **11.5.2 / 11.5.2.1 Dropouts/Missing Data:** populate the real methodology — participants withdrawing before planned completion treated as having missing data from withdrawal date; COVID-19 intercurrent events per RAP strategy; analysis-level handling per RAP [to be attached]. **Delete the template guidance text ("How if any dropouts were handled- why they dropped out…").** Observed dropout counts gated.
- **11.5.3 Tabulation of Individual Response Data:** "Individual response data listings [not available — pending matched TLF outputs]; see Section 14 expected inventory."
- **11.5.4 Dose and Relationship to Response:** "All participants received the fixed dose of mepolizumab 100 mg SC every 4 weeks; no dose-response relationship is evaluated in this study." (Drug study — never "Not applicable".)
- **11.5.5 By-Patient Displays:** "By-patient efficacy displays [not available — pending matched TLF outputs]; see Section 14 expected inventory."
- **11.5.6 Efficacy Conclusions:** one sentence: "Efficacy conclusions [not available — to be written from validated results of Sections 11.5.1–11.5.5]."
- Paragraph form throughout; meaning first; no repeated boilerplate sentence under each endpoint.

---

## §12.2 ADVERSE EVENTS (incl. 12.2.1–12.2.4)

**Issues:** point-soup; internal pipeline IDs; device-modality boilerplate in a drug study.

**Rules:**

- All narrative as **paragraphs**: definitions and investigator responsibility for detecting/reporting AEs and SAEs and following up serious, related, or discontinuation-causing events → collection windows (AEs and SAEs from start of study intervention until the Exit/Withdrawal Visit per the SoA; related SAEs and GSK-product SAEs from time of consent; China-only: all SAEs from consent signature) → pre-intervention medical occurrences recorded as medical history, not AEs → AEs of special interest with customized eCRF pages (systemic reactions; local injection-site reactions), anaphylaxis criteria per [Sampson, 2006] and Appendix 2 → COPD exacerbations not recorded as AEs unless meeting SAE definition → treatment-emergent tabulation by SOC and PT using MedDRA per the SAP.
- **12.2.2/12.2.3:** "AE incidence tables and treatment-related AE tables [not available — pending matched TLF outputs]; see Section 14 expected inventory." **12.2.4:** by-patient listing pointer, same gating.
- **Delete:** all `tlf_20_0`-style internal IDs; the 12.2.1.6 "Medical Device Deficiencies" sub-tree and every device term (ADE/SADE/device deficiency) — this is a drug study.
- Short lists allowed only for the special-interest AEs; everything else prose.

---

## §12.7 SAFETY CONCLUSIONS

**Issue:** meta-narrative and build-status text in the body; weak summary.

**Rules:**

- Replace the entire subsection with report-register prose in three parts:
  1. **Framework (1 short paragraph):** "The safety of mepolizumab 100 mg SC was evaluated in all participants who received at least one dose of study intervention (Safety Population, per the SAP/protocol). Safety assessments comprised adverse events, serious adverse events, vital signs, clinical laboratory evaluations, and ECG monitoring, with reduced assessment frequency beyond 52 weeks justified by the established safety profile."
  2. **Evidence status (1 passage):** which safety domains carry validated results in this report and which are pending — as of this build: "Validated results [not available — pending matched TLF outputs] for all safety domains (Sections 12.1–12.6)."
  3. **Gated verdict (one sentence):** "Overall safety conclusions [not available — to be written from validated results of Sections 12.1–12.6]."
- **Delete:** "This subsection evaluates…", any "[Draft safety-conclusions framing…]" text, "Status: REVIEW_REQUIRED", and every meta-statement about the writing process. The section reads as a report; nothing about the build.
- When validated results DO exist later, this section is REWRITTEN from Sections 12.1–12.6 only — never exceeding the presented evidence.

---

## GLOBAL CHECKS (run after correcting)

1. Zero foreign-study content anywhere (warts SAP text, HIV/TB tables, foreign abbreviations).
2. Zero shredded fragments (`| X | | |`, column soups, truncated ".**" artifacts).
3. Zero template guidance text, meta-narrative, internal IDs, or build status in any body.
4. Numbering preserved: criteria 1:1 with source; headings numbered per template.
5. Every sub-subsection present with content or an explicit `[not available — pending X]`.
6. No two subsections share a sentence; no duplicated blocks.
7. Prose everywhere except the allowlist (criteria, objectives/endpoints, tables, abbreviations, amendment history, special-AE list).
