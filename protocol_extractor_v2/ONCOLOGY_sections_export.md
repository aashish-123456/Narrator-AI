# CSR section population — Oncology (MED1-202201) — protocol+SAP embedded + tables

- **Package id:** `oncology`
- **Wall time:** 204.8s
- **Gate status:** VALID · can_generate=True

## Summary table

| Section / field | Status | Chars | Source | Note |
| --- | --- | ---: | --- | --- |
| §1 / Study title | Populated | 152 | protocol |  |
| §1 / Name of Test Drug | Partial | 7 | protocol |  |
| §1 / Indication studied | Populated | 153 | protocol |  |
| §1 / Study description | Populated | 70 | protocol |  |
| §1 / Sponsors | Populated | 56 | protocol |  |
| §1 / Protocol Number | Partial | 11 | protocol |  |
| §1 / Clinical Phase | Empty / gated | 0 | todo |  |
| §1 / Study dates | Empty / gated | 0 | todo |  |
| §1 / Investigators | Partial | 31 | protocol |  |
| §1 / Medical Officer | Empty / gated | 0 | todo |  |
| §1 / Sponsor signatory | Populated | 60 | protocol |  |
| §1 / GCP Statement | Populated | 123 | boilerplate |  |
| §1 / Date of report | Empty / gated | 0 | todo |  |
| §2 / Name of Sponsor | Populated | 56 | protocol |  |
| §2 / Name of Finished Product | Partial | 7 | protocol |  |
| §2 / Name of Active Ingredient(s) | Partial | 31 | protocol |  |
| §2 / Title of Study | Populated | 152 | protocol |  |
| §2 / Investigator(s) | Populated | 322 | protocol |  |
| §2 / Study centre(s) | Populated | 929 | protocol |  |
| §2 / Publication (reference) | Empty / gated | 0 | todo |  |
| §2 / Study period — From | Empty / gated | 0 | todo |  |
| §2 / Study period — To | Empty / gated | 0 | todo |  |
| §2 / Phase of development | Partial | 31 | protocol |  |
| §2 / Objectives — Primary | Populated | 108 | protocol |  |
| §2 / Objectives — Secondary | Populated | 1280 | protocol |  |
| §2 / Methodology | Populated | 469 | protocol |  |
| §2 / Number of patients — Planned | Partial | 27 | protocol |  |
| §2 / Number of patients — Analysed | Empty / gated | 0 | todo |  |
| §2 / Diagnosis and main criteria for inclusion | Populated | 204 | protocol |  |
| §2 / Test product, dose and mode of administration | Populated | 53 | protocol |  |
| §2 / Duration of treatment | Partial | 5 | protocol |  |
| §2 / Criteria for evaluation — Primary / Efficacy | Partial | 28 | protocol |  |
| §2 / Criteria for evaluation — Secondary / Safety | Populated | 1112 | protocol |  |
| §2 / Statistical methods | Populated | 324 | protocol |  |
| §4 / Abbreviations | Partial | 8 | protocol+LLM |  |
| §5 / Independent Ethics Committee Approval | Populated | 109 | protocol/extract |  |
| §5 / Ethical Conduct of the Study | Empty / gated | 0 | protocol/extract |  |
| §5 / Patient Information and Consent | Empty / gated | 0 | protocol/extract |  |
| §5 / Regulatory Approval | Partial | 21 | protocol/extract |  |
| §6 / sponsor#1 | Populated | 56 | protocol/extract |  |
| §6 / sponsor#2 | Populated | 60 | protocol/extract |  |
| §6 / principal investigator#1 | Partial | 31 | protocol/extract |  |
| §7 / Introduction | Populated | 779 | protocol |  |
| §7.1 / Therapeutic area | Populated | 11439 | protocol |  |
| §7.2 / Rationale | Populated | 1511 | protocol |  |
| §8 / Objectives | Populated | 9444 | protocol/extract |  |
| §9.1 / Study design | Populated | 342 | protocol |  |
| §9.1.1 / Study timing | Empty / gated | 0 | todo |  |
| §9.1.2 / Study location | Empty / gated | 0 | todo |  |
| §9.3.1 / Inclusion | Populated | 391 | protocol |  |
| §9.3.2 / Exclusion | Populated | 989 | protocol |  |
| §9.4 / Treatments | Populated | 1634 | protocol/extract |  |
| §9.5.1 / Schedule of assessments | Populated | 169823 | protocol/extract | 4 SoA page image(s) |
| §9.5 / Variables (§9.5.3) | Populated | 8000 | protocol/extract |  |
| §9.6 / Data quality | Populated | 5047 | protocol |  |
| §9.7.1 / Statistical methods (SAP) | Empty / gated | 0 | embedded SAP in protocol |  |
| §10 / Study population (plan) | Populated | 1510 | protocol/extract |  |
| 10 / Planned context | Populated | 895 | GENERATED |  |
| 10.1 / Planned context | Populated | 1066 | GENERATED |  |
| 10.2 / Planned context | Populated | 795 | GENERATED |  |
| 11 / Planned context | Populated | 881 | GENERATED |  |
| 11.1 / Planned context | Populated | 477 | GENERATED |  |
| 11.2 / Planned context | Populated | 984 | GENERATED |  |
| 11.4 / Planned context | Populated | 699 | GENERATED |  |
| 11.5 / Planned context | Populated | 854 | GENERATED |  |
| 12 / Planned context | Populated | 1224 | GENERATED |  |
| 12.1 / Planned context | Populated | 821 | GENERATED |  |
| 12.2 / Planned context | Populated | 875 | GENERATED |  |
| 12.2.1 / Planned context | Populated | 969 | GENERATED |  |
| 12.2.2 / Planned context | Populated | 813 | GENERATED |  |
| 12.2.3 / Planned context | Populated | 1087 | GENERATED |  |
| 12.2.4 / Planned context | Populated | 618 | GENERATED |  |
| 12.3 / Planned context | Populated | 725 | GENERATED |  |
| 12.4 / Planned context | Populated | 708 | GENERATED |  |
| 12.5 / Planned context | Populated | 907 | GENERATED |  |
| 12.5.1 / Planned context | Populated | 431 | GENERATED |  |
| 12.6 / Planned context | Populated | 298 | GENERATED |  |
| 12.7 / Planned context | Populated | 1002 | GENERATED |  |
| §10.1 / Disposition (results) | Partial | 15 | TLF coverage |  |
| §11 / Efficacy narrative | Populated | 2902 | protocol/extract |  |
| §11.5 / Efficacy results body | Partial | 10 | TLF |  |
| §12.2.1 / AE framework | Populated | 2364 | protocol |  |
| §12.3 / SAEs | Populated | 2231 | protocol |  |
| §12.4 / Deaths | Empty / gated | 0 | todo |  |
| §14 / TLF inventory | Populated | 42 | deterministic |  |
| TLF / Table | Populated | 880 | LLM+TLF |  |
| TLF / Table | Populated | 1140 | LLM+TLF |  |
| TLF / Table | Populated | 1052 | LLM+TLF |  |
| TLF / Table | Populated | 879 | LLM+TLF |  |
| TLF / Table | Populated | 740 | LLM+TLF |  |
| TLF / Table | Populated | 955 | LLM+TLF |  |
| TLF / Table | Populated | 783 | LLM+TLF |  |
| TLF / Table | Populated | 786 | LLM+TLF |  |
| TLF / Table | Populated | 1225 | LLM+TLF |  |
| TLF / Table | Populated | 807 | LLM+TLF |  |
| TLF / Table | Populated | 1158 | LLM+TLF |  |
| TLF / Table | Populated | 1059 | LLM+TLF |  |
| TLF / Table | Populated | 961 | LLM+TLF |  |

