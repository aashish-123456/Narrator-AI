# Consolidated CSR population — gemma4:31b vs gpt-oss:20b

COPD protocol + foreign SAP/TLF. Full build path (`build_csr_title_page` + synopsis + §4 abbr LLM + §10–§12 contexts + all TLF summaries).

- gemma4:31b: §1 LLM=True, 352.4s, err=—
- gpt-oss:20b: §1 LLM=True, 303.3s, err=—

## Executive summary

| Scope | Rows | Identical both models | Different text |
| --- | ---: | ---: | ---: |
| **All subsections / fields** | **126** | **65** | **61** |
| §1 Title Page (13 fields) | 13 | 9 | 4 |
| §2 Synopsis (20 ICH rows) | 20 | 16 | 4 |
| §4–§9 protocol body | 24 | 20 | 4 |
| §5 Ethics (5.1–5.4) | 4 | 4 | 0 |
| §6 Personnel | 3 | 3 | 0 |
| §10–§12 planned context (each sub-sub) | 22 | 0 | 22 |
| §10–§12 protocol / gated results | 18 | 12 | 6 |
| TLF summaries (27 tables) | 27 | 0 | 27 |

**Full verbatim diffs:** see `CSR_MODEL_CONSOLIDATED_DETAILS.md` (every row where previews differ).  
**Machine-readable:** `CSR_MODEL_CONSOLIDATED.json`.

**Status legend:** *Populated* = substantive text; *Partial* = short token; *Gated placeholder* = `[to be entered…]` / conduct-only; *Empty* = not filled in this build path.

