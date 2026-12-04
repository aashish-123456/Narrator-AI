# CSR §9.7 and §14 — full content export

**SAP (§9.7 source):** `C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf`
**TLF (§14 tables):** `C:\Users\aashish\Downloads\Tables and figures.pdf`

> SAP and TLF are the same files for all protocol rows below (mixed-package audit).

---

## §9.7 — Statistical analyses (full SAP lift)

**4** block(s) from `SAP_002(Common Warts).pdf`.

### §9.7 item 1: 9.5.1.1 Efficacy Endpoints

_CSR section tag: 9.5.1_

### 9.5.1.1 Efficacy Endpoints

The primary and secondary efficacy analyses will be carried out on the Safety Population.  Efficacy summaries will be supported by listings. Primary Efficacy Endpoint: Proportion of subjects who achieve complete clearance (PWA-0) of all identified warts at each analysis visit window by treatment group and treatment cycle. Four secondary efficacy endpoints are:

• Durability of response:  For subjects with all warts achieving a status of Clear (PWA=0), the number of weeks all warts remain clear by treatment group and treatment cycle.

• Mean per-subject percent of treated warts that are Clear (PWA=0) at each analysis visit by treatment group and treatment cycle.

• Proportion of subjects with a single wart at baseline whose wart is Clear (PWA=0) by analysis visit, treatment group, and treatment cycle.

• Median time to achieve onset of Clearance (PWA=0) for all treated warts by treatment group and treatment cycle.

#### 9.5.1.1.1 Primary Efficacy Analysis - Complete Clearance of All Warts

The primary efficacy summary will tabulate the number and percent of subjects achieve complete clearance (PWA=0) at each analysis visit by treatment group.  This analysis will also be done by treatment group and treatment cycle.  Treatment cycle start date can vary from subject to subject so analysis visits will be derived from period study day as described in Appendix A and Section 3.3.  All efficacy analyses will be descriptive and there will be no formal statistical test to compare treatment groups. Any identified common wart for a subject that has missing PWA data will be treated as not clear for the purpose of the primary efficacy analysis.  A sensitivity analysis will be carried out using observed data.

#### 9.5.1.1.2 Secondary Efficacy Analyses

##### 9.5.1.1.2.1 Durability of Response

Difference in time to recurrence of wart by treatment group is summarized using Kaplan Meier analysis.  This analysis will be done at overall study level and by treatment cycle.

• Overall Study Level: Time to recurrence will be presented graphically with a Kaplan Meier curve.  For this analysis, time to first recurrence in the study will only be included for each subject.  Subjects with no wart at the end of study will be censored.  The proportion of subjects that remain clear of warts at the end of the study will also be presented.

• By Treatment Cycle: For this analysis, time to first recurrence in the treatment cycle will only be included for each subject.  Subjects with no wart at the end of the treatment cycle will be censored. Kaplan-Meier estimates and associated confidence intervals are obtained using SAS statements consistent with the following syntax:

PROC LIFETEST ALPHA=.05;<br>TIME DAYS*CENSOR(1);<br>SURVIVAL OUT=SURV CONFTYPE=LOGLOG;<br>STRATA TREATMENT GROUP;

##### 9.5.1.1.2.2 Mean Per-Subject Percent Wart Cleared

Mean per-subject percent of treated warts that are Clear (PWA=0) at each analysis visit will be summarized descriptively by treatment group and treatment cycle.  Subjects with non-missing PWA values are only included.  For each subject, percent of cleared warts are computed before summarizing across subjects in a treatment group.  Data from subjects who begin treatment later in the study will be included once they start treatment. Treatment cycle start date can vary from subject to subject.

##### 9.5.1.1.2.3 Complete Clearance in Subjects With a Single Wart at Baseline

Proportion of subjects with a single wart at baseline whose wart is Clear (PWA=0) will be summarized descriptively by treatment cycle, analysis visit, and treatment group. Treatment cycle start date can vary from subject to subject.  Subjects with a single Wart in the beginning of treatment cycle and without a Wart assessment at the timepoint analyzed are assigned non-clearance.

##### 9.5.1.1.2.4 Time to Clearance of All Warts

The last secondary endpoint analyzed, the difference in time to clearance of all warts from start of a treatment cycle between treatment groups, is summarized using Kaplan Meier analysis.  Confidence intervals for clearance times are based upon the methods of Brookmeyer and Crowley1.  This analysis will be performed on a subject level by treatment cycle.  Treatment cycle start date can vary from subject to subject.  Subjects whose warts are not cleared at the end of a treatment cycle are censored. Kaplan-Meier estimates and associated confidence intervals are obtained using SAS statements as shown in Section 3.10.2.1.

---

### §9.7 item 2: 9.5.1.2 Safety Analyses

_CSR section tag: 9.5.1_

### 9.5.1.2 Safety Analyses

Safety summaries will be conducted on the Safety Population. The following sections detail the summaries performed on the safety data. Additional data handling rules including those for imputation of partially missing dates are provided in a separate SAP document pertaining to data handling and programming specifications. The baseline scores for laboratory assessments and local skin reactions will be the last non-missing value collected before first application of A-101 45% in this study.  For most subjects, Visit 1 laboratory measurements in this study are done on Visit 13 of parent double-blind study (A-101-WART-301 or A-101-WART-302).

#### 9.5.1.2.1 Extent of Exposure

The duration of treatment, the number of application days (i.e. the actual count of days where an application occurred), the mean applications per wart (for each subject the sum of all applications across all treated warts and all application days divided by the total number of treatments for all treated warts), and the total applications will be summarized using descriptive statistics (n, mean, SD, median, minimum and maximum). The percentage of total wart treatments that were performed in 1, 2 or 3 applications is also provided. Overall compliance is calculated as the total number of wart treatments performed during the treatment period (through date of last application to any wart) divided by the total number of wart treatments expected to be performed. The total number of warts treated is the sum of the retreatment and home application diary records completed times the number of warts assessed at baseline minus the number of warts scored as PWA=0 or having an LSR grade 3 at the most recent assessment (<= the date of the application).

#### 9.5.1.2.2 Adverse Events

Adverse events are coded using the MedDRA (Version 22) and are categorized by system organ class (SOC) and preferred term (PT).  Only treatment emergent adverse events are included in summary tabulations (i.e. adverse events occurring within 30 days of each application of study medication). All adverse events are included in the data listings including those that are not considered treatment emergent. To allow differentiation as to which study period an Adverse Event occurred, three categories are defined based upon onset date. Adverse Events that had onset dates prior to the first application of study medication are considered "prior”. Adverse events with onset dates on or within 30 days of an application of study medication are considered “treatment emergent”.  Events with onset dates more than 30 days after the most recent application of study medication are considered as "post-therapy."  In this study, subjects can possibly receive medication up to three cycles and multiple doses of medication within a treatment cycle.  The above rule will be applied to all known doses of medication while determining study period. Frequency tabulations are presented by MedDRA SOC and preferred term, for all adverse events; study treatment-related adverse events, adverse events resulting in discontinuation of study treatment, serious adverse events and adverse events by maximum severity. Adverse events resulting in discontinuation are those with ‘action taken’ recorded as ‘drug withdrawn’.

#### 9.5.1.2.3 Local Skin Reactions

The number of subjects with local skin reaction signs or symptoms that worsened by at least 1 grade from baseline any time after the first application of study medication will be tabulated by treatment group for each LSR as well any LSR. A separate summary limited to LSRs that worsen and which occur within 30 days of the last application of study medication will be provided.  Additionally, to assess effect of number of cycles of applications of study medication on LSR, this summary will be presented by treatment cycle also.

#### 9.5.1.2.4 Laboratory Evaluations

Shift tables showing changes in relationship to the normal reference range grade from baseline to the “worst” relationship recorded post-baseline are tabulated.  In the event a subject had both “low” and “high” post-baseline values the subject will be counted under both “low” and “high”.  As such, the percentages of the cells in the shift table may add to more than 100%. Chemistry and hematology parameters will be summarized using descriptive statistics for each visit. Both actual values and changes from baseline will be summarized. The number and percentage of subjects meeting criteria for hepatobiliary abnormalities will be provided.

---

### §9.7 item 3: 9.7.2.1 Sample Size

_CSR section tag: 9.7.2_

### 9.7.2.1 Sample Size

The sample size is based on an estimate of how many subjects will be required to provide at least 100 subjects requiring repeated treatment for a wart over the course of the study.

• By recruiting 400 subjects, we estimate 200 subjects will have received active treatment in the A101-WART 301/302 studies.

• We expected approximately 26% of warts treated in A-101-WART- 301/302 studies to be clear at the end of the A-101-WART-301/302 studies.

• Based on the assumption that 26% of warts will be clear, at least 148 subjects will require exposure to active treatment.

• We anticipate that some subjects originally randomized to vehicle (in double-blind studies) will be exposed to active treatment. As a result, the study should exceed the target of exposing more than 100 subjects to repeated treatments over the course of the study.

---

### §9.7 item 4: 9.8.2 Changes in/ Clarifications to the Conduct of the Study or Planned Analysis

_CSR section tag: 9.8_

### 9.8.2 Changes in/ Clarifications to the Conduct of the Study or Planned Analysis