## Package documents

- **TLF** `Oncology study tables..pdf` → UNKNOWN

### Logical sources (embedded SAP)
- PROTOCOL pages 1–51 (SEPARATE_DOCUMENT, conf=0.0)
- SAP pages 52–65 (EMBEDDED, conf=0.92)

---

# Clinical Study Report

**Real time use of artificial intelligence (CAD EYE) in the colorectal cancer surveillance of Lynch syndrome patients – an international multicenter trial**

MED1-202201

[Dd month yyyy]

**CONFIDENTIAL**

---

## 1  TITLE PAGE

**Study title:** Real time use of artificial intelligence (CAD EYE) in the colorectal cancer surveillance of Lynch syndrome patients – an international multicenter trial

**Name of Test Drug:** CAD EYE

**Indication studied:** Male and female patients with diagnosis of Lynch syndrome ((likely-) pathogenic germline variant in MLH1, MSH2, MSH6, PMS2, 3` region of the EpCAM gene).

**Study description:** International multicenter, randomized, controlled, open-label, two-arm

**Sponsors:** University Hospital Bonn, Venusberg-Campus 1, 53127 Bonn

**Protocol Number:** MED1-202201

**Clinical Phase:** _[to be completed — Not stated in the protocol]_

**Study dates:** _[to be completed — Actual first/last patient dates — known only after the study]_

**Investigators:** Prof. Dr. med. Jacob Nattermann

**Medical Officer:** _[to be completed — Sponsor's medical monitor — from the delegation log or CTA]_

**Sponsor signatory:** Prof. Dr. med. Jacob Nattermann, Principle Investigator (PI)

**GCP Statement:** This study was performed in compliance with ICH Good Clinical Practise (GCP) including the archiving of essential documents

**Date of report:** _[to be completed — Date this CSR is issued]_


---

| Field | Detail |
| --- | --- |
| Name of Sponsor | University Hospital Bonn, Venusberg-Campus 1, 53127 Bonn |
| Name of Finished Product | CAD EYE |
| Name of Active Ingredient(s) | Not applicable (medical device) |
| Title of Study | Real time use of artificial intelligence (CAD EYE) in the colorectal cancer surveillance of Lynch syndrome patients – an international multicenter trial |
| Investigator(s) | Prof. Dr. med. Jacob Nattermann; Prof. Dr. med. Jochen Weigt; Dr. med. Deepak Vangala; Prof. Dr. med. Albrecht Hoffmeister; Prof. Dr. Evelien Dekker; Dr. Maria Pellisé Urquiza; Dr. Francesc Balaguer Prunes; Prof. Dr Cesare Hassan; Prof. Dr Alessandro Repici; Prof. Dr. Raf Bisschops; Dr. C. Engel; Dr. med. Robert Hüneburg |
| Study centre(s) | Germany: Prof. Dr. med. Jacob Nattermann / Dr. med. Robert Hüneburg, Universitätsklinikum Bonn, Bonn; Prof. Dr. med. Jochen Weigt / Prof. Dr. med. Alexander Link, Otto-von-Guericke-Universität, Magdeburg; Dr. med. Deepak Vangala / Dr. med. Michael Steckstor, Ruhr-Universität Bochum, Bochum; Prof. Dr. med. Albrecht Hoffmeister / PD Dr. med. Marcus Hollenbach, Universitätsklinikum Leipzig, Leipzig; Prof. Dr. med. Thomas Rösch, Universitätsklinikum Hamburg-Eppendorf, Hamburg; PD Dr. med. Arne Kandulski, Universitätsklinikum Regensburg, Regensburg<br>Netherlands: Prof. Dr. Evelien Dekker MD PhD, Amsterdam University Medical Centers, Amsterdam<br>Spain: Dr. Maria Pellisé Urquiza MD, PHD / Dr. Francesc Balaguer Prunes, Hospital Clinic de Barcelona, Barcelona<br>Italy: Prof. Dr Cesare Hassan MD, PhD / Prof. Dr Alessandro Repici MD, IRCCS Istituto Clinico Humanitas, Rozzano<br>Belgium: Prof. Dr. Raf Bisschops MD, PhD, UZ Leuven, Leuven † |
| Publication (reference) | _[to be entered]_ |
| Study period | **From:** _[to be entered]_<br>**To:** _[to be entered]_ |
| Phase of development | Not applicable (medical device) |
| Objectives | **Primary:** To compare adenoma detection rate (ADR) with versus without real-time automated detection (CAD EYE Fujifilm)<br>**Secondary:** To compare the size, morphology and histology of adenomas detected and resected in both arms of the study in terms of mean/absolute num-ber and anatomical localisation (proximal/distal) To compare the size, morphology and histology of advanced adeno-mas detected and resected in both arms of the study in terms of mean/absolute number, detection rate and anatomical localisation (proximal/distal) To compare the size, morphology and histology of serrated polyps (sessile serrated lesions, hyperplastic polyps, traditional serrated ade-nomas) detected and resected in both arms of the study in terms of mean/absolute number, detection rate and anatomical localisation (proximal/distal) To compare the size, morphology and histology of polyps detected and resected in both arms of the study in terms of mean/absolute number, detection rate and anatomical localisation (proximal/distal) To compare detection rate and mean/absolute number of adenomas and serrated polyps (sessile serrated lesions, hyperplastic polyps, tra-ditional serrated adenomas) with and without CAD EYE depending on center/previous experience using artificial intelligence systems To compare detection of colorectal cancer with and without CAD EYE To compare examination/procedure times with and without CAD EYE |
| Methodology | An international, multicenter, randomized, controlled, open-label, two-arm trial. Patients with Lynch syndrome undergoing surveillance colonoscopy are randomized to either high-definition white-light endoscopy (HD-WLE) alone or HD-WLE assisted by the CAD EYE AI system. The procedure consists of a screening phase, a single-day intervention (endoscopic examination), and a 30-day follow-up period via telephone for histopathology reporting and adverse event assessment. † |
| Number of patients | **Planned:** 764 planned (724 evaluable)<br>**Analysed:** _[to be entered]_ |
| Diagnosis and main criteria for inclusion | Diagnosis of Lynch-syndrome (presence of a (likely-) pathogenic germline variant in MLH1, MSH2, MSH6, PMS2; deletion in the 3` region of the EPCAM gene) undergoing surveillance colonoscopy; age ≥18 years. † |
| Test product, dose and mode of administration | CAD EYE, endoscopic video image interpretive software † |
| Duration of treatment | 1 day † |
| Criteria for evaluation | **Primary / Efficacy:** Adenoma detection rate (ADR) †<br>**Secondary / Safety:** Total/mean number and size of detected adenomas<br>Detection rate, mean and total number of polyps<br>Detection rate, mean and total number of advanced adenomas<br>Detection rate, number of adenomas in relation to morphology (according to Paris classification)<br>Detection rate and number of colorectal carcinomas<br>Detection rate, mean and total number of sessile serrated lesions<br>Detection rate, total and mean number of proximal serrated polyps<br>Detection rate, total and mean number of proximal adenomas<br>Detection rate, total and mean number of sessile serrated lesions, adenomas and carcinomas in dependence to the previous colonoscopy result and interval and underlying pathogenic variant<br>Detection rate, total and mean number of sessile serrated lesions, adenomas and carcinomas in dependence to previous CAD EYE experience and/or center<br>Mean examination/procedure time with and without CAD EYE system (examination time and time of endoscopic therapy)<br>Specificity and sensitivity of the polyp differentiation mode of the CAD EYE system<br>Occurrence of (serious) adverse events<br>Rate of false positives of the CADEYE system † |
| Statistical methods | A total of 764 subjects are to be randomized (382 per group) to provide 724 evaluable subjects, achieving 80% power to detect an increase in ADR from 26.1% to 36.0% using a two-sided alpha significance level of 0.05. The primary analysis will be performed using Fisher's exact test. Sample size was calculated using PASS 11. † |