| Section / subsection / field | gemma4:31b status | chars | gpt-oss:20b status | chars | Same preview? |
| --- | --- | ---: | --- | ---: | --- |
| 1 / Title Page / Indication studied | Populated | 79 | Populated | 97 | **No** |
| 1 / Title Page / Protocol Number | Partial | 6 | Partial | 6 | Yes |
| 1 / Title Page / Sponsors | Populated | 102 | Populated | 102 | Yes |
| 1 / Title Page / Study dates | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 1 / Title Page / Study description | Populated | 73 | Populated | 81 | **No** |
| 1 / Title Page / Investigators | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 1 / Title Page / Medical Officer | Gated placeholder | 44 | Gated placeholder | 44 | Yes |
| 1 / Title Page / GCP Statement | Populated | 123 | Populated | 123 | Yes |
| 1 / Title Page / Study title | Populated | 244 | Populated | 244 | Yes |
| 1 / Title Page / Sponsor signatory | Populated | 76 | Populated | 76 | Yes |
| 1 / Title Page / Clinical Phase | Partial | 4 | Partial | 4 | Yes |
| 1 / Title Page / Date of report | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 1 / Title Page / Name of Test Drug | Partial | 11 | Partial | 20 | **No** |
| 2 / Synopsis / Phase of development | Partial | 10 | Partial | 10 | Yes |
| 2 / Synopsis / Title of Study | Populated | 243 | Populated | 243 | Yes |
| 2 / Synopsis / Publication (reference) | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 2 / Synopsis / Criteria for evaluation — Primary / Efficacy | Populated | 48 | Populated | 48 | Yes |
| 2 / Synopsis / Statistical methods | Gated placeholder | 43 | Gated placeholder | 47 | **No** |
| 2 / Synopsis / Methodology | Populated | 460 | Populated | 619 | **No** |
| 2 / Synopsis / Study period — To | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 2 / Synopsis / Number of patients — Planned | Populated | 364 | Populated | 364 | Yes |
| 2 / Synopsis / Study centre(s) | Gated placeholder | 44 | Gated placeholder | 44 | Yes |
| 2 / Synopsis / Criteria for evaluation — Secondary / Safety | Populated | 610 | Populated | 610 | Yes |
| 2 / Synopsis / Diagnosis and main criteria for inclusion | Populated | 209 | Populated | 190 | **No** |
| 2 / Synopsis / Duration of treatment | Populated | 52 | Populated | 52 | Yes |
| 2 / Synopsis / Study period — From | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 2 / Synopsis / Test product, dose and mode of administration | Partial | 21 | Partial | 21 | Yes |
| 2 / Synopsis / Objectives — Secondary | Populated | 822 | Populated | 822 | Yes |
| 2 / Synopsis / Name of Active Ingredient(s) | Partial | 11 | Partial | 20 | **No** |
| 2 / Synopsis / Number of patients — Analysed | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 2 / Synopsis / Investigator(s) | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 2 / Synopsis / Name of Finished Product | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 2 / Synopsis / Objectives — Primary | Populated | 305 | Populated | 305 | Yes |
| 2 / Synopsis / Name of Sponsor | Populated | 98 | Populated | 98 | Yes |
| 4 / Abbreviations table | Partial | 8 | Partial | 8 | **No** |
| 5 / Patient Information and Consent | Populated | 14052 | Populated | 14052 | Yes |
| 5 / Regulatory Approval | Populated | 1455 | Populated | 1455 | Yes |
| 5 / Ethical Conduct of the Study | Populated | 1413 | Populated | 1413 | Yes |
| 5 / Independent Ethics Committee Approval | Populated | 1524 | Populated | 1524 | Yes |
| 6 / Personnel / sponsor#1 | Populated | 102 | Populated | 102 | Yes |
| 6 / Personnel / medical adviser#1 | Gated placeholder | 44 | Gated placeholder | 44 | Yes |
| 6 / Personnel / sponsor#2 | Populated | 76 | Populated | 76 | Yes |
| 7 / Introduction (full) | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 7.1 / Therapeutic area | Populated | 16077 | Populated | 16077 | Yes |
| 7.2 / Rationale | Populated | 4899 | Populated | 4899 | Yes |
| 8 / Study objectives | Populated | 1692 | Populated | 1692 | Yes |
| 9.1 / Overall study design | Populated | 14637 | Populated | 14637 | Yes |
| 9.1.1 / Study timing | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 9.1.2 / Study location | Empty / gated | 0 | Empty / gated | 0 | Yes |
| 9.2 / Discussion of study design | Partial | 1 | Partial | 1 | Yes |
| 9.3.1 / Inclusion criteria | Populated | 4815 | Populated | 4815 | Yes |
| 9.3.2 / Exclusion criteria | Populated | 8054 | Populated | 8054 | Yes |
| 9.3.3 / Withdrawal | Partial | 1 | Partial | 1 | Yes |
| 9.4 / Treatments | Populated | 1726 | Populated | 1987 | **No** |
| 9.5.1 / Efficacy & safety assessments | Populated | 8000 | Populated | 8000 | Yes |
| 9.5.1 / Schedule of assessments | Populated | 2799421 | Populated | 2799421 | Yes |
| 9.5.2 / Appropriateness | Partial | 1 | Partial | 1 | Yes |
| 9.5.3 / Efficacy variables | Populated | 4000 | Populated | 4000 | Yes |
| 9.6 / Data quality assurance | Populated | 2153 | Populated | 2153 | Yes |
| 9.7.1 / Statistical methods (SAP lift) | Populated | 151 | Populated | 151 | Yes |
| 9.8.1 / Protocol amendments | Partial | 1 | Partial | 1 | Yes |
| 10 / Study population (plan) | Populated | 1888 | Populated | 2065 | **No** |
| 10 / Planned context (Protocol+SAP) | Populated | 1164 | Populated | 1258 | **No** |
| 10.1 / Disposition (results) | Gated placeholder | 21 | Gated placeholder | 21 | Yes |
| 10.1 / Planned context (Protocol+SAP) | Populated | 746 | Populated | 715 | **No** |
| 10.2 / Protocol deviations | Gated placeholder | 21 | Gated placeholder | 21 | Yes |
| 10.2 / Planned context (Protocol+SAP) | Populated | 957 | Populated | 944 | **No** |
| 11 / Planned context (Protocol+SAP) | Populated | 1004 | Populated | 953 | **No** |
| 11 / Efficacy (protocol narrative) | Populated | 526 | Populated | 526 | Yes |
| 11.1 / Analysis sets | Partial | 1 | Partial | 1 | Yes |
| 11.1 / Planned context (Protocol+SAP) | Populated | 977 | Populated | 919 | **No** |
| 11.2 / Baseline characteristics | Partial | 1 | Partial | 1 | Yes |
| 11.2 / Planned context (Protocol+SAP) | Populated | 1095 | Populated | 1154 | **No** |
| 11.4 / Planned context (Protocol+SAP) | Populated | 783 | Populated | 732 | **No** |
| 11.5 / Planned context (Protocol+SAP) | Populated | 1105 | Populated | 1116 | **No** |
| 11.5 / Efficacy results | Partial | 1 | Partial | 1 | Yes |
| 12 / Planned context (Protocol+SAP) | Populated | 1107 | Populated | 1146 | **No** |
| 12 / Safety preamble | Partial | 1 | Partial | 1 | Yes |
| 12.1 / Extent of exposure | Populated | 5985 | Populated | 6177 | **No** |
| 12.1 / Planned context (Protocol+SAP) | Populated | 1080 | Populated | 980 | **No** |
| 12.2 / Planned context (Protocol+SAP) | Populated | 783 | Populated | 834 | **No** |
| 12.2.1 / AE framework | Populated | 3078 | Populated | 2853 | Yes |
| 12.2.1 / Planned context (Protocol+SAP) | Populated | 871 | Populated | 892 | **No** |
| 12.2.2 / Planned context (Protocol+SAP) | Populated | 937 | Populated | 727 | **No** |
| 12.2.3 / Planned context (Protocol+SAP) | Populated | 851 | Populated | 824 | **No** |
| 12.2.4 / Planned context (Protocol+SAP) | Populated | 801 | Populated | 711 | **No** |
| 12.3 / Planned context (Protocol+SAP) | Populated | 992 | Populated | 956 | **No** |
| 12.3 / SAEs | Populated | 3886 | Populated | 3503 | **No** |
| 12.4 / Planned context (Protocol+SAP) | Populated | 756 | Populated | 760 | **No** |
| 12.4 / Deaths | Populated | 484 | Populated | 461 | **No** |
| 12.5 / Laboratory | Populated | 2855 | Populated | 2855 | Yes |
| 12.5 / Planned context (Protocol+SAP) | Populated | 1128 | Populated | 1064 | **No** |
| 12.5.1 / Planned context (Protocol+SAP) | Populated | 767 | Populated | 776 | **No** |
| 12.6 / Vitals & PE | Populated | 3000 | Populated | 3000 | Yes |
| 12.6 / Planned context (Protocol+SAP) | Populated | 1017 | Populated | 800 | **No** |
| 12.7 / Safety conclusions | Partial | 1 | Partial | 1 | Yes |
| 12.7 / Planned context (Protocol+SAP) | Populated | 938 | Populated | 957 | **No** |
| 13 / Discussion | Partial | 1 | Partial | 1 | Yes |
| 14 / TLF inventory | Partial | 8 | Partial | 8 | Yes |
| TLF summary / Table | Populated | 1466 | Populated | 1468 | **No** |
| TLF summary / Table S1. Enrolling centres | Populated | 961 | Populated | 1008 | **No** |
| TLF summary / Table S10 Primary endpoint: coefficients of the short-term (15-days mortality) analysis excluding deaths | Populated | 1444 | Populated | 1384 | **No** |
| TLF summary / Table S11 Primary endpoint: coefficients of the time to event (mortality) analysis in the per-protocol analysis | Populated | 1657 | Populated | 1603 | **No** |
| TLF summary / Table S12 Coefficients of the time to event (mortality) analysis in the factorial-group analysis | Populated | 1609 | Populated | 1854 | **No** |
| TLF summary / Table S13 Overview of missing values | Populated | 1212 | Populated | 1276 | **No** |
| TLF summary / Table S14 Variables included in the imputation models | Populated | 1760 | Populated | 1593 | **No** |
| TLF summary / Table S15 Primary endpoint: coefficients of the time to event (mortality) analysis in the complete-case analysis | Populated | 1626 | Populated | 1626 | **No** |
| TLF summary / Table S16. Incidence rate ratio of cumulative days of hospitalization during 1-year follow-up | Populated | 1360 | Populated | 1326 | **No** |
| TLF summary / Table S17. Incidence rate ratio of days on supplemental oxygen during the first admission | Populated | 1419 | Populated | 1383 | **No** |
| TLF summary / Table S18. Participants with one or more Adverse Events during the 1-year follow-up | Populated | 1586 | Populated | 1597 | **No** |
| TLF summary / Table S19. Restricted mean survival time to Horizon T (RMST). | Populated | 832 | Populated | 1140 | **No** |
| TLF summary / Table S20. Risk ratios for mortality at predefined time intervals post-treatment with valganciclovir and Number | Populated | 1296 | Populated | 1319 | **No** |
| TLF summary / Table S21. Sensitivity analysis for landmark time-specific analysis with all the loss to follow-up participants | Populated | 1288 | Populated | 1207 | **No** |
| TLF summary / Table S22 Primary endpoint: coefficients of the time to event (mortality) analysis in the as-treated analysis | Populated | 1492 | Populated | 1606 | **No** |
| TLF summary / Table S23. Participants with one or more Adverse Events during the first 15 days of follow-up | Populated | 1551 | Populated | 1742 | **No** |
| TLF summary / Table S24. Adverse events during the first 15 days of follow-up | Populated | 1193 | Populated | 1258 | **No** |
| TLF summary / Table S25. Neutropenia events occurred during the first 15 days of follow-up | Populated | 1403 | Populated | 1738 | **No** |
| TLF summary / Table S26. Anaemia events occurred during the first 15 days of follow-up | Populated | 1675 | Populated | 1774 | **No** |
| TLF summary / Table S27. Breakdown of infectious adverse events requiring antimicrobial treatment and other adverse event | Populated | 2355 | Populated | 2327 | **No** |
| TLF summary / Table S3 Demographic and Clinical Characteristics at Baseline (factorial-group analyses) | Populated | 2050 | Populated | 2194 | **No** |
| TLF summary / Table S4 Laboratory characteristics at baseline | Populated | 1364 | Populated | 1218 | **No** |
| TLF summary / Table S5 Characteristics of patients who died | Populated | 1297 | Populated | 1231 | **No** |
| TLF summary / Table S6 Coefficients for Cox proportional model | Populated | 1674 | Populated | 1449 | **No** |
| TLF summary / Table S7 Primary endpoint: coefficients of the time to event (mortality) analysis | Populated | 1628 | Populated | 1557 | **No** |
| TLF summary / Table S8 Primary endpoint: coefficients of the short-term (15-days mortality) analysis. Logistic regression | Populated | 1772 | Populated | 1553 | **No** |
| TLF summary / Table S9 Primary endpoint: coefficients of the time to event (mortality) analysis excluding deaths occurred | Populated | 1549 | Populated | 1550 | **No** |