Originally, both efficacy (primary and secondary endpoints) and safety analyses were planned on intent to treat (ITT) population.  The primary objective of the study is to evaluate long-term safety of A-101 45% when applied twice weekly to common warts. Considering this and the fact that all treated subjects will administer the same medication (A-101 45%), it was deemed more appropriate to conduct both efficacy and safety analyses on the Safety Population.  For that reason, all analyses will be conducted on the Safety Population.  Data collected for subjects who did not receive treatment will be listed.

---

## §14 — Tables, figures, and listings

### §14.1 Tables / listings from TLF (31 items)

#### TLF 1: Table S1. Enrolling centres

| Partner/institution | Hospitals | City (Country) | Role |
| :--- | :---: | :---: | :---: |
| Universidade Eduardo Mondlane | Hospital Central de Maputo | Maputo (Mozambique) | Enrolling centre |
| Universidade Eduardo Mondlane | Hospital Geral de Mavalane | Maputo (Mozambique) | Enrolling centre |
| Universidade Eduardo Mondlane | Hospital Provincial da Matola | Matola (Mozambique) | Enrolling centre |
| Universidade Eduardo Mondlane | Hospital Central da Beira | Beira (Mozambique) | Enrolling centre |
| Universidade Eduardo Mondlane | Hospital Geral Jose Macamo | Maputo (Mozambique) | Enrolling centre |
| Universidade Eduardo Mondlane | Hospital Central de Nampula | Nampula (Mozambique) | Enrolling centre |
| Centro de investigação de Saúde de Manhiça | Hospital Distrital da Manhiça* | Manhiça (Mozambique) | Enrolling centre |
| Centro de investigação de Saúde de Manhiça | Hospital Provincial de Xai-Xai* | Xai-Xai (Mozambique) | Enrolling centre |
| Makerere University | China Uganda Friendship Hospital | Nuguru (Uganda) | Enrolling centre |
| Makerere University | Jinja Regional Referral Hospital | Jinja (Uganda) | Enrolling centre |
| Makerere University | Mbarara hospital** | Mbarara (Uganda) | Enrolling centre |
| Herpez | University Teaching Hospital | Lusaka (Zambia) | Enrolling centre |
| Herpez | Arthur Davidson Children's Hospital | Ndola (Zambia) | Enrolling centre |
| Herpez | Queen Elizabeth Central Hospital* | Blantyre (Malawi) | Enrolling centre |
| Malawi- Liverpool Wellcome Trust | Chikwawa District Hospital* | Blantyre (Malawi) | Referral |
| Malawi- Liverpool Wellcome Trust | Thyolo District Hospital* | Blantyre (Malawi) | Referral |
| Malawi- Liverpool Wellcome Trust | Chiradzulu District Hospital* | Blantyre (Malawi) | Referral |
| Lilongwe Medical Relief Fund Trust | Kamuzu Central Hospital& | Lilongwe (Malawi) | Enrolling centre |
| PACCI | Cocody University Hospital+ | Abidjan (Ivory Coast) | Enrolling centre |
| PACCI | Treichville+ | Abidjan (Ivory Coast) | Enrolling centre |
| PACCI | Angre+ | Abidjan (Ivory Coast) | Enrolling centre |
| University of Zimbabwe | Harare Central Hospital | Harare (Zimbabwe) | Enrolling centre |
| University of Zimbabwe | Parirenyatwa | Harare (Zimbabwe) | Enrolling centre |
| University of Zimbabwe | Marondera Hospital+ | Marondera (Zimbabwe) | Enrolling centre |

---

#### TLF 2: Table S3 Demographic and Clinical Characteristics at Baseline (factorial-group analyses)

| Characteristic | SoC (N=142) | Empirical TB Treatment + SoC (N=140) | Valganciclovir + SoC (N=140) | Valganciclovir + Empirical TB Treatment + SoC (N=136) |
| :--- | :---: | :---: | :---: | :---: |
| **Demographic characteristics** |  |  |  |  |
| Enrolling country— no. (%) |  |  |  |  |
| Mozambique: Institution 1 | 51 (35·9) | 50 (35·7) | 50 (35·7) | 49 (36·0) |
| Uganda | 34 (23·9) | 35 (25·0) | 34 (24·3) | 34 (25·0) |
| Zimbabwe | 19 (13·4) | 17 (12·1) | 18 (12·9) | 18 (13·2) |
| Zambia | 18 (12·7) | 19 (13·6) | 18 (12·9) | 16 (11·8) |
| Malawi: Institution 2 | 8 (5·63) | 9 (6·43) | 9 (6·43) | 9 (6·62) |
| Malawi: Institution 1 | 9 (6·34) | 7 (5·00) | 8 (5·71) | 8 (5·88) |
| Mozambique: Institution 2 | 3 (2·11) | 3 (2·14) | 2 (1·43) | 2 (1·47) |
| Ivory Coast | 0 (0·0) | 0 (0·0) | 1 (0·7) | 0 (0·0) |
| Median age [IQR] — months | 4·1 (3·2–6·8) | 4·5 (3·2–7·8) | 4·4 (3·1–7·2) | 4·6 (3·3–7·6) |
| Female sex— no. (%) | 68 (47·9) | 71 (50·7) | 70 (50·0) | 65 (47·8) |
| Family situation— no. (%) |  |  |  |  |
| Both parents alive | 110 (77·5) | 110 (78·6) | 109 (77·9) | 106 (77·9) |
| Orphaned/absent mother | 1 (0·70) | 0 (0·0) | 2 (1·43) | 2 (1·47) |
| Orphaned/absent father | 30 (21·1) | 25 (17·9) | 26 (18·6) | 22 (16·2) |
| Caregivers other than parents | 0 (0·0) | 4 (2·86) | 2 (1·43) | 5 (3·68) |
| Unknown | 1 (0·70) | 1 (0·71) | 1 (0·71) | 1 (0·74) |
| **Clinical characteristics** |  |  |  |  |
| Oxygen saturation <90% at arrival — no. (%) | 82 (58·2) | 80 (57·6) | 86 (62·8) | 87 (64·9) |
| Respiratory support— no. (%) |  |  |  |  |
| No | 20 (14·2) | 20 (14·3) | 22 (15·7) | 19 (14·0) |
| Nasal cannula | 74 (52·5) | 77 (55·0) | 85 (60·7) | 84 (61·8) |
| CPAP/MV | 47 (33·3) | 43 (30·7) | 33 (23·6) | 33 (24·3) |
| New HIV diagnosis— no. (%) |  |  |  |  |
| No | 36 (25·4) | 41 (29·3) | 49 (35·0) | 34 (25·0) |
| Yes | 106 (74·6) | 99 (70·7) | 88 (62·9) | 102 (75·0) |
| Unknown | 0 (0·0) | 0 (0·0) | 3 (2·14) | 0 (0·0) |
| ART naïve — no. (%) | 112 (78·9) | 109 (77·9) | 103 (73·6) | 108 (79·4) |
| HIV RNA logs — copies/mL | 6·5 (5·9–7·0) | 6·4 (5·6–7·0) | 6·0 (5·4–6·8) | 6·3 (5·7–6·9) |
| Median HIV RNA  >5logs copies/mL — no. (%) | 113 (83·7) | 115 (85·2) | 105 (78·9) | 113 (85·0) |
| Median CD4 % — cell/mm3 | 15·0 (8·9–21·0) | 19·0 (11·6–27·0) | 16·0 (10·0–23·0) | 13·6 (8·40–22·0) |
| Severe immunosuppression (CD4<25%) | 99 (83·2) | 81 (66·9) | 90 (77·6) | 86 (78·2) |
| Median baseline Weight for Length Z score | -1·2 (-2·5–0·2) | -1·4 (-3·1–-0·2) | -1·5 (-3·1–-0·4) | -1·7 (-3·3–-0·4) |
| Baseline severe malnutrition (≤ -3SD or oedematous malnutrition) — no. (%) | 28 (20·0) | 41 (29·3) | 41 (29·7) | 42 (31·3) |
| Baseline moderate malnutrition (≤-2SD->- 3SD) — no. (%) | 27 (19·3) | 17 (12·1) | 14 (10·1) | 19 (14·2) |
| Median CMV viral load in plasma logs — copies/mL | 3·9 (2·9–5·1) | 4·2 (3·0–5·2) | 4·2 (3·0–5·2) | 4·3 (3·3–5·5) |
| **Medical History** |  |  |  |  |
| Median days from hospitalization to randomization | 2·0 (1·0–5·0) | 2·0 (1·0–4·0) | 2·0 (1·0–4·0) | 2·0 (1·0–4·0) |
| Immunization schedule complete for age— no. (%) | 101 (71·1) | 108 (77·1) | 109 (77·9) | 104 (76·5) |
| Breastfeeding — no. (%) |  |  |  |  |
| Never | 2 (1·41) | 3 (2·14) | 3 (2·14) | 3 (2·21) |
| Exclusive | 79 (55·6) | 61 (43·6) | 70 (50·0) | 55 (40·4) |
| Mixed | 50 (35·2) | 54 (38·6) | 57 (40·7) | 59 (43·4) |
| Weaned | 11 (7·75) | 22 (15·7) | 10 (7·14) | 19 (14·0) |
| Prophylaxis with cotrimoxazole — no. (%) |  |  |  |  |
| Yes but stopped | 13 (9·15) | 15 (10·8) | 4 (2·88) | 4 (2·94) |
| Ongoing | 30 (21·1) | 38 (27·3) | 39 (28·1) | 43 (31·6) |
| Never | 96 (67·6) | 85 (61·2) | 94 (67·6) | 89 (65·4) |
| Unknown | 3 (2·11) | 1 (0·72) | 2 (1·44) | 0 (0·0) |
| Baseline ART regimen — no. (%) |  |  |  |  |
| None | 112 (79·4) | 109 (79·0) | 103 (76·3) | 108 (81·8) |
| 2 NRTI + Lopinavir/r | 16 (11·3) | 6 (4·35) | 12 (8·89) | 5 (3·79) |
| 3 NRTI | 0 (0·0) | 8 (5·80) | 0 (0·0) | 4 (3·03) |
| 2 NRTI + Nevirapine | 1 (0·71) | 0 (0·0) | 2 (1·48) | 0 (0·0) |
| 2 NRTI + Dolutegravir | 12 (8·51) | 15 (10·9) | 18 (13·3) | 15 (11·4) |
| Unknown | 1 (0·7) | 2 (1·4) | 5 (3·6) | 10 (7·0) |