† Model-assisted or summarized — see cell provenance; verify against final amendment / SAP.

---

## §4 Abbreviations (sample)

| Abbreviation | Definition or Term |
| --- | --- |
| ADE | Adverse device effect |
| Adenoma detection rate | Proportion of patients with at least one colo |
| ADR | adenoma detection rate |
| AE | Adverse event |
| AEs | adverse events |
| AGREE | AEs in gastrointestinal endoscopy |
| AI | Artificial Intelligence † |
| ASADE | Anticipated serious adverse device effect |
| BBPS | Boston Bowel Preparation Score |
| BfArM | Bundesinstitut für Arzneimittel und Medizinprodukte † |
| BL | Baseline † |
| BLI | Bioluminescence Imaging † |
| BMJ | British Medical Journal † |
| CA | Competent authority |
| CAD | Coronary Artery Disease † |
| CE | Conformité Européenne † |
| CI | Confidence Interval † |
| CIO | Center for Integrated Oncology |
| CONSORT | Consolidated Standards of Reporting Trials † |
| CRA | Clinical Research Associate † |
| CRC | Colorectal cancer |
| CRF | Case Report Form † |
| CTC | Circulating Tumor Cell † |
| DIN | Deutsches Institut für Normung † |
| DNA | Deoxyribonucleic Acid † |