## Preview column (first 280 chars per model where different)

### 1 / Title Page / Indication studied
**gemma4:31b** (Populated, 79 chars):  
> COPD experiencing frequent exacerbations and characterized by eosinophil levels
**gpt-oss:20b** (Populated, 97 chars):  
> participants with COPD experiencing frequent exacerbations and characterized by eosinophil levels

### 1 / Title Page / Study description
**gemma4:31b** (Populated, 73 chars):  
> multi-center, randomized, double-blind, parallel-group, placebocontrolled
**gpt-oss:20b** (Populated, 81 chars):  
> A multi-center, randomized, double-blind, parallel-group, placebocontrolled study

### 1 / Title Page / Name of Test Drug
**gemma4:31b** (Partial, 11 chars):  
> mepolizumab
**gpt-oss:20b** (Partial, 20 chars):  
> mepolizumab SB240563

### 2 / Synopsis / Statistical methods
**gemma4:31b** (Gated placeholder, 43 chars):  
> [to be entered — per Section 9 of Protocol]
**gpt-oss:20b** (Gated placeholder, 47 chars):  
> [to be entered — per SAP or Protocol Section 9]

### 2 / Synopsis / Methodology
**gemma4:31b** (Populated, 460 chars):  
> A multi-center, randomized, double-blind, parallel-group, placebo-controlled study evaluating mepolizumab as an add-on treatment in participants with COPD experiencing frequent exacerbations and characterized by eosinophil levels. Participants will receive study intervention or p
**gpt-oss:20b** (Populated, 619 chars):  
> A multi-center, randomized, double-blind, parallel-group, placebo-controlled study evaluating mepolizumab as an add-on treatment in participants with COPD experiencing frequent exacerbations and characterized by eosinophil levels. Participants are randomized to receive either the

### 2 / Synopsis / Diagnosis and main criteria for inclusion
**gemma4:31b** (Populated, 209 chars):  
> Participants with COPD experiencing frequent exacerbations and characterized by eosinophil levels; minimum ICS dose of ≥500 mcg/day fluticasone propionate or equivalent for 3 months prior to Screening Visit 1.
**gpt-oss:20b** (Populated, 190 chars):  
> COPD experiencing frequent exacerbations and characterized by eosinophil levels; minimum ICS dose of ≥500 mcg/day fluticasone propionate or equivalent for 3 months prior to Screening Visit 1

### 2 / Synopsis / Name of Active Ingredient(s)
**gemma4:31b** (Partial, 11 chars):  
> mepolizumab
**gpt-oss:20b** (Partial, 20 chars):  
> mepolizumab SB240563

### 4 / Abbreviations table
**gemma4:31b** (Partial, 8 chars):  
> 195 rows
**gpt-oss:20b** (Partial, 8 chars):  
> 190 rows

### 9.4 / Treatments
**gemma4:31b** (Populated, 1726 chars):  
> treatments_administered: Participants will be randomized 1:1 to receive either mepolizumab 100 mg or placebo, administered every 4 weeks via subcutaneous (SC) injection of a liquid formulation delivered in a pre-filled safety syringe. Study participants will remain in the study f
**gpt-oss:20b** (Populated, 1987 chars):  
> treatments_administered: Participants will be randomized 1:1 to receive either mepolizumab 100 mg or placebo, administered every 4 weeks via subcutaneous (SC) injection of a liquid formulation delivered in a pre-filled safety syringe.
investigational_products: Mepolizumab is prov