---

#### TLF 3: Table S4 Laboratory characteristics at baseline

|  | Total N=558 | Valganciclovir (N=276) | Non-valganciclovir (N=282) |
| :--- | :---: | :---: | :---: |
| Haemoglobin — g/dL | 9·2 (8·1—10·3) | 9·3 (8·1—10·2) | 9·20 (8·1—10·4) |
| White blood cells— x10⁹ cells/L | 12·3 (8·4—18·1) | 12·1 (7·93—18·3) | 12·5 (8·76—18·0) |
| Neutrophils— x10⁹ cells/L | 5·1 (2·8—8·5) | 5·0 (2·8—9·3) | 5·2 (2·9—8·0) |
| Platelets— x10⁹ cells/L | 297 (168—442) | 96 (162—430) | 300 (178—448) |
| Serum creatinine— mg/dL | 0·3 (0·2—0·4) | 0·3 (0·2—0·4) | 0·2 (0·2—0·4) |
| ALT— UI/L | 21·0 (13·8—38·1) | 21·0 (13·0—35·0) | 22·0 (14·1—40·2) |
| Glucose— mg/dL | 94·0 (79·3—110) | 93·9 (79·3—112) | 94·3 (80·0—108) |

---

#### TLF 4: Table S5 Characteristics of patients who died

|  | All – Case Fatality Risk/site N=253 | Valganciclovir (N=119) | Non-valganciclovir (N=134) |
| :--- | :---: | :---: | :---: |
| Enrolling country— no· (%) |  |  |  |
| Mozambique: Institution 1 | 98/200 (49·0) | 49 (41·2) | 49 (36·6) |
| Uganda | 50/137 (36·5) | 22 (18·5) | 28 (20·9) |
| Zimbabwe | 27/72 (37·5) | 14 (11·8) | 13 (9·7) |
| Zambia | 38/71 (53·5) | 15 (12·6) | 23 (17·2) |
| Malawi: Institution 2 | 17/35 (48·6) | 7 (5·9) | 10 (7·5) |
| Malawi: Institution 1 | 17/32 (53·1) | 10 (8·4) | 7 (5·2) |
| Mozambique: Institution 2 | 5/10 (50·0) | 1 (0·8) | 4 (3·0) |
| Ivory Coast | 1/1 (100) | 1 (0·8) | 0 (0·0) |
| Cause— no· (%) |  |  |  |
| Severe pneumonia | 120 (47·4) | 54 (45·4) | 66 (49·3) |
| Sepsis | 41 (16·2) | 21 (17·6) | 20 (14·7) |
| Gastroenteritis and colitis | 16 (6·3) | 8 (6·7) | 8 (6·0) |
| Tuberculosis | 14 (5·5) | 6 (5·0) | 8 (6·0) |
| Otherᵃ | 62 (24·5) | 30 (25·2) | 32 (23·9) |
| Median time to death— d | 11·0 (3·0-66·0) | 12·0 (3·0-99·5) | 10·0 (2·3-44·0) |
| ≤48h— no · (%) |  |  |  |
| ≤1·5 days | 62 (24·5) | 28 (23·5) | 34 (25·4) |
| 140 (55·3) | 64 (53·8) | 76 (56·7) |  |
| Median age at death— m | 5·4 (3·6-8·7) | 5·5 (3·5-9·0) | 5·1 (3·6-8·6) |

---

#### TLF 5: Table S6 Coefficients for Cox proportional model

|  | Analysis | Hazard Ratio | Lower 95% CI | Upper 95% CI | p-value |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·86 | 0·67 | 1·10 | 0·223 |
| Valganciclovir (Ref=No) | Adjusted | 0·79 | 0·61 | 1·02 | 0·067 |
| Malnutrition: moderate (Ref=No) | Adjusted | 0·90 | 0·61 | 1·34 | 0·606 |
| Malnutrition: severe (Ref=No) | Adjusted | 1·29 | 0·97 | 1·71 | 0·081 |
| Baseline oxygen saturation (Ref=>90%) | Adjusted | 1·51 | 1·14 | 1·99 | 0·004 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 2·10 | 1·33 | 3·32 | 0·002 |
| Baseline CD4% | Adjusted | 0·98 | 0·96 | 0·99 | 0·005 |
| Days from hospitalization to randomization | Adjusted | 0·99 | 0·96 | 1·03 | 0·643 |
| Country: Uganda (Ref Mozambique) | Adjusted | 0·83 | 0·58 | 1·18 | 0·297 |
| Country: Malawi (Ref Mozambique) | Adjusted | 1·04 | 0·70 | 1·53 | 0·867 |
| Country: Zambia (Ref Mozambique) | Adjusted | 1·25 | 0·85 | 1·83 | 0·248 |
| Country: Zimbabwe (Ref Mozambique) | Adjusted | 0·74 | 0·48 | 1·15 | 0·185 |

---

#### TLF 6: Table S7 Primary endpoint: coefficients of the time to event (mortality) analysis

|  | Analysis | Hazard Ratio | Lower 95% CI | Upper 95% CI | p-value |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·86 | 0·67 | 1·1 | 0·231 |
| Valganciclovir (Ref=No) | Adjusted | 0·79 | 0·62 | 1·01 | 0·068 |
| Malnutrition: moderate (Ref=No) | Adjusted | 0·90 | 0·61 | 1·33 | 0·599 |
| Malnutrition: severe (Ref=No) | Adjusted | 1·29 | 0·97 | 1·71 | 0·079 |
| Baseline oxygen saturation (Ref=>90%) | Adjusted | 1·50 | 1·14 | 1·99 | 0·004 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 2·10 | 1·33 | 3·32 | 0·001 |
| Baseline % CD4 | Adjusted | 0·98 | 0·96 | 0·99 | 0·005 |
| Days from hospitalization to randomization | Adjusted | 0·99 | 0·96 | 1·02 | 0·648 |
| Country: Uganda (Ref Mozambique) | Adjusted | 0·83 | 0·58 | 1·18 | 0·298 |
| Country: Malawi (Ref Mozambique) | Adjusted | 1·04 | 0·70 | 1·54 | 0·845 |
| Country: Zambia (Ref Mozambique) | Adjusted | 1·25 | 0·86 | 1·82 | 0·246 |
| Country: Zimbabwe (Ref Mozambique) | Adjusted | 0·74 | 0·48 | 1·15 | 0·185 |

---

#### TLF 7: Table S8 Primary endpoint: coefficients of the short-term (15-days mortality) analysis. Logistic regression

|  | Analysis | Odds Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·81 | 0·55 | 1·19 |
| Valganciclovir (Ref=No) | Adjusted | 0·75 | 0·50 | 1·13 |
| Age at HIV diagnosis (days) | Adjusted | 0·99 | 0·99 | 0·99 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 1·91 | 0·98 | 3·72 |
| Baseline percentage CD4 | Adjusted | 0·98 | 0·96 | 1·00 |
| Baseline oxygen saturation (Ref: >90%) | Adjusted | 2·1 | 1·32 | 3·24 |
| Country: Zambia (Ref: Mozambique) | Adjusted | 1·38 | 0·73 | 2·59 |
| Country: Zimbabwe (Ref: Mozambique) | Adjusted | 0·51 | 0·24 | 1·10 |
| Country: Uganda (Ref: Mozambique) | Adjusted | 1·49 | 0·86 | 2·60 |
| Country: Malawi (Ref: Mozambique) | Adjusted | 1·48 | 0·78 | 2·80 |

---

#### TLF 8: Table S9 Primary endpoint: coefficients of the time to event (mortality) analysis excluding deaths occurred