*† Full form supplied by AI (not stated in the source documents) — review before finalizing.*

---

## §5 Ethics

### 5.1 Independent Ethics Committee Approval

[To be completed — per-site independent ethics committee / IRB approval dates and Table I from study records]

### 5.2 Ethical Conduct of the Study

_[empty — manual entry]_

### 5.3 Patient Information and Consent

_[empty — manual entry]_

### 5.4 Regulatory Approval

Protocol: MED1-202201

---

## §6 Personnel

| Role | Name and affiliation |
| --- | --- |
| principal investigator#1 | Prof. Dr. med. Jacob Nattermann |
| sponsor#1 | University Hospital Bonn, Venusberg-Campus 1, 53127 Bonn |
| sponsor#2 | Prof. Dr. med. Jacob Nattermann, Principle Investigator (PI) |

---

## §14 TLF items (13)

### Table

|  |  |
| :--- | :---: |
| Routinely performing LS surveillance | 37/37 (100·0%) |
| **Training in optical diagnosis and chromoendoscopy** |  |
| Yes | 37/37 (100·0%) |
| **Previous CADe experience** |  |
| ≤50 procedures | 11/37 (29·7%) |
| >50 procedures | 26/37 (70·3%) |
| Caecal intubation rate | 96% (95–98) |
| Historical adenoma detection rate in average risk screening (ADR) | 55% (35–65) |