### 10 / Study population (plan)
**gemma4:31b** (Populated, 1888 chars):  
> disposition: The protocol defines a screening process starting with Screening Visit 0, where a mandatory haematology blood sample is collected. Participants with a blood eosinophil count less than 300 cells/µL at Visit 0 cannot proceed to Screening Visit 1 and will be considered 
**gpt-oss:20b** (Populated, 2065 chars):  
> disposition: The protocol defines a framework where approximately 4000 participants are estimated to be screened to achieve a target global randomization of approximately 800 participants (which may increase up to 1400 following blinded sample size re-evaluation). Participants ar

### 10 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1164 chars):  
> This section describes the study population, including the processes for enrollment, eligibility assessment, and participant disposition. The protocol defines the eligible population as those meeting all inclusion and exclusion criteria during two screening visits, with a subsequ
**gpt-oss:20b** (Populated, 1258 chars):  
> This section evaluates the study population, focusing on participant eligibility, enrollment, and overall disposition throughout the trial. The protocol requires that inclusion and exclusion criteria be verified at Screening Visit 0 and Screening Visit 1, followed by a two-week r

### 10.1 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 746 chars):  
> This subsection evaluates the disposition of participants throughout the study. The protocol defines the end-of-study criteria by distinguishing between the completion of the intervention period and the completion of the study, including specific provisions for participants whose
**gpt-oss:20b** (Populated, 715 chars):  
> This subsection evaluates the disposition of participants throughout the course of the study. The protocol defines the end of study based on the completion of the intervention period or the completion of the study, including specific provisions for participants enrolled for exten

### 10.2 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 957 chars):  
> This subsection evaluates the occurrence and nature of protocol deviations throughout the study. The protocol requires that inclusion and exclusion criteria be assessed at Screening Visit 0 and Screening Visit 1, with participants entering a two-week run-in period upon meeting al
**gpt-oss:20b** (Populated, 944 chars):  
> This subsection evaluates protocol deviations occurring throughout the study to ensure the integrity of the trial data. The protocol specifies that participants must satisfy all inclusion and exclusion criteria—including specific blood eosinophil count thresholds—at Screening Vis

### 11 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1004 chars):  
> This section evaluates the efficacy of mepolizumab 100 mg SC compared to placebo. The protocol defines the efficacy framework through a series of primary and secondary endpoints, including the annualized rate of moderate to severe exacerbations, health-related quality of life, sy
**gpt-oss:20b** (Populated, 953 chars):  
> This section evaluates the efficacy of the study treatment based on predefined primary, secondary, and exploratory endpoints. The protocol defines the efficacy assessments to include the annualized rate of moderate or severe exacerbations, health-related quality of life, symptom 

### 11.1 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 977 chars):  
> This subsection describes the populations used for the study analyses. The protocol establishes that eligible participants must have a clinically documented history of COPD for at least one year, as defined by the American Thoracic Society and European Respiratory Society. To sup
**gpt-oss:20b** (Populated, 919 chars):  
> This subsection describes the populations used for the study analyses. The protocol defines the study population as participants with a clinically documented history of COPD for at least one year, according to the American Thoracic Society and European Respiratory Society criteri

### 11.2 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1095 chars):  
> This subsection evaluates the demographic and baseline characteristics of the study participants. According to the protocol, collected demographic data include race, ethnicity, gender, year of birth, and childbearing potential, alongside baseline assessments of medical history, c
**gpt-oss:20b** (Populated, 1154 chars):  
> This subsection evaluates the demographic and baseline characteristics of the study participants. The protocol defines the collection of demographic data, including race, ethnicity, gender, and year of birth, alongside the assessment of child-bearing potential. Baseline medical h

### 11.4 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 783 chars):  
> This subsection evaluates the duration of study participation and treatment exposure for the enrolled participants. Per the protocol, the treatment period is designed to be flexible based on several operational factors, with an allowable duration extending beyond 52 weeks and up 
**gpt-oss:20b** (Populated, 732 chars):  
> This subsection evaluates the duration of study participation, specifically focusing on the treatment and observation periods for participants. The protocol specifies that the duration of study treatment is subject to various factors, with an allowable treatment period extending 

### 11.5 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1105 chars):  
> This subsection evaluates the efficacy of the study treatment based on the primary and secondary endpoints. The protocol specifies that efficacy assessments, including the proportion of responders at Week 52 and the occurrence of exacerbations leading to hospitalization or emerge
**gpt-oss:20b** (Populated, 1116 chars):  
> This subsection evaluates the efficacy of the study treatment based on the primary and secondary endpoints. According to the protocol, the primary estimand and all secondary estimands utilize the same target population, treatment comparisons, and strategies for managing intercurr