|  | Analysis | Hazard Ratio | Lower 95% CI | Upper 95% CI | p-value |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·85 | 0·64 | 1·13 | 0·276 |
| Valganciclovir (Ref=No) | Adjusted | 0·76 | 0·58 | 1·00 | 0·050 |
| Malnutrition: moderate (Ref=No) | Adjusted | 0·96 | 0·64 | 1·44 | 0·846 |
| Malnutrition: severe (Ref=No) | Adjusted | 1·26 | 0·93 | 1·71 | 0·140 |
| Baseline oxygen saturation (Ref>90%) | Adjusted | 1·41 | 1·05 | 1·90 | 0·022 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 2·13 | 1·31 | 3·45 | 0·002 |
| Baseline % CD4 | Adjusted | 0·98 | 0·96 | 0·99 | 0·009 |
| Days from hospitalization to randomization | Adjusted | 1·00 | 0·97 | 1·04 | 0·835 |
| Country: Uganda (Ref Mozambique) | Adjusted | 0·83 | 0·57 | 1·21 | 0·329 |
| Country: Malawi (Ref Mozambique) | Adjusted | 0·96 | 0·62 | 1·47 | 0·849 |
| Country: Zambia (Ref Mozambique) | Adjusted | 1·19 | 0·79 | 1·79 | 0·403 |
| Country: Zimbabwe (Ref Mozambique) | Adjusted | 0·69 | 0·43 | 1·11 | 0·124 |

---

#### TLF 9: Table S10 Primary endpoint: coefficients of the short-term (15-days mortality) analysis excluding deaths

|  | Analysis | Odds Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·81 | 0·55 | 1·20 |
| Valganciclovir (Ref=No) | Adjusted | 0·79 | 0·48 | 1·30 |
| Age at HIV diagnosis (days) | Adjusted | 0·99 | 0·99 | 1·0 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 1·52 | 0·71 | 3·28 |
| Baseline percentage CD4 | Adjusted | 0·99 | 0·96 | 1·01 |
| Baseline oxygen saturation (Ref: >90%) | Adjusted | 1·96 | 1·11 | 3·45 |
| Country: Zambia (Ref: Mozambique) | Adjusted | 1·30 | 0·63 | 2·71 |
| Country: Zimbabwe (Ref: Mozambique) | Adjusted | 0·57 | 0·22 | 1·45 |
| Country: Uganda (Ref: Mozambique) | Adjusted | 1·31 | 0·67 | 2·57 |
| Country: Malawi (Ref: Mozambique) | Adjusted | 1·07 | 0·48 | 2·39 |

---

#### TLF 10: Table S11 Primary endpoint: coefficients of the time to event (mortality) analysis in the per-protocol analysis

|  | Analysis | Hazard Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0.87 | 0.68 | 1.11 |
| Valganciclovir (Ref=No) | Adjusted | 0.80 | 0.62 | 1.03 |
| Malnutrition: moderate (Ref=No) | Adjusted | 0.92 | 0.62 | 1.37 |
| Malnutrition: severe (Ref=No) | Adjusted | 1.30 | 0.98 | 1.72 |
| Baseline oxygen saturation (Ref=>90%) | Adjusted | 1.49 | 1.13 | 1.97 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 2.07 | 1.31 | 3.28 |
| Baseline percentage CD4 | Adjusted | 0.98 | 0.96 | 0.99 |
| Days from hospitalization to randomization | Adjusted | 0.99 | 0.96 | 1.02 |
| Country: Uganda (Ref: Mozambique) | Adjusted | 0.81 | 0.57 | 1.16 |
| Country: Malawi (Ref: Mozambique) | Adjusted | 1.03 | 0.70 | 1.53 |
| Country: Zambia (Ref: Mozambique) | Adjusted | 1.24 | 0.85 | 1.82 |
| Country: Zimbabwe (Ref: Mozambique) | Adjusted | 0.75 | 0.49 | 1.17 |

---

#### TLF 11: Table S12 Coefficients of the time to event (mortality) analysis in the factorial-group analysis

|  | Analysis | Hazard Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir + SoC (Ref=Only SoC) | Unadjusted | 0·77 | 0·54 | 1·11 |
| TB-Treatment + SoC (Ref=Only SoC) | Unadjusted | 1·05 | 0·75 | 1·48 |
| Valganciclovir + TB-Treatment + SoC (Ref=Only SoC) | Unadjusted | 0·99 | 0·70 | 1·39 |
| Valganciclovir + SoC (Ref=Only SoC) | Adjusted | 0·72 | 0·50 | 1·04 |
| TB-Treatment + SoC (Ref=Only SoC) | Adjusted | 1·02 | 0·72 | 1·43 |
| Valganciclovir + TB-Treatment + SoC (Ref=Only SoC) | Adjusted | 0·88 | 0·62 | 1·24 |
| Malnutrition: moderate (Ref=No) | Adjusted | 0·90 | 0·60 | 1·33 |
| Malnutrition: severe (Ref=No) | Adjusted | 1·29 | 0·98 | 1·72 |
| Baseline oxygen saturation (Ref=>90%) | Adjusted | 1·51 | 1·14 | 1·99 |
| Baseline HIV viral load ≥5logs (Ref<5logs) | Adjusted | 2·09 | 1·32 | 3·30 |
| Baseline percentage CD4 | Adjusted | 0·98 | 0·96 | 0·99 |
| Days from hospitalization to randomization | Adjusted | 0·99 | 0·96 | 1·03 |
| Country: Uganda (Ref: Mozambique) | Adjusted | 0·82 | 0·58 | 1·17 |
| Country: Malawi (Ref: Mozambique) | Adjusted | 1·03 | 0·70 | 1·53 |
| Country: Zambia (Ref: Mozambique) | Adjusted | 1·25 | 0·85 | 1·82 |
| Country: Zimbabwe (Ref: Mozambique) | Adjusted | 0·74 | 0·48 | 1·15 |

---

#### TLF 12: Table S13 Overview of missing values

| Characteristic | Total N=558 | Valganciclovir (N=276) | Non-valganciclovir (N=282) |
| :--- | :---: | :---: | :---: |
| **Demographic characteristics** |  |  |  |
| Enrolling country | 0 (0) | 0 (0) | 0 (0) |
| Age | 0 (0) | 0 (0) | 0 (0) |
| Female sex | 0 (0) | 0 (0) | 0 (0) |
| Family situation | 0 (0) | 0 (0) | 0 (0) |
| **Clinical characteristics** |  |  |  |
| Oxygen saturation <90% at arrival | 7 (1.2) | 5 (1.8) | 2 (0.7) |
| Respiratory support | 1 (0.2) | 0 (0) | 1 (0.4) |
| New HIV diagnosis | 0 (0) | 0 (0) | 0 (0) |
| ART naïve | 0 (0) | 0 (0) | 0 (0) |
| HIV RNA logs | 22 (3.9) | 10 (3.6) | 12 (4.3) |
| CD4 % — cell/mm³ | 53 (9.5) | 29 (10.5) | 24 (8.5) |
| Baseline Weight for Height Z score | 6 (1.1) | 4 (1.5) | 2 (0.7) |
| CMV viral load in plasma | 68 (12.1) | 37 (13.4) | 31 (11.0) |
| **Medical History** |  |  |  |
| Days between admission and randomization | 5 (0.9) | 4 (1.5) | 1 (0.4) |
| Immunization schedule for his/her age | 0 (0) | 0 (0) | 0 (0) |
| Breastfeeding | 0 (0) | 0 (0) | 0 (0) |
| Prophylaxis with cotrimoxazole | 2 (0.4) | 1 (0.4) | 1 (0.4) |
| Baseline ART regimen | 4 (0.7) | 1 (0.4) | 3 (1.1) |

---

#### TLF 13: Table S14 Variables included in the imputation models

| Variable | Details | Missing values, n (%) | Imputation method |
| :--- | :---: | :---: | :---: |
| Enrolling country | Zambia<br>Zimbabwe<br>Ivory Coast<br>Uganda<br>Malawi: Institution 1<br>Malawi: Institution 2<br>Mozambique: Institution 1<br>Mozambique: Institution 2 | 0 | - |
| Age | Numeric<br>Range (0-11.8) | 0 | - |
| Birth sex | Male<br>Female | 0 | - |
| Family situation | Both parents alive<br>Orphaned by mother<br>Orphaned by father<br>Caregivers other than parents<br>Unknown | 0 | - |
| Oxygen saturation <90% at arrival | 0: More or equal 90<br>1: Less than 90 | 7 (1.2) | PMM |
| Respiratory support | No<br>Nasal cannula<br>CPAP/MV | 1 (0.2) | polyreg |
| New HIV diagnosis | No<br>Yes<br>Unknown | 0 | - |
| HIV RNA logs | Numeric<br>Range (1.3-7.9) | 22 (3.9) | PMM |
| CD4 % — cell/mm3 | Numeric<br>Range (0-57) | 53 (9.5) | PMM |
| Baseline Weight for Height Z score | Numeric<br>Range (-10.6-3.8) | 6 (1.1) | PMM |
| Days between admission and randomization | Numeric<br>Range (0-34) | 5 (0.9) | PMM |
| Immunization schedule for his/her age | No<br>Yes | 0 | - |
| Breastfeeding | Never<br>Exclusive<br>Mixed<br>Weaned | 0 | - |
| Prophylaxis with cotrimoxazole | Yes but stopped<br>Ongoing<br>Never<br>Unknown | 2 (0.4) | PMM |
| ART regimen after enrolment | None<br>2 NRTI + Lopinavir/r<br>3 NRTI<br>2 NRTI + Nevirapine<br>2 NRTI + Dolutegravir | 4 (0.7) | polyreg |
| Treatment allocation | TB-T + SoC<br>Valganciclovir + SoC<br>TB-T +Valganciclovir<br>SoC | 0 | - |
| Deviation of growth | No<br>Yes<br>Unknown | 2 (0.4) | polyreg |
| Weight loss | No<br>Yes<br>Unknown | 0 | - |
| Total lymphocytes | Numeric<br>Range (0-40.5) | 4 (0.7) | PMM |
| Total neutrophils | Numeric<br>Range (0.2-45.6) | 0 | - |
| Haemoglobin | Numeric<br>Range (4.7-10.3) | 0 | - |
| Birth weight | Numeric<br>Range (1.0-5.0) | 114 (20.4) | PMM |
| Death | No<br>Yes | 0 | - |
| Time of follow-up | Numeric<br>Range (0.1-365.1) | 0 | - |