### Table

| Centre | HD-WL n/N (%) [95% CI] | CADe n/N (%) [95% CI] | Overall n/N (%) [95% CI] |
| :--- | :---: | :---: | :---: |
| Centre A | 69/192 (35·9) [29·5–42·9] | 71/186 (38·2) [31·5–45·3] | 140/378 (37·0) [32·3–42·0] |
| Centre B | 2/10 (20·0) [5·7–51·0] | 1/9 (11·1) [2·0–43·5] | 3/19 (15·8) [5·5–37·6] |
| Centre C | 1/3 (33·3) [6·1–79·2] | 1/3 (33·3) [6·1–79·2] | 2/6 (33·3) [9·7–70·0] |
| Centre D | 1/6 (16·7) [3·0–56·4] | 0/6 (0·0) [0·0–39·0] | 1/12 (8·3) [1·5–35·4] |
| Centre E | 0/6 (0·0) [0·0–39·0] | 1/5 (20·0) [3·6–62·4] | 1/11 (9·1) [1·6–37·7] |
| Centre F | 0/2 (0·0) [0·0–65·8] | 0/2 (0·0) [0·0–65·8] | 0/4 (0·0) [0·0–48·9] |
| Centre G | 33/122 (27·0) [19·9–35·4] | 40/123 (32·5) [24·7–41·4] | 73/245 (29·8) [24·3–35·9] |
| Centre H | 7/23 (30·4) [15·6–50·9] | 8/26 (30·8) [16·5–50·0] | 15/49 (30·6) [19·3–44·8] |
| Centre I | 1/5 (20·0) [3·6–62·4] | 1/4 (25·0) [4·6–69·9] | 2/9 (22·2) [6·3–54·7] |
| Overall | 114/369 (30·9) [26·4–35·8] | 123/364 (33·8) [29·1–38·8] | 237/733 (32·3) [29·0–35·8] |
| Centre A | 29/192 (15·1) [10·6–20·7] | 23/186 (12·4) [8·2–17·7] | 52/378 (13·8) [10·6–17·5] |
| Centre B | 0/10 (0·0) [0·0–27·8] | 0/9 (0·0) [0·0–29·9] | 0/19 (0·0) [0·0–16·8] |
| Centre C | 0/3 (0·0) [0·0–56·1] | 0/3 (0·0) [0·0–56·1] | 0/6 (0·0) [0·0–39·0] |
| Centre D | 0/6 (0·0) [0·0–39·0] | 0/6 (0·0) [0·0–39·0] | 0/12 (0·0) [0·0–24·2] |
| Centre E | 0/6 (0·0) [0·0–39·0] | 0/5 (0·0) [0·0–43·4] | 0/11 (0·0) [0·0–25·9] |
| Centre F | 0/2 (0·0) [0·0–65·8] | 0/2 (0·0) [0·0–65·8] | 0/4 (0·0) [0·0–49·0] |
| Centre G | 8/122 (6·6) [3·1–12·0] | 9/123 (7·3) [3·7–12·9] | 17/245 (6·9) [4·3–10·6] |
| Centre H | 3/23 (13·0) [3·8–30·9] | 3/26 (11·5) [3·4–27·7] | 6/49 (12·2) [5·3–23·5] |
| Centre I | 0/5 (0·0) [0·0–43·4] | 0/4 (0·0) [0·0–49·0] | 0/9 (0·0) [0·0–29·9] |
| Overall | 40/369 (10·8) [8·0–14·3] | 35/364 (9·6) [6·9–13·0] | 75/733 (10·2) [8·2–12·6] |
| E01 | A | 53/136 (39·0) [31·2–47·4] | 59/132 (44·7) [36·5–53·2] |
| E02 | A | 16/55 (29·1) [18·8–42·1] | 12/54 (22·2) [13·2–

### Table

| Outcome | HD-WL | CADe | Effect estimate (95% CI) | p value |
| :--- | :---: | :---: | :---: | :---: |
| ADR, n/N (%) | 102/314 (32·5) | 111/309 (35·9) | OR 1·16 (0·83–1·63) | 0·383 |
| Adenoma count, mean (SD) | 0·6 (1·1) | 0·6 (1·0) | RR 1·04 (0·80–1·35) | 0·788 |
| SSL-DR, n/N (%) | 37/314 (11·8) | 32/309 (10·4) | OR 0·89 (0·53–1·48) | 0·644 |
| SSL count, mean (SD) | 0·1 (0·4) | 0·1 (0·4) | RR 0·90 (0·56–1·43) | 0·645 |

### Table

|  |  |  |  |  |
| :--- | :---: | :---: | :---: | :---: |
| MLH1 | 30/96 (31.3) [22.9-41.0] | 36/98 (36.7) [27.8-46.6] | 9/96 (9.4) [5.0-17.0] | 15/98 (15.3) [9.5-23.7] |
| MSH2/EPCAM | 38/128 (29.7) [22.5-38.1] | 43/123 (35.0) [27.1-43.8] | 11/128 (8.6) [4.9-14.7] | 15/123 (12.2) [7.5-19.3] |
| MSH6 | 35/97 (36.1) [27.2-46.1] | 32/98 (32.7) [24.3-42.3] | 12/97 (12.4) [7.2-20.5] | 5/98 (5.1) [2.2-11.3] |
| PMS2 | 11/48 (22.9) [13.7-35.9] | 12/45 (26.7) [16.1-41.0] | 2/48 (4.2) [1.2-14.0] | 2/45 (4.4) [1.2-14.8] |
| Overall | 114/369 (30.9) [26.4-35.8] | 123/364 (33.8) [29.1-38.8] | 34/369 (9.2) [6.6-12.7] | 37/364 (10.2) [7.5-13.7] |

### Table

|  |  |  |  |  |
| :--- | :---: | :---: | :---: | :---: |
| MLH1 | 10/96 (10·4) [5·8–18·1] | 7/98 (7·1) [3·5–13·9] | 3/96 (3·1) [1·1–8·8] | 2/98 (2·0) [0·6–7·2] |
| MSH2/EPCAM | 12/128 (9·4) [5·5–15·6] | 11/123 (8·9) [5·1–15·1] | 3/128 (2·3) [0·8–6·7] | 4/123 (3·3) [1·3–8·1] |
| MSH6 | 14/97 (14·4) [8·8–22·8] | 11/98 (11·2) [6·4–19·0] | 4/97 (4·1) [1·6–10·1] | 2/98 (2·0) [0·6–7·2] |
| PMS2 | 4/48 (8·3) [3·3– 19·6] | 6/45 (13·3) [6·3–26·3] | 0/48 (0·0) [0·0–7·4] | 0/45 (0·0) [0·0–7·9] |
| Overall | 40/369 (10·8) [8·0–14·5] | 35/364 (9·6) [7·0–13·1] | 10/369 (2·7) [1·5–4·9] | 8/364 (2·2) [1·1–4·3] |

### Table

|  | HD-WL (n = 7) | CADe (n = 5) | Total (n = 12) |
| :--- | :---: | :---: | :---: |
| Age, median (IQR) | 55 (39–77) | 55 (47–58) | 55 (39–77) |
| Female sex, n (%) | 1 (14·3) | 4 (80·0) | 5 (41·7) |
| Previous colorectal cancer, n (%) | 3 (42·9) | 2 (40·0) | 5 (41·7) |

### Table

|  |  |  |  |
| :--- | :---: | :---: | :---: |
| Early stage (Tis–T1) | 1 (14·3) | 4 (80·0) | 5 (41·7) |
| Intermediate stage (T2) | 1 (14·3) | 0 (0) | 1 (8·3) |
| Advanced stage (T3–T4) | 3 (42·9) | 0 (0) | 3 (25·0) |
| Metastatic disease (M1) | 0 (0) | 1 (20·0) | 1 (8·3) |

### Table

|  |  |  |  |
| :--- | :---: | :---: | :---: |
| MLH1 | 2 (28.6) | 5 (100) | 7 (58.3) |
| MSH2 | 4 (57.1) | 0 (0) | 4 (33.3) |
| MSH6 | 1 (14.3) | 0 (0) | 1 (8.3) |

### Table

| Parameter | HD-WL (n = 369) | CADe (n = 364) |
| :--- | :---: | :---: |
| Sedation, n (%) |  |  |
| Any sedation, n (%) | 368 (99·7) | 361 (99·2) |
| Propofol, n (%) | 264 (71·7) | 253 (70·1) |
| Midazolam and/or fentanyl, n (%) | 102 (27·7) | 109 (30·2) |
| Buscopan use, n (%) | 47 (12·7) | 48 (13·2) |
| **Procedure characteristics** |  |  |
| Procedure time, min — mean (SD) | 26·5 (12·2) | 26·5 (9·9) |
| Examination time, min — mean (SD) | 19·1 (10·6) | 19·4 (8·4) |
| Caecal intubation time, min — mean (SD) | 7·4 (5·3) | 7·1 (4·4) |
| Withdrawal time*, min — mean (SD) | 14·8 (4·8) | 15·3 (5·1) |
| Intervention time, min — mean (SD) | 4·3 (8·5) | 4·1 (6·4) |

### Table

|  |  |  |
| :--- | :---: | :---: |
| 1 No discomfort | 295 (79.9) | 300 (82.4) |
| 2 Mild discomfort (1–2 episodes) | 58 (15.7) | 59 (16.2) |
| 3 Mild discomfort (>2 episodes) | 13 (3.5) | 3 (0.8) |
| 4 Significant discomfort | 3 (0.8) | 2 (0.5) |
| 5 Extreme discomfort | 0 (0) | 0 (0) |

### Table

| Propofol use | ADR HD-WL n/N (%) [95% CI] | ADR CADe n/N (%) [95% CI] | Overall ADR n/N (%) [95% CI] | SSL-DR HD-WL n/N (%) [95% CI] | SSL-DR CADe n/N (%) [95% CI] | Overall SSL-DR n/N (%) [95% CI] |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| No | 28/104 (26·9) [19·1–36·0] | 35/108 (32·4) [24·1–41·6] | 63/212 (29·7) [23·9–36·1] | 6/104 (5·8) [2·4–11·5] | 6/108 (5·6) [2·4–11·1] | 12/212 (5·7) [3·1–9·4] |
| Yes | 85/264 (32·2) [26·8–38·0] | 88/253 (34·5) [29·1–40·8] | 173/517 (33·5) [29·5–37·6] | 34/264 (12·9) [9·2–17·3] | 29/253 (11·5) [8·0–15·8] | 63/517 (12·2) [9·6–15·2] |
| Overall | 113/368 (30·7) [26·2–35·6] | 123/361 (34·1) [29·3–39·1] | 236/729 (32·4) [29·1–35·8] | 40/368 (10·9) [8·0–14·4] | 35/361 (9·7) [7·0–13·1] | 75/729 (10·3) [8·2–12·7] |

### Table

| Histological / reference-standard classification | HD-WL n/N (%) | CADe n/N (%) | Total n/N (%) |
| :--- | :---: | :---: | :---: |
| Obvious rectosigmoid hyperplastic lesion | 178/685 (26.0) | 190/682 (27.9) | 368/1367 (26.9) |
| Normal mucosa | 94/685 (13.7) | 106/682 (15.5) | 200/1367 (14.6) |
| Other, e.g. inflammation | 25/685 (3.6) | 31/682 (4.5) | 56/1367 (4.1) |
| Hyperplastic polyp | 130/685 (19.0) | 112/682 (16.4) | 242/1367 (17.7) |
| Sessile serrated lesion | 48/685 (7.0) | 44/682 (6.5) | 92/1367 (6.7) |
| Tubular, tubulovillous, or villous adenoma | 203/685 (29.6) | 194/682 (28.4) | 397/1367 (29.0) |
| Colorectal cancer | 7/685 (1.0) | 5/682 (0.7) | 12/1367 (0.9) |
| Total evaluable lesions | 685 (100.0) | 682 (100.0) | 1367 (100.0) |

### Table

| First names | Surnames | Affiliations |
| :--- | :---: | :---: |
| Anne-Sophie | Layritz | 1 Department of Internal Medicine I, University Hospital Bonn, Bonn, Germany 2 National Center for Hereditary Tumor Syndromes, University Hospital Bonn, Bonn, Germany 3 Department of Integrated Oncology, Center for Integrated Oncology (CIO) Bonn, University Hospital Bonn |
| Kristin | Gehrmann | 1 Department of Internal Medicine I, University Hospital Bonn, Bonn, Germany 2 National Center for Hereditary Tumor Syndromes, University Hospital Bonn, Bonn, Germany 3 Department of Integrated Oncology, Center for Integrated Oncology (CIO) Bonn, University Hospital Bonn |
| Sonja | Haas | 1 Department of Internal Medicine I, University Hospital Bonn, Bonn, Germany 2 National Center for Hereditary Tumor Syndromes, University Hospital Bonn, Bonn, Germany 3 Department of Integrated Oncology, Center for Integrated Oncology (CIO) Bonn, University Hospital Bonn |
| Rebecca | Sturm | 1 Department of Internal Medicine I, University Hospital Bonn, Bonn, Germany 2 National Center for Hereditary Tumor Syndromes, University Hospital Bonn, Bonn, Germany 3 Department of Integrated Oncology, Center for Integrated Oncology (CIO) Bonn, University Hospital Bonn |
| Antonia | Schuler | 1 Department of Internal Medicine I, University Hospital Bonn, Bonn, Germany 2 National Center for Hereditary Tumor Syndromes, University Hospital Bonn, Bonn, Germany 3 Department of Integrated Oncology, Center for Integrated Oncology (CIO) Bonn, University Hospital Bonn |
| Dominik | Heling | 1 Department of Internal Medicine I, University Hospital Bonn, Bonn, Germany 2 National Center for Hereditary Tumor Syndromes, University Hospital Bonn, Bonn, Germany 3 Department of Integrated Oncology, Center for Integrated Oncology (CIO) Bonn, University Hospital Bonn |
| Dominik J | Kaczmarek | 1 Department of Internal Medicine I, University Hospital Bonn, Bonn, Germany 2 National Center for Hereditary Tumor Syndromes, Univers