### 12 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1107 chars):  
> This section evaluates the safety profile of the study medication, focusing on the incidence and severity of adverse events and the stability of clinical safety parameters. The protocol defines safety assessments to include the monitoring of vital signs, laboratory tests (hematol
**gpt-oss:20b** (Populated, 1146 chars):  
> This section evaluates the safety profile of the study medication, focusing on the occurrence and severity of adverse events and the stability of clinical parameters. The protocol defines safety assessments to include the monitoring of serious adverse events (SAEs) and suspected 

### 12.1 / Extent of exposure
**gemma4:31b** (Populated, 5985 chars):  
> Any medication or vaccine (including over-the-counter or prescription medicines, vitamins, and/or herbal supplements) that the participant is receiving at the time of pre-screening/screening or receives during the study must be recorded, including the reason for use, dates of adm
**gpt-oss:20b** (Populated, 6177 chars):  
> Any medication or vaccine (including over-the-counter or prescription medicines, vitamins, and/or herbal supplements) that the participant is receiving at the time of pre-screening/screening or receives during the study must be recorded along with the reason for use, dates of adm

### 12.1 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1080 chars):  
> This subsection evaluates the extent of exposure to the study medication among the participants. The protocol defines the treatment duration as variable, with provisions to extend the period beyond 52 weeks and up to 104 weeks to maximize the collection of exacerbation data. Key 
**gpt-oss:20b** (Populated, 980 chars):  
> This subsection evaluates the extent of exposure to the study medication among participants. The protocol defines a treatment duration that may extend beyond 52 weeks and up to 104 weeks to maximize the collection of exacerbation data, with specific requirements for a minimum pri

### 12.2 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 783 chars):  
> This subsection evaluates the occurrence and characteristics of adverse events throughout the study. The protocol specifies that adverse events, including systemic reactions and local injection site reactions, are to be captured using customized case report forms and coded accord
**gpt-oss:20b** (Populated, 834 chars):  
> This subsection evaluates the occurrence and characteristics of adverse events throughout the study. According to the protocol, adverse events, including systemic reactions and local injection site reactions, are collected using customized case report forms, with detailed safety 

### 12.2.1 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 871 chars):  
> This subsection provides a high-level summary of adverse events occurring within the study population. As outlined in the protocol, investigators are responsible for the detection, documentation, and reporting of all adverse events, with a specific focus on monitoring serious adv
**gpt-oss:20b** (Populated, 892 chars):  
> This subsection provides an overall summary of adverse events occurring during the study. The protocol requires the investigator to detect, document, and report all events meeting the definition of an adverse event or serious adverse event, with specific monitoring of serious eve

### 12.2.2 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 937 chars):  
> This subsection evaluates the incidence of treatment-emergent adverse events across the study cohorts. The protocol defines the assessment of adverse events through their classification by system organ class and preferred term, with specific attention to the frequency of events w
**gpt-oss:20b** (Populated, 727 chars):  
> This subsection evaluates the incidence of adverse events across the study treatment groups. The protocol defines the assessment of these events by frequency and percentage of participants, with events grouped by system organ class and preferred term according to MedDRA coding st

### 12.2.3 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 851 chars):  
> This subsection evaluates the incidence of adverse events deemed to have a causal relationship to the study intervention. Per the protocol, investigators are responsible for assessing the relationship between the study intervention and every occurrence of an adverse event or seri
**gpt-oss:20b** (Populated, 824 chars):  
> This subsection focuses on adverse events assessed as being related to the study intervention. As specified in the protocol, the investigator is responsible for evaluating the relationship between the study intervention and every occurrence of an adverse event or serious adverse 

### 12.2.4 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 801 chars):  
> This subsection provides a detailed account of adverse events experienced by individual participants throughout the study. The protocol established that each participant is tracked via a unique identification number to ensure consistency in the reporting of safety data and eligib
**gpt-oss:20b** (Populated, 711 chars):  
> This subsection provides detailed patient-level listings of adverse events to allow for the individual review of subject safety experiences. As defined in the protocol, each participant is identified by a unique number throughout the study to ensure consistency in tracking safety

### 12.3 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 992 chars):  
> This subsection focuses on the evaluation of serious adverse events (SAEs) and other clinically significant occurrences. The protocol defines the monitoring of SAEs by a Medical Monitor and requires the recording of any local laboratory findings that are deemed clinically signifi
**gpt-oss:20b** (Populated, 956 chars):  
> This subsection evaluates the occurrence of serious adverse events (SAEs) and other clinically significant safety events. Per the protocol, the study incorporates regular monitoring of SAEs by a Medical Monitor, with a requirement that any clinically significant local laboratory 

### 12.3 / SAEs
**gemma4:31b** (Populated, 3886 chars):  
> A Serious Adverse Event (SAE) is defined as any untoward medical occurrence that results in death, is life-threatening (where the participant was at risk of death at the time of the event), requires inpatient hospitalization or prolongation of existing hospitalization, results in
**gpt-oss:20b** (Populated, 3503 chars):  
> A Serious Adverse Event (SAE) is defined as any untoward medical occurrence that, at any dose, results in death, is life-threatening (defined as the participant being at risk of death at the time of the event), requires inpatient hospitalization or prolongation of existing hospit

### 12.4 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 756 chars):  
> This subsection evaluates the incidence and nature of patient deaths occurring during the study. The protocol defines death as a component of both the primary efficacy endpoint—specifically as a criterion for severe exacerbations—and as a serious adverse event. All potential card
**gpt-oss:20b** (Populated, 760 chars):  
> This subsection evaluates the occurrence of deaths within the study population. The protocol defines the assessment of mortality, including deaths resulting from severe exacerbations, as part of the primary efficacy framework from the first dose through the final exit visit. Addi

### 12.4 / Deaths
**gemma4:31b** (Populated, 484 chars):  
> For all deaths, whether or not they are considered serious adverse events (SAEs), specific Death sections of the Case Report Form (CRF) are required to be completed. The protocol distinguishes between cardiovascular (CV) death (including sudden cardiac death) and non-CV death. Th
**gpt-oss:20b** (Populated, 461 chars):  
> For all deaths, regardless of whether they are considered serious adverse events (SAEs), specific Death sections of the CRF must be completed. The protocol distinguishes between cardiovascular (CV) death, including sudden cardiac death, and non-CV death. The Death CRF is provided

### 12.5 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1128 chars):  
> This subsection evaluates the safety of the study treatment through an assessment of clinical laboratory parameters. The protocol defines the evaluation of hematology, clinical chemistry, and urinalysis, focusing on the identification of abnormal findings considered clinically si
**gpt-oss:20b** (Populated, 1064 chars):  
> This subsection evaluates clinical laboratory findings to monitor the safety profile of participants throughout the study. The protocol defines the evaluation of hematology, clinical chemistry, and urinalysis parameters, focusing on abnormal results considered clinically signific

### 12.5.1 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 767 chars):  
> This subsection evaluates the changes and stability of individual laboratory parameters throughout the study. As specified in the protocol, hematology samples are collected during the screening visit, while liver chemistry assessments are conducted every three months to monitor f
**gpt-oss:20b** (Populated, 776 chars):  
> This subsection evaluates the changes in individual laboratory analytes throughout the study period. Per the protocol, haematology samples are collected at screening, and liver chemistry assessments are performed every three months for the majority of participants to monitor for 

### 12.6 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 1017 chars):  
> This subsection evaluates vital signs, physical findings, and other safety assessments to monitor the participants' clinical status. The protocol defines these assessments to include the measurement of oral or skin temperature, pulse rate, and blood pressure, with the latter two 
**gpt-oss:20b** (Populated, 800 chars):  
> This subsection evaluates vital signs, physical findings, and other safety assessments. The protocol specifies the collection of oral or skin temperature, pulse rate, and blood pressure, with the latter two measured using automated devices following a minimum five-minute resting 

### 12.7 / Planned context (Protocol+SAP)
**gemma4:31b** (Populated, 938 chars):  
> This subsection provides a comprehensive evaluation of the overall safety profile and tolerability of the investigational product. As defined in the protocol, the safety assessment framework leverages established data from the Investigator's Brochure to justify a reduced frequenc
**gpt-oss:20b** (Populated, 957 chars):  
> This subsection evaluates the overall safety and tolerability profile of the study treatment. The protocol defines the safety assessment framework based on the established safety profile of mepolizumab, which justifies a reduction in the frequency of vital sign and clinical labor

### TLF summary / Table
**gemma4:31b** (Populated, 1466 chars):  
> **Table [Number]. [Caption]**

The purpose of this table is to document the mapping of trial outputs and reporting requirements to their respective locations within the Clinical Study Report, covering baseline data, analysis populations, outcomes, harms, and administrative trial 
**gpt-oss:20b** (Populated, 1468 chars):  
> **Table [number]. [Caption]**

The purpose of this table is to document the mapping of trial reporting requirements to the specific sections and outputs of the Clinical Study Report, ensuring all essential demographic, clinical, and administrative data are accounted for. This tab

### TLF summary / Table S1. Enrolling centres
**gemma4:31b** (Populated, 961 chars):  
> **** The purpose of this table is to document the geographic scope of the study by listing the participating institutions and sites used for participant recruitment and referral. This table supports Section 9.1.2 by providing a detailed inventory of the 24 data rows across 4 colu
**gpt-oss:20b** (Populated, 1008 chars):  
> **** The purpose of this table is to document the geographic scope and administrative distribution of the study sites across the participating regions. This table supports Section 9.1.2 by providing a comprehensive list of the facilities and partner institutions responsible for p

### TLF summary / Table S10 Primary endpoint: coefficients of the short-term (15-days mortality) analysis excluding deaths
**gemma4:31b** (Populated, 1444 chars):  
> **Table S10. Primary endpoint: coefficients of the short-term (15-days mortality) analysis excluding deaths** The purpose of this table is to present the coefficients for the primary endpoint of short-term (15-days) mortality, specifically excluding deaths, to evaluate the impact
**gpt-oss:20b** (Populated, 1384 chars):  
> **** The purpose of this table is to present the odds ratios and 95% confidence intervals for the primary endpoint of short-term (15-days) mortality, excluding deaths, to identify factors associated with mortality. This table supports the primary efficacy analysis by examining th

### TLF summary / Table S11 Primary endpoint: coefficients of the time to event (mortality) analysis in the per-protocol analysis
**gemma4:31b** (Populated, 1657 chars):  
> **Table S11. Primary endpoint: coefficients of the time to event (mortality) analysis in the per-protocol analysis** The purpose of this table is to present the coefficients from the time to event analysis for mortality in the per-protocol population, assessing the impact of the 
**gpt-oss:20b** (Populated, 1603 chars):  
> **Table S11. Primary endpoint: coefficients of the time to event (mortality) analysis in the per-protocol analysis** The purpose of this table is to present the coefficients from the time to event analysis for mortality within the per-protocol population, evaluating the effect of

### TLF summary / Table S12 Coefficients of the time to event (mortality) analysis in the factorial-group analysis
**gemma4:31b** (Populated, 1609 chars):  
> **Table S12. Coefficients of the time to event (mortality) analysis in the factorial-group analysis** The purpose of this table is to document the hazard ratios for mortality across the different treatment arms and to evaluate the impact of various baseline covariates on the time
**gpt-oss:20b** (Populated, 1854 chars):  
> **Table S12. Coefficients of the time to event (mortality) analysis in the factorial-group analysis** The purpose of this table is to present the coefficients for the time to event analysis regarding mortality, evaluating the effect of valganciclovir and TB-treatment both indepen

### TLF summary / Table S13 Overview of missing values
**gemma4:31b** (Populated, 1212 chars):  
> **Table S13. Overview of missing values** The purpose of this table is to document the frequency and percentage of missing data for baseline demographic, clinical, and medical history characteristics across the total study population and the two treatment groups (N=558; Valgancic
**gpt-oss:20b** (Populated, 1276 chars):  
> **Table S13. Overview of missing values** The purpose of this table is to summarize the frequency and percentage of missing data across demographic, clinical, and medical history characteristics for the total study population and the two treatment groups (N=558/276/282). This tab

### TLF summary / Table S14 Variables included in the imputation models
**gemma4:31b** (Populated, 1760 chars):  
> **Table S14. Variables included in the imputation models** The purpose of this table is to document the variables included in the imputation models, detailing their characteristics, the extent of missing data, and the specific methods used to handle those missing values. This tab
**gpt-oss:20b** (Populated, 1593 chars):  
> **Table S14. Variables included in the imputation models** The purpose of this table is to document the variables used in the imputation models, including their details, the frequency of missing values, and the specific imputation methods applied to maintain dataset integrity. Th

### TLF summary / Table S15 Primary endpoint: coefficients of the time to event (mortality) analysis in the complete-case analysis
**gemma4:31b** (Populated, 1626 chars):  
> **Table S15. Primary endpoint: coefficients of the time to event (mortality) analysis in the complete-case analysis** The purpose of this table is to present the coefficients from the time to event (mortality) analysis for the primary endpoint using a complete-case analysis appro
**gpt-oss:20b** (Populated, 1626 chars):  
> **Table S15. Primary endpoint: coefficients of the time to event (mortality) analysis in the complete-case analysis** The purpose of this table is to present the results of the time-to-event analysis for mortality, specifically evaluating the effect of Valganciclovir and various 

### TLF summary / Table S16. Incidence rate ratio of cumulative days of hospitalization during 1-year follow-up
**gemma4:31b** (Populated, 1360 chars):  
> **** The purpose of this table is to present the incidence rate ratios (IRR) for cumulative days of hospitalization during the 1-year follow-up period, evaluating the effect of valganiciclovir and other baseline covariates. This table supports the safety and efficacy analysis by 
**gpt-oss:20b** (Populated, 1326 chars):  
> **** The purpose of this table is to present the incidence rate ratios for cumulative days of hospitalization during a 1-year follow-up period, examining the impact of Valganciclovir treatment and various baseline covariates. This table supports the efficacy and safety analysis b

### TLF summary / Table S17. Incidence rate ratio of days on supplemental oxygen during the first admission
**gemma4:31b** (Populated, 1419 chars):  
> **** The purpose of this table is to present the incidence rate ratios for days on supplemental oxygen during the first admission, evaluating the impact of valganiciclovir treatment and various baseline covariates. This table supports the analysis of respiratory outcomes by ident
**gpt-oss:20b** (Populated, 1383 chars):  
> **** The purpose of this table is to evaluate the impact of treatment and baseline characteristics on the incidence rate of days spent on supplemental oxygen during the first admission. This table supports the efficacy analysis by identifying factors associated with oxygen depend

### TLF summary / Table S18. Participants with one or more Adverse Events during the 1-year follow-up
**gemma4:31b** (Populated, 1586 chars):  
> **** The purpose of this table is to summarize the incidence of adverse events and specific laboratory abnormalities in participants treated with valganciclovir compared to those in the non-valganciclovir group during the 1-year follow-up period. This table supports the safety an
**gpt-oss:20b** (Populated, 1597 chars):  
> **** The purpose of this table is to summarize the incidence of adverse events (AEs) during the 1-year follow-up period to compare the safety profiles of participants receiving valganciclovir (N=276) and those in the non-valganciclovir group (N=282). This table supports the safet

### TLF summary / Table S19. Restricted mean survival time to Horizon T (RMST).
**gemma4:31b** (Populated, 832 chars):  
> **** The purpose of this table is to compare the restricted mean survival time (RMST) and the associated number needed to treat (NNT RMST) between the Valganciclovir and Non-valganciclovir groups across seven different time horizons. This table supports the efficacy analysis by q
**gpt-oss:20b** (Populated, 1140 chars):  
> **** The purpose of this table is to summarize the restricted mean survival time (RMST) and the associated life-gain for participants treated with valganciclovir compared to those in the non-valganciclovir group across seven distinct time horizons. This table supports the efficac

### TLF summary / Table S20. Risk ratios for mortality at predefined time intervals post-treatment with valganciclovir and Number
**gemma4:31b** (Populated, 1296 chars):  
> **** The purpose of this table is to summarize the cumulative mortality and associated risk ratios at predefined time intervals following treatment with valganciclovir compared to no-valganciclovir across two treatment groups (N=276 and N=282, respectively). This table supports t
**gpt-oss:20b** (Populated, 1319 chars):  
> **** The purpose of this table is to document the cumulative mortality risk at seven predefined time intervals following treatment with valganciclovir compared to no-valganciclovir. This table supports the primary efficacy analysis by demonstrating the impact of the intervention 

### TLF summary / Table S21. Sensitivity analysis for landmark time-specific analysis with all the loss to follow-up participants
**gemma4:31b** (Populated, 1288 chars):  
> **** The purpose of this table is to present a sensitivity analysis for landmark time-specific mortality across seven time points, accounting for all participants lost to follow-up to evaluate the robustness of the treatment effect. This table supports the primary efficacy analys
**gpt-oss:20b** (Populated, 1207 chars):  
> **** The purpose of this table is to perform a sensitivity analysis for landmark time-specific mortality using all participants lost to follow-up to assess the robustness of the treatment effect. This table supports the primary efficacy analysis by evaluating whether the inclusio

### TLF summary / Table S22 Primary endpoint: coefficients of the time to event (mortality) analysis in the as-treated analysis
**gemma4:31b** (Populated, 1492 chars):  
> **Table S22. Primary endpoint: coefficients of the time to event (mortality) analysis in the as-treated analysis** The purpose of this table is to present the hazard ratios and associated confidence intervals for the primary endpoint of mortality in the as-treated analysis, asses
**gpt-oss:20b** (Populated, 1606 chars):  
> **Table S22. Primary endpoint: coefficients of the time to event (mortality) analysis in the as-treated analysis** The purpose of this table is to present the coefficients from the time to event analysis for mortality using the as-treated population, evaluating the impact of the 

### TLF summary / Table S23. Participants with one or more Adverse Events during the first 15 days of follow-up
**gemma4:31b** (Populated, 1551 chars):  
> **** The purpose of this table is to summarize the incidence of adverse events and specific hematologic and renal safety parameters during the first 15 days of follow-up for participants in the Valganciclovir (N=276) and Non-valganciclovir (N=282) groups. This table supports the 
**gpt-oss:20b** (Populated, 1742 chars):  
> **** The purpose of this table is to summarize the incidence of adverse events (AEs) and specific hematologic and renal safety parameters during the first 15 days of follow-up to evaluate the short-term safety profile of valganciclovir compared to non-valganciclovir treatment. Th

### TLF summary / Table S24. Adverse events during the first 15 days of follow-up
**gemma4:31b** (Populated, 1193 chars):  
> **** The purpose of this table is to summarize the risk and incidence rates of adverse events during the initial 15 days of follow-up across the study groups. This table supports Section 12.2.2 by providing a detailed assessment of early safety signals and hematologic events to d
**gpt-oss:20b** (Populated, 1258 chars):  
> **** The purpose of this table is to summarize the relative risk and rate of adverse events occurring within the first 15 days of follow-up. This table supports the safety analysis by identifying early-onset treatment-emergent events and evaluating whether specific hematologic or

### TLF summary / Table S25. Neutropenia events occurred during the first 15 days of follow-up
**gemma4:31b** (Populated, 1403 chars):  
> **** The purpose of this table is to summarize the characteristics and outcomes of neutropenia events during the first 15 days of follow-up for participants in the Non valganciclovir arms (N=26) and valganciclovir arms (N=46). This table supports the safety analysis by comparing 
**gpt-oss:20b** (Populated, 1738 chars):  
> **** The purpose of this table is to summarize the characteristics and outcomes of neutropenia events occurring during the first 15 days of follow-up for participants in the Non valganciclovir arms (N=26) and valganciclovir arms (N=46). This table supports the safety analysis in 

### TLF summary / Table S26. Anaemia events occurred during the first 15 days of follow-up
**gemma4:31b** (Populated, 1675 chars):  
> **** The purpose of this table is to summarize the characteristics and outcomes of anaemia adverse events (AEs) occurring within the first 15 days of follow-up, comparing participants in the non-valganciclovir arm (N=79) and the valganciclovir arms (N=102). This table supports th
**gpt-oss:20b** (Populated, 1774 chars):  
> **** The purpose of this table is to compare the characteristics, severity, and outcomes of anaemia events between participants in the non-valganciclovir arm (N=79) and the valganciclovir arms (N=102). This table supports the safety analysis by evaluating whether the occurrence a

### TLF summary / Table S27. Breakdown of infectious adverse events requiring antimicrobial treatment and other adverse event
**gemma4:31b** (Populated, 2355 chars):  
> **** The purpose of this table is to document the incidence of infectious diseases requiring antimicrobial treatment, liver function alterations, neurologic alterations, suspected TB-related IRIS, and other adverse events among participants across the two treatment groups (N=995/
**gpt-oss:20b** (Populated, 2327 chars):  
> **** The purpose of this table is to document the incidence of infectious diseases requiring antimicrobial treatment, liver function alterations, neurologic alterations, suspected TB-related IRIS, and other AEs among participants (N=2049), comparing those who did not receive valg

### TLF summary / Table S3 Demographic and Clinical Characteristics at Baseline (factorial-group analyses)
**gemma4:31b** (Populated, 2050 chars):  
> The purpose of this table is to summarize the demographic and clinical characteristics of randomized participants at baseline across four treatment groups: SoC (N=142), Empirical TB Treatment + SoC (N=140), Valganciclovir + SoC (N=140), and Valganciclovir + Empirical TB Treatment
**gpt-oss:20b** (Populated, 2194 chars):  
> The purpose of this table is to summarize the demographic and clinical characteristics of randomized participants at baseline across the four treatment groups: SoC (N=142), Empirical TB Treatment + SoC (N=140), Valganciclovir + SoC (N=140), and Valganciclovir + Empirical TB Treat

### TLF summary / Table S4 Laboratory characteristics at baseline
**gemma4:31b** (Populated, 1364 chars):  
> **Table S4. Laboratory characteristics at baseline** The purpose of this table is to summarize the baseline laboratory characteristics of participants across the two treatment groups, including those receiving valganciclovir (N=276) and those in the non-valganciclovir group (N=28
**gpt-oss:20b** (Populated, 1218 chars):  
> **Table S4. Laboratory characteristics at baseline** The purpose of this table is to summarize the baseline laboratory characteristics of participants across the total population and the two treatment groups: Valganciclovir (N=276) and Non-valganciclovir (N=282). This table suppo

### TLF summary / Table S5 Characteristics of patients who died
**gemma4:31b** (Populated, 1297 chars):  
> **Table S5. Characteristics of patients who died** The purpose of this table is to summarize the characteristics of patients who died during the trial across different enrolling countries and causes of death, comparing those who received valganciclovir (N=119) and those who recei
**gpt-oss:20b** (Populated, 1231 chars):  
> **Table S5. Characteristics of patients who died** The purpose of this table is to summarize the characteristics of participants who died during the trial, stratified by treatment group, to evaluate the distribution of mortality across enrolling sites and the primary causes of de

### TLF summary / Table S6 Coefficients for Cox proportional model
**gemma4:31b** (Populated, 1674 chars):  
> **Table S6. Coefficients for Cox proportional model** The purpose of this table is to present the coefficients from the Cox proportional hazards model to identify factors associated with the primary outcome. This table supports the efficacy analysis by evaluating the impact of th
**gpt-oss:20b** (Populated, 1449 chars):  
> **Table S6. Coefficients for Cox proportional model** The purpose of this table is to present the coefficients from the Cox proportional hazards model to evaluate the impact of treatment and various baseline covariates on the study outcome. This table supports the primary analysi

### TLF summary / Table S7 Primary endpoint: coefficients of the time to event (mortality) analysis
**gemma4:31b** (Populated, 1628 chars):  
> **Table S7. Primary endpoint: coefficients of the time to event (mortality) analysis** The purpose of this table is to present the results of the time to event analysis for mortality, examining the impact of treatment and various baseline covariates on participant survival. This 
**gpt-oss:20b** (Populated, 1557 chars):  
> **Table S7. Primary endpoint: coefficients of the time to event (mortality) analysis** The purpose of this table is to present the coefficients from the time to event analysis for mortality, evaluating the impact of the interventional product and various baseline covariates on th

### TLF summary / Table S8 Primary endpoint: coefficients of the short-term (15-days mortality) analysis. Logistic regression
**gemma4:31b** (Populated, 1772 chars):  
> **Table S8. Primary endpoint: coefficients of the short-term (15-days mortality) analysis. Logistic regression** The purpose of this table is to present the coefficients from the logistic regression analysis used to evaluate the primary endpoint of short-term (15-days) mortality.
**gpt-oss:20b** (Populated, 1553 chars):  
> **Table S8. Primary endpoint: coefficients of the short-term (15-days mortality) analysis. Logistic regression** The purpose of this table is to present the coefficients from the logistic regression analysis evaluating the primary endpoint of short-term (15-days) mortality. This 

### TLF summary / Table S9 Primary endpoint: coefficients of the time to event (mortality) analysis excluding deaths occurred
**gemma4:31b** (Populated, 1549 chars):  
> **Table S9. Primary endpoint: coefficients of the time to event (mortality) analysis excluding deaths occurred** The purpose of this table is to present the unadjusted and adjusted hazard ratios for the primary endpoint of time to event (mortality), accounting for potential confo
**gpt-oss:20b** (Populated, 1550 chars):  
> **Table S9. Primary endpoint: coefficients of the time to event (mortality) analysis excluding deaths occurred** The purpose of this table is to present the coefficients for the time to event (mortality) analysis, excluding deaths that had already occurred, to identify predictors