---

#### TLF 14: Table S15 Primary endpoint: coefficients of the time to event (mortality) analysis in the complete-case analysis

|  | Analysis | Hazard Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·86 | 0·67 | 1·1 |
| Valganciclovir (Ref=No) | Adjusted | 0·80 | 0·62 | 1·02 |
| Malnutrition: moderate (Ref=No) | Adjusted | 0·94 | 0·64 | 1·38 |
| Malnutrition: severe (Ref=No) | Adjusted | 1·31 | 0·99 | 1·73 |
| Baseline oxygen saturation (Ref=>90%) | Adjusted | 1·51 | 1·14 | 1·99 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 1·93 | 1·26 | 2·95 |
| Baseline percentage CD4 | Adjusted | 0·98 | 0·96 | 0·99 |
| Days from hospitalization to randomization | Adjusted | 0·99 | 0·96 | 1·02 |
| Country: Uganda (Ref Mozambique) | Adjusted | 0·83 | 0·58 | 1·18 |
| Country: Malawi (Ref Mozambique) | Adjusted | 1·05 | 0·71 | 1·55 |
| Country: Zambia (Ref Mozambique) | Adjusted | 1·23 | 0·85 | 1·80 |
| Country: Zimbabwe (Ref Mozambique) | Adjusted | 0·75 | 0·48 | 1·16 |

---

#### TLF 15: Table S16. Incidence rate ratio of cumulative days of hospitalization during 1-year follow-up

|  | Analysis | Incidence Rate Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·75 | 0·58 | 0·96 |
| Valganciclovir (Ref=No) | Adjusted | 0·77 | 0·60 | 0·99 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 2·48 | 1·76 | 3·45 |
| Baseline weight for height | Adjusted | 0·92 | 0·86 | 0·97 |
| Country: Uganda (Ref Mozambique) | Adjusted | 0·74 | 0·54 | 1·03 |
| Country: Malawi (Ref Mozambique) | Adjusted | 0·87 | 0·56 | 1·36 |
| Country: Zambia (Ref Mozambique) | Adjusted | 0·97 | 0·64 | 1·45 |
| Country: Zimbabwe (Ref Mozambique) | Adjusted | 0·68 | 0·46 | 1·03 |

---

#### TLF 16: Table S17. Incidence rate ratio of days on supplemental oxygen during the first admission

|  | Analysis | Incidence Rate Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·73 | 0·52 | 1·03 |
| Valganciclovir (Ref=No) | Adjusted | 0·78 | 0·55 | 1·10 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 3·11 | 1·90 | 4·97 |
| Baseline weight for height | Adjusted | 0·95 | 0·88 | 1·03 |
| Country: Uganda (Ref Mozambique) | Adjusted | 0·46 | 0·30 | 0·76 |
| Country: Malawi (Ref Mozambique) | Adjusted | 1·11 | 0·63 | 2·02 |
| Country: Zambia (Ref Mozambique) | Adjusted | 1·06 | 0·61 | 1·90 |
| Country: Zimbabwe (Ref Mozambique) | Adjusted | 0·70 | 0·41 | 1·22 |

---

#### TLF 17: Table S18. Participants with one or more Adverse Events during the 1-year follow-up

|  | Valganciclovir (N=276) | Non-valganciclovir (N=282) | p-value |
| :--- | :---: | :---: | :---: |
| Serious Adverse Events — no· (%) | 231 (83·7) | 220 (78·0) | 0·110 |
| Adverse Events— no· (%) | 271 (98·2) | 273 (96·8) | 0·441 |
| Neutropenia events — no· (%) | 86 (31·2) | 57 (20·2) | 0·004 |
| Any grade 3 or 4§ | 33 (12·0) | 15 (5·3) | 0·008 |
| Anaemia events — no· (%) | 173 (62·7) | 159 (56·4) | 0·153 |
| Any grade 3 or 4 | 111 (40·2) | 95 (33·7) | 0·131 |
| Thrombocytopenia events — no· (%) | 52 (18·8) | 45 (16·0) | 0·431 |
| Any grade 3 or 4 | 12 (4·4) | 14 (5·0) | 0·885 |
| Renal functions alterations— no· (%) | 10 (3·6) | 5 (1·8) | 0·276 |
| Any grade 3 or 4 | 7 (2·5) | 3 (1·1) | 0·218 |
| Infectious disease requiring antimicrobial treatment — no· (%) | 215 (77·9) | 212 (75·2) | 0·510 |
| Any grade 3 or 4 | 199 (72·1) | 191 (67·7) | 0·302 |
| Valganciclovir discontinued— no· (%) | 20 (7·3) |  | .. |

---

#### TLF 18: Table S19. Restricted mean survival time to Horizon T (RMST).

| Time | Valganciclovir | Non-valganciclovir | RMST difference. (Average days life-gain) | NNT RMST |
| :--- | :---: | :---: | :---: | :---: |
| 15 days | 12·72 ± 0·04 | 12·07 ± 0·05 | 0·65 ± 0·02 | 23·12 (21·8-24·59) |
| 30 days | 24·21 ± 0·10 | 22·32 ± 0·13 | 1·89 ± 0·05 | 15·9 (15·09-16·74) |
| 60 days | 45·96 ± 0·24 | 41·34 ± 0·30 | 4·62 ± 0·12 | 13·0 (12·38-13·66) |
| 90 days | 66·69 ± 0·39 | 59·34 ± 0·47 | 7·35 ± 0·18 | 12·25 (11·68-12·88) |
| 120 days | 86·71 ± 0·54 | 76·72 ± 0·66 | 9·99 ± 0·24 | 12·02 (11·45-12·63) |
| 180 days | 125·19 ± 0·88 | 110·24 ± 1·04 | 14·95 ± 0·38 | 12·04 (11·46-12·68) |
| 360 days | 232·52 ± 1·97 | 204·87 ± 2·25 | 27·65 ± 0·79 | 13·02 (12·33-13·80) |

---

#### TLF 19: Table S20. Risk ratios for mortality at predefined time intervals post-treatment with valganciclovir and Number

| Time point | Valganciclovir N=276<br>Cumulative No. of deaths (%) | No-valganciclovir N=282<br>Cumulative No. of deaths (%) | Unadjusted Risk Ratio (95% CI) | Unadjusted p-value | Adjusted* Risk Ratio (95%CI) | Adjusted* p-value | NNT |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 15 days | 64 (23·2) | 76 (27) | 0·85 (0·64-1·14) | 0·272 | 0·81 (0·61-1·08) | 0·152 | 19·9 |
| 30 days | 73 (26·4) | 93 (33) | 0·79 (0·61-1·03) | 0·081 | 0·77 (0·60-0·99) | 0·039 | 12·9 |
| 60 days | 80 (29) | 106 (37·6) | 0·76 (0·60-0·97) | 0·028 | 0·75 (0·59-0·94) | 0·015 | 10·5 |
| 90 days | 88 (31·9) | 114 (40·4) | 0·78 (0·63-0·98) | 0·032 | 0·76 (0·61-0·94) | 0·013 | 10·15 |
| 120 days | 96 (34·8) | 120 (42·5) | 0·81 (0·66-1·00) | 0·054 | 0·79 (0·65-0·97) | 0·023 | 11·33 |
| 180 days | 106 (38·4) | 125 (44·3) | 0·86 (0·71-1·05) | 0·142 | 0·84 (0·69-1·02) | 0·079 | 14·27 |
| 360 days | 119 (43·1) | 134 (47·5) | 0·90 (0·75-1·08) | 0·277 | 0·88 (0·74-1·05) | 0·152 | 17·42 |

---

#### TLF 20: Table S21. Sensitivity analysis for landmark time-specific analysis with all the loss to follow-up participants

| Time point | Valganciclovir N=276<br>Cumulative No. of deaths (%) | No valganciclovir N=282<br>Cumulative No. of deaths (%) | Unadjusted Risk Ratio (95%CI) | Unadjusted p-value | Adjusted* Risk Ratio (95%CI) | Adjusted* p-value |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 15 days | 119 (43·1) | 136 (48·2) | 0·84 (0·63-1·12) | 0·236 | 0·81 (0·61-1·06) | 0·126 |
| 30 days | 121 (43·8) | 137 (48·6) | 0·80 (0·62-1·03) | 0·085 | 0·77 (0·60-0·99) | 0·039 |
| 60 days | 122 (44·2) | 139 (49·3) | 0·77 (0·61-0·97) | 0·024 | 0·75 (0·60-0·94) | 0·012 |
| 90 days | 126 (45·7) | 140 (49·6) | 0·81 (0·66-1·00) | 0·053 | 0·79 (0·64-0·97) | 0·022 |
| 120 days | 128 (46·4) | 141 (50) | 0·85 (0·70-1·03) | 0·102 | 0·83 (0·68-1·00) | 0·050 |
| 180 days | 131 (47·5) | 142 (50·4) | 0·91 (0·76-1·09) | 0·314 | 0·89 (0·74-1·06) | 0·179 |
| 360 days | 168 (60·9) | 174 (61·7) | 0·99 (0·87-1·13) | 0·882 | 0·98 (0·86-1·11) | 0·736 |

---

#### TLF 21: Table S22 Primary endpoint: coefficients of the time to event (mortality) analysis in the as-treated analysis

|  | Analysis | Hazard Ratio | Lower 95% CI | Upper 95% CI |
| :--- | :---: | :---: | :---: | :---: |
| Valganciclovir (Ref=No) | Unadjusted | 0·87 | 0·68 | 1·12 |
| Valganciclovir (Ref=No) | Adjusted | 0·80 | 0·62 | 1·03 |
| Malnutrition: moderate (Ref=No) | Adjusted | 0·95 | 0·63 | 1·41 |
| Malnutrition: severe (Ref=No) | Adjusted | 1·31 | 0·98 | 1·74 |
| Baseline oxygen saturation (Ref=>90%) | Adjusted | 1·52 | 1·14 | 2·01 |
| Baseline HIV viral load ≥5logs (Ref <5logs) | Adjusted | 2·04 | 1·29 | 3·22 |
| Baseline percentage CD4 | Adjusted | 0·98 | 0·96 | 0·99 |
| Days from hospitalization to randomization | Adjusted | 0·99 | 0·96 | 1·02 |
| Country: Uganda (Ref Mozambique) | Adjusted | 0·88 | 0·61 | 1·26 |
| Country: Malawi (Ref Mozambique) | Adjusted | 1·05 | 0·71 | 1·56 |
| Country: Zambia (Ref Mozambique) | Adjusted | 1·26 | 0·86 | 1·84 |
| Country: Zimbabwe (Ref Mozambique) | Adjusted | 0·73 | 0·46 | 1·15 |

---

#### TLF 22: Table S23. Participants with one or more Adverse Events during the first 15 days of follow-up

|  | Valganciclovir (N=276) | Non-valganciclovir (N=282) | p-value |
| :--- | :---: | :---: | :---: |
| Serious Adverse Events— no. (%) | 174 (63·0) | 181 (64·2) | 0·848 |
| Adverse Events— no. (%) | 233 (84·4) | 233 (82·6) | 0·647 |
| Neutropenia events— no. (%) | 46 (16·7) | 26 (9·2) | 0·013 |
| Any grade 3 or 4§ | 12 (4·3) | 4 (1·4) | 0·069 |
| Anaemia events — no. (%) | 101 (36·6) | 78 (27·7) | 0·030 |
| Any grade 3 or 4 | 66 (23·9) | 57 (20·2) | 0·341 |
| Thrombocytopenia events — no. (%) | 23 (8·3) | 30 (10·6) | 0·433 |
| Any grade 3 or 4 | 6 (2·2) | 9 (3·2) | 0·630 |
| Renal function alterations— no. (%) | 3 (1·1) | 4 (1·4) | 0·999 |
| Any grade 3 or 4 | 1 (0·4) | 3 (1·1) | 0·624 |
| Infectious disease requiring antimicrobial treatment — no. (%) | 155 (56·2) | 166 (58·9) | 0·575 |
| Any grade 3 or 4 | 149 (54·0) | 160 (56·7) | 0·570 |
| Valganciclovir discontinued— no. (%) | 20 (7·3) | - | - |

---

#### TLF 23: Table S24. Adverse events during the first 15 days of follow-up

|  | Odds Ratio (95%CI) | Incidence Rate Ratio (95%CI) |
| :--- | :---: | :---: |
| Serious Adverse Events | 1·23 (0·81-1·86) | 1·06 (0·88-1·29) |
| Adverse Events of any type | 1·01 (0·61-1·68) | 0·98 (0·85-1·13) |
| Neutropenia events | 1·98 (1·19-3·38)§ | .. |
| Anaemia | 1·40 (0·97-2·02)§ | .. |
| Thrombocytopenia | 0·74 (0·40-1·35)§ | .. |
| Any infectious disease requiring antimicrobial treatment | 1·28 (0·84-1·93) | 1·09 (0·88-1·35) |

---

#### TLF 24: Table S25. Neutropenia events occurred during the first 15 days of follow-up

|  | Neutropenia events in Non valganciclovir arms N=26 | Neutropenia events in valganciclovir arms N=46 | p-value |
| :--- | :---: | :---: | :---: |
| Adverse Event type |  |  | 1·000 |
| Serious Adverse Event | 2 (7·69%) | 5 (10·9%) |  |
| Any other registrable Adverse Event | 24 (92·3%) | 41 (89·1%) |  |
| Grade |  |  | 0·959 |
| 1-2 | 22 (84·6%) | 34 (73·9%) |  |
| 3-4 | 4 (15·4%) | 12 (26·1%) |  |
| Event time occurred | 14·5 [9·25;15·0] | 14·0 [7·25;15·0] | 0·341 |
| Event duration | 15·0 [12·0;23·0] | 21·5 [14·0;44·0] | 0·136 |
| Action: |  |  | 0·189 |
| None | 22 (84·6%) | 31 (67·4%) |  |
| Medical intervention | 1 (3·85%) | 0 (0·00%) |  |
| Valganciclovir discontinued | - | 11 (23·9%) |  |
| Outcome |  |  | 0·269 |
| Resolved | 21 (80·8%) | 42 (91·3%) |  |
| Unknown | 5 (19·2%) | 4 (8·70%) |  |
| Resolved after 1 month | 16 (61·5%) | 29 (63·0%) | 0·999 |
| Resolved after 2 months | 20 (76·9%) | 32 (69·6%) | 0·692 |
| Death | 10 (38·5%) | 14 (30·4%) | 0·664 |
| During the neutropenia event | 0 (0·0%) | 0 (0·0%) |  |
| During the neutropenia event (+2day) | 0 (0·0%) | 1 (2·2%) |  |
| Number of infectious diseases requiring antimicrobial treatment |  |  | 0·999 |
| 0 | 24 (92·3%) | 44 (95·7%) |  |
| 1 | 1¥ (3·85%) | 1§ (2·17%) |  |
| 2 | 1* (3·85%) | 1*£ (2·17%) |  |

---

#### TLF 25: Table S26. Anaemia events occurred during the first 15 days of follow-up

|  | Anaemia events in non-valganciclovir arm N=79 | Anaemia events in valganciclovir arms N=102 | p-value |
| :--- | :---: | :---: | :---: |
| Adverse event type |  |  | 0.189 |
| Serious Adverse Event | 23 (29.1%) | 20 (19.6%) |  |
| Any other registerable adverse event | 56 (70.9%) | 82 (80.4%) |  |
| Grade |  |  | 0.382 |
| 1-2 | 22 (27.8%) | 36 (35.3%) |  |
| 3-4 | 57 (72.2%) | 66 (64.7%) |  |
| Event time occurred | 38.0 [14.0;166] | 20.0 [8.00;131] | 0.322 |
| Event duration | 15.0 [12.0;23.0] | 21.5 [14.0;44.0] | 0.136 |
| Action: |  |  |  |
| None | 28 (35.4%) | 43 (42.2%) | 0.445 |
| Medical intervention | 49 (62.0%) | 56 (54.9%) | 0.417 |
| Hospitalization | 2 (2.5%) | 1 (0.98%) | 0.581 |
| Valganciclovir discontinued |  | 10 (9.80%) |  |
| Outcome |  |  | 0.188 |
| Resolved | 43 (54.4%) | 48 (47.1%) |  |
| Continuing treatment | 3 (3.80%) | 11 (10.8%) |  |
| Condition worsening | 0 (0.00%) | 2 (1.96%) |  |
| Unknown | 33 (41.8%) | 41 (40.2%) |  |
| Resolved after 1 month | 19 (24.1%) | 27 (26.5%) | 0.842 |
| Resolved after 2 months | 28 (35.4%) | 32 (31.4%) | 0.676 |
| Death | 28 (35.4%) | 35 (34.3%) | 0.999 |
| During the anaemia event | 10 (12.7%) | 10 (9.80%) | 0.713 |
| During the anaemia event (+2day) | 11 (13.9%) | 11 (10.8%) | 0.680 |

---

#### TLF 26: Table S27. Breakdown of infectious adverse events requiring antimicrobial treatment and other adverse event

| Adverse event | Total number of events N=2049 | No valganciclovir N=995 | Valganciclovir N=1054 |
| :--- | :---: | :---: | :---: |
| **Infectious diseases requiring antimicrobial treatment** |  |  |  |
| Pneumonia | 244 (11.9%) | 124 (12.5%) | 120 (11.4%) |
| Tuberculosis | 217 (10.6%) | 110 (11.1%) | 107 (10.2%) |
| Fungal infection, parasitic infections or subcutaneous | 71 (3.5%) | 34 (3.4%) | 37 (3.5%) |
| URTI, otitis, conjunctivitis and oral infections | 61 (3.0%) | 38 (3.8%) | 23 (2.2%) |
| Sepsis | 59 (2.9%) | 30 (3.0%) | 29 (2.8%) |
| Malaria | 34 (1.7%) | 9 (0.9%) | 25 (2.4%) |
| Skin infection | 34 (1.7%) | 12 (1.2%) | 22 (2.1%) |
| Meningitis or encephalitis | 11 (0.5%) | 5 (0.5%) | 6 (0.6%) |
| Other lower respiratory tract infections | 11 (0.5%) | 5 (0.5%) | 6 (0.6%) |
| Gastroenteritis and colitis | 2 (0.1%) | 2 (0.2%) | 0 (0.0%) |
| Nosocomial condition | 2 (0.1%) | 2 (0.2%) | 0 (0.0%) |
| Urinary tract infection | 2 (0.1%) | 1 (0.1%) | 1 (0.1%) |
| Fever of other and unknown origin | 2 (0.1%) | 1 (0.1%) | 1 (0.1%) |
| Hepatitis | 1 (0.0%) | 1 (0.1%) | 0 (0.0%) |
| Miliary tuberculosis, unspecified | 1 (0.0%) | 1 (0.1%) | 0 (0.0%) |
| Other gastrointestinal disorders | 1 (0.0%) | 0 (0.0%) | 1 (0.1%) |
| **Liver function alterations** |  |  |  |
| Elevated transaminases | 176 (8.6%) | 91 (9.1%) | 85 (8.1%) |
| **Neurologic alterations** |  |  |  |
| Disorders of nervous system | 18 (0.9%) | 10 (1.0%) | 8 (0.8%) |
| Vision or hearing impairment | 2 (0.1%) | 2 (0.2%) | 0 (0.0%) |
| **Suspected TB-related IRIS** |  |  |  |
| IRIS | 24 (1.2%) | 11 (1.1%) | 13 (1.2%) |
| **Other adverse events** |  |  |  |
| Gastroenteritis and colitis | 111 (5.4%) | 58 (5.8%) | 53 (5.0%) |
| Malnutrition | 62 (3.0%) | 27 (2.7%) | 35 (3.3%) |
| Abnormal weight loss | 48 (2.3%) | 27 (2.7%) | 21 (2.0%) |
| Unattended death | 43 (2.1%) | 22 (2.2%) | 21 (2.0%) |
| Metabolic disorders | 30 (1.5%) | 17 (1.7%) | 13 (1.2%) |
| Respiratory failure, unspecified | 16 (0.8%) | 6 (0.6%) | 10 (0.9%) |
| Skin eruption | 11 (0.5%) | 9 (0.9%) | 2 (0.2%) |
| Other haematological disorders | 9 (0.4%) | 2 (0.2%) | 7 (0.7%) |
| Cardiac failure and arrhythmia | 7 (0.3%) | 2 (0.2%) | 5 (0.5%) |
| Other secondary pulmonary hypertension | 4 (0.2%) | 2 (0.2%) | 2 (0.2%) |
| Fungal infection, parasitic infections or subcutaneous | 3 (0.1%) | 2 (0.2%) | 1 (0.1%) |
| Skin infection | 3 (0.1%) | 1 (0.1%) | 2 (0.2%) |
| HIV complications | 2 (0.1%) | 2 (0.2%) | 0 (0.0%) |
| Trauma or injury | 2 (0.1%) | 1 (0.1%) | 1 (0.1%) |
| URTI, otitis, conjunctivitis and oral infections | 2 (0.1%) | 0 (0.0%) | 2 (0.2%) |
| Vision or hearing impairment | 2 (0.1%) | 1 (0.1%) | 1 (0.1%) |
| Congenital malformation of heart, unspecified | 1 (0.0%) | 0 (0.0%) | 1 (0.1%) |
| Myocarditis | 1 (0.0%) | 0 (0.0%) | 1 (0.1%) |
| Nosocomial condition | 1 (0.0%) | 1 (0.1%) | 0 (0.0%) |
| Other gastrointestinal disorders | 1 (0.0%) | 1 (0.1%) | 0 (0.0%) |
| Pneumonitis due to inhalation of oils and essences | 1 (0.0%) | 1 (0.1%) | 0 (0.0%) |
| Sickle-cell disease | 1 (0.0%) | 0 (0.0%) | 1 (0.1%) |
| Unspecified hemorrhoids | 1 (0.0%) | 0 (0.0%) | 1 (0.1%) |

---

#### TLF 27: Table

|  |  |  |  |  |
| :--- | :---: | :---: | :---: | :---: |
| None | 112 (79.4) | 109 (79.0) | 103 (76.3) | 108 (81.8) |
| 2 NRTI + Lopinavir/r | 16 (11.3) | 6 (4.35) | 12 (8.89) | 5 (3.79) |
| 3 NRTI | 0 (0.0) | 8 (5.80) | 0 (0.0) | 4 (3.03) |
| 2 NRTI + Nevirapine | 1 (0.71) | 0 (0.0) | 2 (1.48) | 0 (0.0) |
| 2 NRTI + Dolutegravir | 12 (8.51) | 15 (10.9) | 18 (13.3) | 15 (11.4) |
| Unknown | 1 (0.7) | 2 (1.4) | 5 (3.6) | 10 (7.0) |

---

#### TLF 28: Table

|  |  |  |  |  |
| :--- | :---: | :---: | :---: | :---: |
| Yes but stopped | 13 (9·15) | 15 (10·8) | 4 (2·88) | 4 (2·94) |
| Ongoing | 30 (21·1) | 38 (27·3) | 39 (28·1) | 43 (31·6) |
| Never | 96 (67·6) | 85 (61·2) | 94 (67·6) | 89 (65·4) |
| Unknown | 3 (2·11) | 1 (0·72) | 2 (1·44) | 0 (0·0) |

---

#### TLF 29: Table

| Death | No Yes | 0 | - |
| :--- | :---: | :---: | :---: |
| Time of follow-up | Numeric<br>Range (0.1-365.1) | 0 | - |

---

#### TLF 30: Table

| Section/Topic | Item no | Checklist item | Page no |
| :--- | :---: | :---: | :---: |
| **Title and abstract** |  |  |  |
| 1a | 1a | Identification as a randomised trial in the title | p1 |
| 1b | 1b | Structured summary of trial design, methods, results, and conclusions (for specific guidance see ACE checklist for abstracts,<br>Table 3) | p3 |
| **Introduction** |  |  |  |
| **Background and objectives** |  |  |  |
| 2a | 2a | Scientific background and explanation of rationale | p5 |
| 2b | 2b | Specific objectives or hypotheses | p5 |
| **Methods** |  |  |  |
| **Trial design** |  |  |  |
| 3a | 3a | Description of trial design (such as parallel, factorial) including allocation ratio | pp5-6 |
| 3b« ǂ | 3b« ǂ | Type of adaptive design used, with details of the pre-planned trial adaptations and the statistical information informing the<br>adaptations | p6 |
| 3c«3b | 3c«3b | Important changes to the design or methods after trial commencement (such as eligibility criteria) outside the scope of the<br>pre-planned adaptive design features, with reasons | p6 |
| **Participants** |  |  |  |
| 4a | 4a | Eligibility criteria for participants | p6 |
| 4b | 4b | Settings and locations where the data were collected | p5 |
| 5 | 5 | The interventions for each group with sufficient details to allow replication, including how and when they were actually<br>administered | p6 |
| **Interventions** |  |  |  |
| **Outcomes** |  |  |  |
| 6a | 6a | Completely define pre-specified primary and secondary outcome measures, including how and when they were assessed.<br>Any other outcome measures used to inform pre-planned adaptations should be described with the rationale | p7 |
| 6b | 6b | Any unplanned changes to trial outcomes after the trial commenced, with reasons | p7 |
| **Sample size and operating characteristics** |  |  |  |
| 7a | 7a | How sample size and operating characteristics were determined | pp7-8 |
| 7b | 7b | Pre-planned interim decision-making criteria to guide the trial adaptation process; whether decision-making criteria were<br>binding or non-binding; pre-planned and actual timing and frequency of interim data looks to inform trial adaptations | p6 |
| **Randomisation** |  |  |  |
| **Sequence generation** |  |  |  |
| 8a | 8a | Method used to generate the random allocation sequence | p6 |
| 8b | 8b | Type of randomisation; details of any restriction (such as blocking and block size); any changes to the allocation rule after<br>trial adaptation decisions; any pre-planned allocation rule or algorithm to update randomisation with timing and frequency<br>of updates | p6 |
| **Allocation concealment mechanism** |  |  |  |
| 9 | 9 | Mechanism used to implement the random allocation sequence (such as sequentially numbered containers), describing any<br>steps taken to conceal the sequence until interventions were assigned | p6 |
| **Implementation** |  |  |  |
| 10 | 10 | Who generated the random allocation sequence, who enrolled participants, and who assigned participants to interventions | p6 |
| **Blinding** |  |  |  |
| 11a | 11a | If done, who was blinded after assignment to interventions (for example, participants, care providers, those assessing<br>outcomes) and how | N/A |
| 11b | 11b | If relevant, description of the similarity of interventions | N/A |
| 11c ǂ | 11c ǂ | Measures to safeguard the confidentiality of interim information and minimise potential operational bias during the trial | p6 |
| **Statistical methods** |  |  |  |
| 12a | 12a | Statistical methods used to compare groups for primary and secondary outcomes, and any other outcomes used to make pre-<br>planned adaptations | pp7-8 |
| 12b« ǂ | 12b« ǂ | For the implemented adaptive design features, statistical methods used to estimate treatment effects for key endpoints and to<br>make inferences | p6 |
| 12c«2b | 12c«2b | Methods for additional analyses, such as subgroup analyses and adjusted analyses | p8 |
| **Results** |  |  |  |
| **Participant flow (a diagram is strongly recommended)** |  |  |  |
| 13a | 13a | For each group, the numbers of participants who were randomly assigned, received intended treatment, and were analysed<br>for the primary outcome and any other outcomes used to inform pre-planned adaptations, if applicable | p9 |
| 13b | 13b | For each group, losses and exclusions after randomisation, together with reasons | Fig1 |
| **Recruitment** |  |  |  |
| 14a | 14a | Dates defining the periods of recruitment and follow-up, for each group | p5 |

---

#### TLF 31: Table

|  | 14b † 14c ǂ | Why the trial ended or was stopped Specify what trial adaptation decisions were made in light of the pre-planned decision-making criteria and observed accrued data | p8 p8 |
| :--- | :---: | :---: | :---: |
| Baseline data | 15a«15 | A table showing baseline demographic and clinical characteristics for each group | Table 1 |
|  | 15b ǂ | Summary of data to enable the assessment of similarity in the trial population between interim stages | Fig S1 |
| Numbers analysed | 16 | For each group, number of participants (denominator) included in each analysis and whether the analysis was by original<br>assigned groups | p9 |
| Outcomes and estimation | 17a | For each primary and secondary outcome, results for each group, and the estimated effect size and its precision (such as 95% confidence interval) | p10 |
|  | 17b | For binary outcomes, presentation of both absolute and relative effect sizes is recommended | p10 |
|  | 17c ǂ | Report interim results used to inform interim decision-making | Fig S1 |
| Ancillary analyses | 18 | Results of any other analyses performed, including subgroup analyses and adjusted analyses, distinguishing pre-specified<br>from exploratory | pp10-11 |
| Harms | 19 | All important harms or unintended effects in each group (for specific guidance see CONSORT for harms) 1 | pp10-11 |
| **Discussion** |  |  |  |
| Limitations | 20 | Trial limitations, addressing sources of potential bias, imprecision, and, if relevant, multiplicity of analyses | p13 |
| Generalisability | 21 | Generalisability (external validity, applicability) of the trial findings | p12 |
| Interpretation | 22 | Interpretation consistent with results, balancing benefits and harms, and considering other relevant evidence | pp11-12 |
| **Other information** |  |  |  |
| Registration | 23 | Registration number and name of trial registry | p5 |
| Protocol | 24a«24 | Where the full trial protocol can be accessed | p5 |
| SAP and other relevant trial documents | 24b ǂ | Where the full statistical analysis plan and other relevant trial documents can be accessed | p8 |
| Funding | 25 | Sources of funding and other support (such as supply of drugs), role of funders | p3, p9 |

---

### §14.2 Figures — protocol `COPD.pdf`

**Package gate:** INVALID · **6** figure(s) collected.

_Figure explanations are included only if already in session cache; this export does not call the LLM explain step._

#### Figure 1: Figure

- **Source:** Protocol · page 20
- **Type:** STUDY_DESIGN

**Surrounding page text:**

TMF-13811028 CONFIDENTIAL 208657 Protocol Amendment 6 20 1.2. Schema 

#### Figure 2: Figure

- **Source:** Protocol · page 68
- **Type:** SAFETY

**Surrounding page text:**

TMF-13811028 CONFIDENTIAL 208657 Protocol Amendment 6 68 Liver Chemistry Stopping Algorithm Abbreviations: ALT = alanine transaminase; bili = bilirubin; INR = international normalized ratio; SAE = serious adverse event; ULN = upper limit of normal 

#### Figure 3: Figure

- **Source:** Protocol · page 69
- **Type:** SAFETY

**Surrounding page text:**

TMF-13811028 CONFIDENTIAL 208657 Protocol Amendment 6 69 Liver Chemistry Increased Monitoring Algorithm with Continued Therapy for participants with ALT 3xULN but <8xULN and who do not meet any liver stopping criteria Abbreviations: ALT = alanine transaminase; bili = bilirubin; INR = international normalized ratio; SAE = serious adverse event; ULN = upper limit of normal. Refer to Appendix 7: Liver Safety Required Actions and Follow up Assessments for required actions, monitoring and follow up assessments for any event that met liver stopping or liver monitoring criteria. 7.1.1.1. Study Intervention Restart or Rechallenge after liver stopping criteria met Study treatment restart or rechallenge after liver chemistry stopping criteria are met, by any participant in this study, is not allowed. 7.1.2. QTc Stopping Criteria • The QT correction Fridericia formula must be used for each individual participant to determine eligibility for and discontinuation from IP. This formula may not be changed or substituted once the participant has been enrolled. A participant who meets either bulleted criteria based on the average of triplicate ECG readings will be withdrawn from study treatment intervention but not from the study: • QTcF >500 msec OR Uncorrected QT >600 msec • Change from baseline of QTcF >60 msec 

#### Figure 4: Figure S1: Stopping Boundaries

- **Source:** Tables and figures.pdf · page 7
- **Type:** KAPLAN_MEIER

**Surrounding page text:**

6 Figures Figure S1 Stopping Boundaries The O’Brien Fleming stopping boundaries were applied to each of the previous primary endpoint analysis (15-days absolute mortality (Figure 7 Panel A), 1-year absolute mortality (Figure 7 Panel B), mortality incidence rate (Figure 7 Panel C), and survival analysis according to time-to-event analysis (Figure 7 Panel D)). Boundaries were constructed and evaluated independently for each marginal treatment comparison in the 2×2 factorial design (valganciclovir vs SoC; empirical TB-T vs SoC) and applied to 15-day absolute mortality and time-to-event survival analyses only. The 1-year mortality endpoint was not included in interim monitoring due to limited follow-up at the time of review. 

#### Figure 5: Figure S2: Kaplan–Meier Event Curves for Death excluding participants who died before 48h of enrolment

- **Source:** Tables and figures.pdf · page 8
- **Type:** KAPLAN_MEIER

**Surrounding page text:**

7 Figure S2 Kaplan–Meier Event Curves for Death excluding participants who died before 48h of enrolment Figure S3 Subgroup analysis The calculations were based on flexible parametric survival models as in the principal model in the multiple imputation datasets to handle missing data. No covariable adjustments were made due to the small number of events. The widths of the confidence intervals have not been adjusted for multiplicity and should not be used in place of hypothesis testing. 

#### Figure 6: Figure S3: Subgroup analysis

- **Source:** Tables and figures.pdf · page 8
- **Type:** KAPLAN_MEIER

**Surrounding page text:**

7 Figure S2 Kaplan–Meier Event Curves for Death excluding participants who died before 48h of enrolment Figure S3 Subgroup analysis The calculations were based on flexible parametric survival models as in the principal model in the multiple imputation datasets to handle missing data. No covariable adjustments were made due to the small number of events. The widths of the confidence intervals have not been adjusted for multiplicity and should not be used in place of hypothesis testing. 

### §14.2 Figures — protocol `Heart failure.pdf`

**Package gate:** INVALID · **3** figure(s) collected.

_Figure explanations are included only if already in session cache; this export does not call the LLM explain step._

#### Figure 1: Figure S1: Stopping Boundaries

- **Source:** Tables and figures.pdf · page 7
- **Type:** KAPLAN_MEIER

**Surrounding page text:**

6 Figures Figure S1 Stopping Boundaries The O’Brien Fleming stopping boundaries were applied to each of the previous primary endpoint analysis (15-days absolute mortality (Figure 7 Panel A), 1-year absolute mortality (Figure 7 Panel B), mortality incidence rate (Figure 7 Panel C), and survival analysis according to time-to-event analysis (Figure 7 Panel D)). Boundaries were constructed and evaluated independently for each marginal treatment comparison in the 2×2 factorial design (valganciclovir vs SoC; empirical TB-T vs SoC) and applied to 15-day absolute mortality and time-to-event survival analyses only. The 1-year mortality endpoint was not included in interim monitoring due to limited follow-up at the time of review. 

#### Figure 2: Figure S2: Kaplan–Meier Event Curves for Death excluding participants who died before 48h of enrolment

- **Source:** Tables and figures.pdf · page 8
- **Type:** KAPLAN_MEIER

**Surrounding page text:**

7 Figure S2 Kaplan–Meier Event Curves for Death excluding participants who died before 48h of enrolment Figure S3 Subgroup analysis The calculations were based on flexible parametric survival models as in the principal model in the multiple imputation datasets to handle missing data. No covariable adjustments were made due to the small number of events. The widths of the confidence intervals have not been adjusted for multiplicity and should not be used in place of hypothesis testing. 

#### Figure 3: Figure S3: Subgroup analysis

- **Source:** Tables and figures.pdf · page 8
- **Type:** KAPLAN_MEIER

**Surrounding page text:**

7 Figure S2 Kaplan–Meier Event Curves for Death excluding participants who died before 48h of enrolment Figure S3 Subgroup analysis The calculations were based on flexible parametric survival models as in the principal model in the multiple imputation datasets to handle missing data. No covariable adjustments were made due to the small number of events. The widths of the confidence intervals have not been adjusted for multiplicity and should not be used in place of hypothesis testing. 
