"""
LLM composition-step outputs for MED1-202201 (CADLY II).
Each entry was written from the source blocks the engine resolved for that section
(population_plan.json) under the rulebook prompt for the section. Source tags in
square brackets map to the trace log. Gaps follow rule G7.
"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from summaries import SUMM, TEMPLATE_TABLES

ARM1, ARM2 = "HD-WLE", "HD-WLE + CAD EYE"
DR = lambda s: {"placeholder": f"[DATA REQUIRED — {s}]"}
PEND = lambda s: {"placeholder": f"[PENDING — {s}]"}
def T(caption, rows, source, note=None):
    key = next((k for k in SUMM if caption.startswith(k)), None)
    return {"caption": caption, "table": rows, "source": source, "summary": SUMM.get(key), **({"note": note} if note else {})}

out = {}

out["_arm_map"] = {r"\bHD-WL\b(?!E)": ARM1, r"\bCADe\b": ARM2}

out["_fields"] = {
    "study_title": "Real-time use of artificial intelligence (CAD EYE) in the colorectal cancer surveillance of Lynch syndrome patients (CADLYII) – an international multicenter trial",
    "protocol_number_short": "MED1-202201",
    "report_date": "[DATA REQUIRED — report date]",
    "test_product": "CAD EYE (Endoscopy Support Program; model/type EW10-EC02), FUJIFILM Corporation — investigational device: CE-marked endoscopic video image interpretive software",
    "indication": "Colorectal cancer surveillance in patients with Lynch syndrome ((likely) pathogenic germline variant in MLH1, MSH2, MSH6 or PMS2, or 3′ EPCAM deletion)",
    "study_description": "Prospective, international, multicentre, randomised (1:1), controlled, open-label, two-arm trial comparing high-definition white-light endoscopy (HD-WLE) with HD-WLE plus real-time computer-aided detection (CAD EYE) during surveillance colonoscopy",
    "sponsor": "Investigator-initiated trial; financially sponsored by the Department of Internal Medicine I, University Hospital Bonn [CONFIRM LEGAL SPONSOR]",
    "protocol_number": "MED1-202201 (CADLYII); DRKS00030695; final protocol Version 6.0, 02 April 2025",
    "phase": "Not applicable (medical device investigation)",
    "study_dates": "May 2023 (first patient first visit, planned) to December 2025 (last patient last visit, planned) [CONFIRM ACTUAL FPFV/LPLV]",
    "investigators": "Prof. Dr. med. Jacob Nattermann (Principal Investigator) and Dr. med. Robert Hüneburg (Representative), Department of Internal Medicine I, National Center for Hereditary Tumor Syndromes, University Hospital Bonn, Germany",
    "medical_officer": None, "sponsor_signatory": None,
    "therapeutic_area": "LYNCH SYNDROME AND COLORECTAL CANCER SURVEILLANCE",
    "personnel": [
        ("Principal Investigator", "Prof. Dr. med. Jacob Nattermann — Department of Internal Medicine I, National Center for Hereditary Tumor Syndromes, University Hospital Bonn"),
        ("Representative of Principal Investigator", "Dr. med. Robert Hüneburg — Department of Internal Medicine I, National Center for Hereditary Tumor Syndromes, University Hospital Bonn"),
        ("Sponsor / financing", "Department of Internal Medicine I, University Hospital Bonn (investigator-initiated trial) [CONFIRM LEGAL SPONSOR]"),
        ("Coordinating research centre (project management)", "Clinical Study Core Unit, Study Center Bonn (SCB/SZB), Institute of Clinical Chemistry and Clinical Pharmacology, University Hospital Bonn"),
        ("Statistician", "PD Dr. med. habil. Christoph Engel — Institute for Medical Informatics, Statistics and Epidemiology (IMISE), University of Leipzig"),
        ("Randomisation", "IMISE, University of Leipzig (central web-based randomisation)"),
        ("Data management", "Department of IMBIE, Study Center Bonn (SZB), University Hospital of Bonn"),
        ("Monitoring (Clinical Research Associates)", "Personnel of the coordinating study site (SZB) [DATA REQUIRED — names]"),
        ("Histopathology", "Experienced gastrointestinal pathologists designated at each centre, blinded to endoscopic technique and optical diagnosis"),
        ("Medical adviser", "[DATA REQUIRED — sponsor medical officer]"),
    ],
    "_keep_template": ["5.1", "6"],
    "_template_table_summaries": TEMPLATE_TABLES,
    "_product_terms": ["CAD EYE", "CADe", "artificial intelligence"],
    "_replace_template": ["5.2", "5.3"],
    "ethics_sites": ["Bonn", "Magdeburg", "Bochum", "Leipzig", "Hamburg", "Regensburg", "Amsterdam", "Barcelona", "Leuven"],
    "appendix_notes": {
        "16.1.1": "Protocol Version 6.0 (02 April 2025); amendment history [DATA REQUIRED]",
        "16.1.2": "Electronic CRF (REDCap EDC)",
        "16.1.3": "Ethics committee list and sample subject information/ICF (incl. Dutch recruitment procedure, protocol Appendix 20)",
        "16.1.5": "CADLY2 investigators (TLF investigator list)",
        "16.1.7": "Central web-based minimisation with stochastic component (IMISE, University of Leipzig)",
        "16.1.8": "CAD EYE EW10-EC02, CE certificate G1 020011 0048; ELUXEO 7000 series system",
        "16.1.10": "Statistical Analysis Plan Version 1.0, 12 November 2025",
        "16.1.12": "Hüneburg R, van Bokhorst QNE, Pellisé M, et al. Lancet Gastroenterol Hepatol 2026 (CADLY2)",
    },
}

out["_synopsis"] = {
    "header": "NAME OF SPONSOR: Department of Internal Medicine I, University Hospital Bonn (IIT) [CONFIRM]\nNAME OF FINISHED PRODUCT: CAD EYE (EW10-EC02), FUJIFILM\nNAME OF ACTIVE INGREDIENT(S): Not applicable (medical device)",
    "header_company": "NAME OF COMPANY: Department of Internal Medicine I, University Hospital Bonn [CONFIRM]\nNAME OF FINISHED PRODUCT: CAD EYE (EW10-EC02)\nNAME OF ACTIVE INGREDIENT(S): Not applicable",
    "title": "Real-time use of artificial intelligence (CAD EYE) in the colorectal cancer surveillance of Lynch syndrome patients (CADLYII) – an international multicenter trial (MED1-202201; DRKS00030695)",
    "investigators": "Principal Investigator: Prof. Dr. med. Jacob Nattermann; Representative: Dr. med. Robert Hüneburg (University Hospital Bonn). Full list: Appendix 16.1.5.",
    "centres": "9 centres in Germany, the Netherlands, Spain and Belgium (Italy listed in the protocol) [CONFIRM ENROLLING SITES]; 37 endoscopists.",
    "publication": "Hüneburg R, van Bokhorst QNE, Pellisé M, et al. Lancet Gastroenterol Hepatol 2026 (CADLY2).",
    "period": "From: May 2023 (planned FPFV)\nTo: December 2025 (planned LPLV)\n[CONFIRM ACTUAL DATES]",
    "phase": "Not applicable (device)",
    "objectives": "**Primary:** To compare the adenoma detection rate (ADR) with versus without real-time computer-aided detection (CAD EYE, Fujifilm) in patients with Lynch syndrome.\n**Secondary:** To compare, between arms, the number, size, morphology, histology and location of adenomas, advanced adenomas, serrated lesions and all polyps; detection of colorectal cancer; examination/procedure times; detection by centre/prior AI experience, interval since and findings of the previous colonoscopy and pathogenic variant; the sensitivity/specificity of the CAD EYE differentiation mode; and false-positive lesions.",
    "methodology": "Prospective, international, multicentre, randomised, controlled, open-label, two-arm superiority trial. Eligible patients scheduled for surveillance colonoscopy were randomised 1:1 to HD-WLE or HD-WLE + CAD EYE by central minimisation stratified by previous colorectal cancer, pathogenic variant, centre, sex and interval since the last colonoscopy. Each patient had one study colonoscopy (minimum 6-minute withdrawal) and a telephone follow-up within 30 days for histopathology results and adverse events. Pathologists were blinded to arm and optical diagnosis.",
    "number_of_patients": "**Planned:** 764 randomised (382 per arm) to obtain 724 evaluable.\n**Analysed:** Full analysis set 733 (HD-WLE 369; HD-WLE + CAD EYE 364) [Supplementary Table 2]. Randomised/safety set: [DATA REQUIRED].",
    "diagnosis_inclusion": "Adults (≥18 years) with Lynch syndrome ((likely) pathogenic germline variant in MLH1, MSH2, MSH6, PMS2 or 3′ EPCAM deletion) scheduled for surveillance colonoscopy who gave written informed consent; key exclusions: extensive colorectal surgery, colonoscopy within 12 months, symptoms, inflammatory bowel disease, pregnancy.",
    "test_product": "Test: CAD EYE (EW10-EC02, FUJIFILM) real-time detection support used during colonoscope withdrawal with HD-WLE (ELUXEO system). Reference: HD-WLE alone. Single procedure per patient.",
    "duration": "Screening up to 90 days; one study colonoscopy (day 0); telephone follow-up day 1–30. Total participation 2–120 days per patient.",
    "criteria": "**Primary:** Adenoma detection rate (proportion of patients with ≥1 adenoma).\n**Secondary:** Detection rates and numbers of polyps, advanced adenomas, sessile serrated lesions, proximal serrated polyps, proximal adenomas and colorectal carcinomas; lesion size and Paris morphology; procedure, caecal intubation, withdrawal and intervention times; CAD EYE differentiation accuracy; false positives; (serious) adverse events.",
    "statistical_methods": "Primary (confirmatory): multivariable logistic regression of ADR on study arm adjusted for the stratification factors, FAS (ITT), two-sided α = 0.05. Secondary/subgroup analyses exploratory without multiplicity adjustment (logistic, negative binomial/Poisson or linear regression by scale); diagnostic accuracy with 95% CIs; AEs descriptive. No imputation; no interim analysis.",
    "summary_conclusions": "**SUMMARY CONCLUSIONS**\n**EFFICACY RESULTS:** In the FAS (n = 733), the crude ADR was 30.9% (114/369; 95% CI 26.4–35.8) with HD-WLE and 33.8% (123/364; 29.1–38.8) with HD-WLE + CAD EYE [Supplementary Table 2]. Advanced ADR was 9.2% vs 10.2% and sessile serrated lesion detection rate 10.8% vs 9.6% [Supplementary Tables 7, 8]. Adjusted primary analysis (odds ratio, 95% CI, p): [DATA REQUIRED — primary model TLF].\n**SAFETY RESULTS:** [DATA REQUIRED — AE/SAE/ADE summary by arm].\n**CONCLUSION:** [PENDING — depends on primary adjusted result and safety tables].\n**DATE OF THE REPORT:** [DATA REQUIRED]",
}

out["4"] = [T("Table 4-1 List of abbreviations", [["Abbreviation", "Definition"]] + [list(x) for x in [
    ("ADE", "Adverse device effect"), ("ADR", "Adenoma detection rate"), ("AE", "Adverse event"), ("AGREE", "Adverse events in gastrointestinal endoscopy (classification)"),
    ("AI", "Artificial intelligence"), ("ASADE", "Anticipated serious adverse device effect"), ("BBPS", "Boston Bowel Preparation Scale"),
    ("BLI", "Blue Light Imaging"), ("CA", "Competent authority"), ("CADe / CADx", "Computer-aided detection / characterisation"), ("CI", "Confidence interval"),
    ("CRC", "Colorectal cancer"), ("CSR", "Clinical study report"), ("DRKS", "Deutsches Register Klinischer Studien"), ("EC", "Ethics committee"),
    ("eCRF", "Electronic case report form"), ("EDC", "Electronic data capture"), ("ESGE", "European Society of Gastrointestinal Endoscopy"),
    ("FAS", "Full analysis set"), ("FPFV", "First patient first visit"), ("GCP", "Good Clinical Practice"), ("HD-WLE", "High-definition white-light endoscopy"),
    ("HGD", "High-grade dysplasia"), ("ICF", "Informed consent form"), ("IIT", "Investigator-initiated trial"), ("IMBIE", "Institut für Medizinische Biometrie, Informatik und Epidemiologie"),
    ("IMISE", "Institute for Medical Informatics, Statistics and Epidemiology, University of Leipzig"), ("ITT", "Intention-to-treat"), ("LCI", "Linked Color Imaging"),
    ("LPLV", "Last patient last visit"), ("LS", "Lynch syndrome"), ("MGCS", "Modified Gloucester Comfort Scale"), ("NPV / PPV", "Negative / positive predictive value"),
    ("OR", "Odds ratio"), ("PPS", "Per-protocol set"), ("PSPDR", "Proximal serrated polyp detection rate"), ("RR", "Rate ratio"), ("SADE", "Serious adverse device effect"),
    ("SAE", "Serious adverse event"), ("SAP", "Statistical analysis plan"), ("SDV", "Source data verification"), ("SSL", "Sessile serrated lesion"),
    ("SSL-DR", "Sessile serrated lesion detection rate"), ("SZB / SCB", "Studienzentrum Bonn / Study Center Bonn"), ("TLF", "Tables, listings and figures"),
    ("TSA", "Traditional serrated adenoma"), ("USADE", "Unanticipated serious adverse device effect")]], "PROTOCOL §3 + SAP §9.1 + CSR body scan")]

out["5.1"] = [
    "The study protocol, its amendments, the subject information and the informed consent form were submitted to and approved by the competent ethics committees before any study-specific procedure. The Study Coordinating Center (SZB) submitted the documents to the German ethics committees; submissions to the Dutch and Spanish ethics committees were made by the local trial sites. Approval details for each centre are given in Table I and Appendix 16.1.3.",
    DR("ethics committee name, chair and approval date of the final protocol and each amendment for every enrolling centre (eTMF)"),
]
out["5.2"] = ["The study was conducted in accordance with the Declaration of Helsinki, the ICH Guideline for Good Clinical Practice and the relevant national regulations (protocol Section 16). The study was additionally conducted in accordance with DIN EN ISO 14155 (clinical investigation of medical devices) and the applicable national regulations of each participating country."]
out["5.3"] = ["All patients gave written informed consent before any study-specific procedure. In accordance with ISO 14155, the local investigator informed each patient of the nature, importance, procedures, risks and consequences of the study and of insurance arrangements, using written information in the patient's language. Consent forms were personally dated and signed by the patient and the investigator, a copy was given to the patient, and the originals were filed in the investigator site file. Patients could withdraw consent at any time without giving reasons and without disadvantage.", "In addition, patients were asked whether their primary care physician could be informed of their participation; agreement or refusal was documented in the medical record. At the Dutch site, eligible patients were first briefed by their treating team and approached by a member of the research team only after agreeing; they received the information letter ideally 2 weeks (minimum 7 days) before the examination (protocol Appendix 20). Patients were to be re-consented with revised information in case of substantial amendments. A sample of the patient information and consent form is provided in Appendix 16.1.3."]
out["5.4"] = [
    "The study was registered in the Deutsches Register Klinischer Studien (DRKS00030695). CAD EYE (EW10-EC02) was CE-marked and was used within its intended purpose; incidents at German sites were reportable to the competent authority (BfArM) and serious incidents at the Belgian site to FAGG under materiovigilance provisions. No EudraCT number applies (medical device investigation).",
    DR("competent authority approvals/notifications per country (dates, reference numbers)"),
]
out["6"] = ["The complete list of CADLY2 investigators and their affiliations is provided in Appendix 16.1.5."]
out["8"] = [
    {"label": "Primary Objective"},
    "The primary objective was to compare the adenoma detection rate (ADR) with and without a computer-aided detection system (CAD EYE, Fujifilm) in patients with Lynch syndrome.",
    {"label": "Secondary Objectives"},
    "• To compare the size, morphology and histology of adenomas detected and resected in both arms in terms of mean/absolute number and anatomical location (proximal/distal).",
    "• To compare the size, morphology and histology of advanced adenomas in terms of mean/absolute number, detection rate and anatomical location.",
    "• To compare the size, morphology and histology of serrated polyps (sessile serrated lesions, hyperplastic polyps, traditional serrated adenomas) in terms of mean/absolute number, detection rate and anatomical location.",
    "• To compare the size, morphology and histology of all polyps in terms of mean/absolute number, detection rate and anatomical location.",
    "• To compare detection rate and mean/absolute number of adenomas and serrated polyps with and without CAD EYE depending on centre and previous experience with artificial-intelligence systems.",
    "• To compare detection of colorectal cancer with and without CAD EYE.",
    "• To compare examination and procedure times with and without CAD EYE.",
    "• To assess the risk of sessile serrated lesion, adenoma and carcinoma formation depending on the interval since and findings of the last colonoscopy and on the underlying pathogenic variant.",
    "• To assess the sensitivity and specificity of the CAD EYE polyp differentiation mode.",
    "• To explore false-positive lesions of the CAD EYE system.",
]
out["9.1"] = [
    "CADLY II was a prospective, international, multicentre, randomised, controlled, open-label, two-arm study performed by experienced endoscopists in expert centres. Asymptomatic patients with Lynch syndrome scheduled for surveillance colonoscopy were randomised 1:1 to:",
    f"• Arm 1: standard high-definition white-light endoscopy ({ARM1});",
    f"• Arm 2: standard high-definition white-light endoscopy with additional use of CAD EYE ({ARM2}).",
    "Randomisation was stratified by previous CRC, underlying pathogenic variant, centre, sex and interval since the last colonoscopy. The study comprised a screening phase (up to 90 days), one study colonoscopy at baseline (day 0) and a telephone follow-up on days 1–30 to communicate histopathology results and record adverse events. A total of 764 patients were planned.",
]
out["9.1.1"] = [
    "Per patient, participation comprised screening (day −90 to day 0), the study colonoscopy (day 0) and follow-up by telephone (day 1–30), for a total duration of 2–120 days. The planned recruitment period was 32 months, with first patient first visit planned for May 2023 and last patient last visit for December 2025.",
    DR("actual FPFV and LPLV dates (CTMS)"),
    T("Figure I Schematic chart of Protocol", [["Screening (day −90 to 0)", "Randomisation 1:1 (screening or day 0)", "Study colonoscopy (day 0)", "Follow-up call (day 1–30)"],
                                                ["Consent, eligibility, history", "→ Arm 1", ARM1, "Histopathology, AEs"],
                                                ["", "→ Arm 2", ARM2 + " (AI-E)", "Histopathology, AEs"]], "PROTOCOL §2 Study Flow Chart, §6.5"),
]
out["9.1.2"] = [
    "The protocol planned the study at experienced centres in Germany (Bonn, Magdeburg, Bochum, Leipzig, Hamburg, Regensburg), the Netherlands (Amsterdam), Spain (Barcelona), Italy (Rozzano) and Belgium (Leuven). The SAP centre subgroups and the TLFs list nine enrolling centres (pseudonymised A–I in the TLFs); Rozzano is not included in the SAP list. Thirty-seven endoscopists performed study colonoscopies [Supplementary Table 1].",
    T("Table 9-1 Participating centres (as planned in the protocol)", [["Country", "Centre", "Principal investigator(s)"],
        ["Germany", "University Hospital Bonn, Medizinische Klinik und Poliklinik I", "Prof. Dr. J. Nattermann / Dr. R. Hüneburg"],
        ["Germany", "Otto-von-Guericke-Universität Magdeburg, Gastroenterology", "Prof. Dr. J. Weigt / Prof. Dr. A. Link"],
        ["Germany", "Ruhr-Universität Bochum, Knappschaftskrankenhaus", "Dr. D. Vangala / Dr. M. Steckstor"],
        ["Germany", "Universitätsklinikum Leipzig", "Prof. Dr. A. Hoffmeister / PD Dr. M. Hollenbach"],
        ["Germany", "Universitätsklinikum Hamburg-Eppendorf, Interdisciplinary Endoscopy", "Prof. Dr. T. Rösch"],
        ["Germany", "Universitätsklinikum Regensburg, Innere Medizin I", "PD Dr. A. Kandulski"],
        ["Netherlands", "Amsterdam University Medical Centers", "Prof. Dr. E. Dekker"],
        ["Spain", "Hospital Clínic de Barcelona / IDIBAPS", "Dr. M. Pellisé / Dr. F. Balaguer"],
        ["Italy", "IRCCS Istituto Clinico Humanitas, Rozzano", "Prof. Dr. C. Hassan / Prof. Dr. A. Repici"],
        ["Belgium", "UZ Leuven", "Prof. Dr. R. Bisschops"]], "PROTOCOL §4 Trial administration structure"),
    {"placeholder": "[CONFIRM — protocol §6.3 states 9 centres (5 German) but lists 6 German sites + 4 other; map TLF centre codes A–I to sites and add patients randomised per centre (CTMS)]"},
]
out["9.2"] = [
    "A randomised parallel-group design with HD-WLE as control was chosen because HD-WLE is the ESGE-recommended standard for LS surveillance and allows the incremental effect of CAD EYE to be isolated. Randomisation by central minimisation with a stochastic component balanced the main prognostic factors for neoplasia detection — previous CRC, pathogenic variant, centre, sex and surveillance interval — and ensured allocation concealment; these factors were also the covariates of the primary analysis.",
    "Endoscopists could not be blinded to the use of CAD EYE. To limit ascertainment bias, histopathology, the reference standard for adenoma detection, was assessed by pathologists blinded to the endoscopic technique and the optical diagnosis; patients were informed of their allocation only after the examination. A minimum 6-minute withdrawal, mandatory rectal retroflexion, bowel-preparation documentation (BBPS) and the prohibition of other detection-enhancing techniques standardised examination quality across arms.",
    "ADR was selected as primary endpoint because it is a widely used, well-accepted quality endpoint in colonoscopy studies, including in LS, and is inversely associated with interval CRC risk. Participating endoscopists had performed at least 2000 colonoscopies and received standardised CAD EYE training.",
]
out["9.3"] = ["Male and female adults with Lynch syndrome undergoing surveillance colonoscopy were enrolled; there was no selection with regard to sex."]
out["9.3.3"] = [
    "Patients could withdraw from the study at any time without giving reasons and without disadvantage. The investigator could withdraw patients for safety, behavioural or administrative reasons, e.g. violation of eligibility criteria, risks outweighing benefits, lack of compliance, significant protocol violations or logistical reasons. The circumstances of each withdrawal were documented in the eCRF, the patient was asked to complete an early-termination assessment, and unresolved adverse events were followed up. Data recorded until withdrawal of consent continued to be used where required to assess the device.",
    "Patients randomised but not analysable because of insufficient bowel preparation (BBPS < 2 in any segment) or incomplete colonoscopy could undergo a timely repeat colonoscopy after improved preparation and be included again. Replacement of withdrawn patients was not specified in the protocol; the sample size included a 5% drop-out allowance.",
]
out["9.4.1"] = [
    "All patients received standard bowel preparation according to local practice; sedation was used at the discretion of endoscopist and patient. The colonoscope was advanced in HD-WLE mode to the caecum or (neo-)terminal ileum (photo-documented), after which timing started and bowel preparation was scored with the BBPS. Withdrawal inspection lasted at least 6 minutes and rectal retroflexion was mandatory.",
    f"• Arm 1 ({ARM1}): withdrawal with standard high-definition white light.",
    f"• Arm 2 ({ARM2}): withdrawal with HD-WLE and CAD EYE detection active; detected suspected polyps were marked on the endoscopy screen by a detection box and acoustic signal.",
    "In both arms, detected polyps were described by size, location and Paris classification; the CAD EYE differentiation mode (Blue Light Imaging) was used for characterisation. Lesions optically diagnosed by the endoscopist as neoplastic were resected (biopsied if not resectable) and sent for histopathology in separate containers; the endoscopist's optical diagnosis took precedence over CAD EYE. Obvious diminutive (1–5 mm) hyperplastic lesions in the rectosigmoid could be left in situ but were reported, with at least one resected. All complete colonoscopies were video-recorded.",
]
out["9.4.2"] = [T("Table 9-2 Investigational device", [["Attribute", "Specification"],
    ["Name", "Endoscopy Support Program – CAD EYE"], ["Model / type no.", "EW10-EC02 (software version EW10-EC02 per SAP)"],
    ["Manufacturer", "FUJIFILM Corporation"], ["Regulatory status", "CE-marked (certificate G1 020011 0048, report no. 01); used within intended purpose"],
    ["Description", "Endoscopic video image interpretive software (deep-learning CNN) for the ELUXEO (7000 series) system; detection and characterisation (neoplastic/hyperplastic) of colorectal polyps"],
    ["Material in contact with tissue", "None"], ["Comparator", "Standard HD-WLE without CAD EYE"]], "PROTOCOL §8.1–8.2; SAP §5.2.3"),
    "The detection network was trained and tested on images of 1,596 histologically confirmed polyps (training 1,562; testing 234) with a per-lesion sensitivity of 92.9%. It outputs a bounding box in real time on the endoscopy screen together with a visual assist circle and a detection sound."]
out["9.4.3"] = [
    "Patients were randomised 1:1 at the baseline visit (day 0) or at screening once eligibility was confirmed, using a central, secure web-based tool provided by IMISE, University of Leipzig. A modified minimisation procedure with a stochastic component (Pocock) was applied, stratified by previous CRC (yes/no), pathogenic variant (MLH1, MSH2/EPCAM, MSH6, PMS2), centre, sex and interval since the last colonoscopy (12–23 months, 24–36 months, index colonoscopy or >36 months), ensuring balanced allocation across strata and allocation concealment."]
out["9.4.4"] = ["Not applicable. CAD EYE has no dose; it was used within its CE-marked intended purpose with standard settings (Section 9.4.2)."]
out["9.4.5"] = ["In Arm 2, CAD EYE detection was switched on by a button on the endoscope and used during withdrawal, which started after caecal/ileal intubation and lasted at least 6 minutes. The differentiation mode was switched on after polyp detection, following a switch to Blue Light Imaging, and its classification was documented before biopsy or resection."]
out["9.4.6"] = ["This was an open-label study: endoscopists could not be blinded to the use of CAD EYE. Pathologists were blinded to the endoscopic technique and to the optical diagnosis of lesions. Patients were informed of the randomisation result only after the endoscopic examination."]
out["9.4.7"] = [
    "Previous treatments for the study-specific condition (pathogenic germline variant, previous cancer and surgery, result of the last colonoscopy) were documented in the eCRF; medications were not documented. No concomitant medication was prohibited. Bowel preparation followed local standards; sedation and butylscopolamine were at the endoscopist's discretion.",
    "Other techniques to enhance polyp or adenoma detection (Linked Color Imaging, G-EYE, dye staining, Endocuff or caps) were not allowed.",
]
out["9.4.8"] = ["Not applicable as a patient-compliance measure: CAD EYE was operated by the investigator during a single procedure. Procedural adherence (minimum withdrawal time, rectal retroflexion, BBPS documentation) was monitored as part of examination quality."]
out["9.5.1"] = [
    {"label": "Medical history and demographics"},
    "Age, sex, pathogenic variant, previous Lynch syndrome-associated cancer and surgery, and findings and date of the last endoscopy were recorded at screening; pregnancy was queried in women.",
    {"label": "Lesion detection and characterisation"},
    "All detected lesions were documented with size (estimated with endoscopic equipment, e.g. open biopsy forceps, as size comparator), anatomical location and Paris morphology. The CAD EYE differentiation output (neoplastic/hyperplastic) and the endoscopist's optical diagnosis were recorded before resection.",
    {"label": "Histopathology"},
    "All specimens were assessed by blinded gastrointestinal pathologists according to the Vienna classification. Adenomas and sessile serrated lesions were categorised as neoplastic, carcinomas separately, and hyperplastic polyps, inflammation, lymphoid aggregates, normal mucosa and inflammatory or juvenile polyps as non-neoplastic.",
    {"label": "Procedure times and quality parameters"},
    "Procedure time (insertion to extraction), caecal intubation time, withdrawal (inspection) time excluding cleaning, lesion assessment and therapy, and intervention time were measured. Bowel preparation was scored with the BBPS, and patient comfort with the Modified Gloucester Comfort Scale; type of sedation was recorded.",
    {"label": "False positives of CAD EYE"},
    "Lesions detected by CAD EYE (>2 s bounding box) and judged non-neoplastic with high confidence, or resected with clinically non-significant histology, were planned to be counted as false positives; this definition was operationalised in the SAP (Section 9.8).",
    {"label": "Adverse events"},
    "AEs and SAEs were recorded from randomisation until the follow-up call, graded with the AGREE classification for gastrointestinal endoscopy and assessed for intensity, seriousness and relationship to the device/procedure according to ISO 14155 (definitions: protocol Section 10, Appendix 16.1.1).",
    T("Table III Schedule of examinations and procedures", [["Procedure", "Screening (Visit 0, day −90 to 0)", "Treatment (Visit 1, day 0)", "Follow-up (day 1–30)"],
        ["Subject information and informed consent", "X", "", ""], ["Inclusion/exclusion criteria", "X", "X", ""],
        ["Medical history (incl. previous cancer therapies) and demographic data", "X", "", ""], ["Randomisation", "X", "X¹", ""],
        ["Endoscopic examination", "", "X", ""], ["Assessment of AEs/SAEs", "", "X", "X"], ["Communication of histopathology", "", "", "X"]],
      "PROTOCOL §1 Schedule of Activities", "¹ If not already performed at screening. Follow-up by telephone."),
]
out["9.5.2"] = ["ADR is a widely used and well-accepted endpoint in colonoscopy studies, including in Lynch syndrome, and is inversely associated with interval CRC risk; the proximal serrated polyp detection rate is an established additional quality indicator. Histology was classified with the Vienna classification by blinded pathologists, lesion morphology with the Paris classification, bowel preparation with the BBPS, adverse events with the AGREE classification and comfort with the Modified Gloucester Comfort Scale. Diagnostic accuracy analyses followed STARD-AI and the trial was reported according to CONSORT-AI."]
out["9.5.3"] = ["Endpoint definitions are taken from the final SAP (Version 1.0, 12 November 2025), which refined the protocol definitions."]
out["9.5.3.1"] = ["The primary endpoint was the adenoma detection rate (ADR), defined as the proportion of patients with at least one adenoma detected at the study colonoscopy."]
out["9.5.3.2"] = [
    {"label": "Lesion endpoints"},
    "For polyps (all types), adenomas, advanced adenomas (≥10 mm and/or high-grade dysplasia), proximal and distal adenomas, sessile serrated lesions (± dysplasia), traditional serrated adenomas, hyperplastic polyps, proximal serrated polyps and colorectal carcinomas: detection rate (proportion of patients with ≥1 such lesion), number per colonoscopy, size per lesion (polyps, adenomas) and TNM stage (carcinomas), stratified by Paris morphology (with focus on 0-IIb), colon segment and hemicolon. The adenoma detection rate itself was the primary endpoint.",
    {"label": "Procedural endpoints"},
    "Total procedure time, caecal intubation time, withdrawal time, intervention time, BBPS (sufficient if all segment scores ≥2), type of sedation and patient comfort (MGCS dichotomised 1–3 vs 4–5).",
    {"label": "CAD EYE differentiation"},
    "Sensitivity, specificity, PPV and NPV (95% CIs) of the CAD EYE neoplastic/hyperplastic classification against histopathology, primarily with SSL/TSA counted as non-neoplastic and in a sensitivity analysis as neoplastic; the endoscopist's optical diagnosis served as comparator. Proportion of colonoscopies with ≥1 potential false-positive lesion and mean number per patient.",
    {"label": "Safety variables"},
    "Number and proportion of patients with AEs/SAEs by type, relationship to procedure/device, AGREE grade and outcome.",
]
out["9.6"] = [
    "Sites were monitored by personnel of the coordinating centre according to a monitoring plan defining visit frequency and the extent of source data verification; monitors reviewed recruitment, source documents and eCRFs, facilities and AE/SAE reporting. Data were entered in a validated REDCap eCRF with audit trail. Data management followed a data management plan; SAS-programmed plausibility and completeness checks generated queries to sites, and all data-influencing programs were validated. Endoscopists had performed at least 2000 colonoscopies, viewed a standardised CAD EYE training video and completed a quality-metrics questionnaire; colonoscopies were video-recorded and false-positive assessments centrally reviewed by the principal investigator.",
    DR("audits performed (Appendix 16.1.9)"),
]
out["9.7.1"] = [
    {"label": "General methods"},
    "Analyses followed the final SAP (Version 1.0, 12 November 2025), developed according to STARD-AI, CONSORT-AI and SPIRIT-AI, using IBM SPSS Statistics 31. Only the primary endpoint was analysed confirmatorily; all other analyses were exploratory without adjustment for multiplicity. Missing values were described and not imputed. No interim analysis was planned.",
    {"label": "Analysis sets"},
    "Full analysis set (FAS, ITT): all randomised patients with valid informed consent and valid primary endpoint information; patients excluded after randomisation for insufficient bowel preparation or incomplete colonoscopy were not analysed. Per-protocol set (PPS): FAS patients without protocol deviations (sensitivity analysis; not performed if no deviations). Safety analysis set: all randomised patients with a study colonoscopy, analysed as treated.",
    {"label": "Baseline characteristics"},
    "Demographics, genetic and clinical background, colorectal and extracolonic history, symptoms and endoscopist/procedural factors were summarised descriptively by arm without hypothesis testing.",
    {"label": "Primary analysis"},
    "ADR was compared by multivariable logistic regression with adenoma detected (yes/no) as dependent variable and study arm as main independent variable, adjusted for the stratification variables (previous CRC, pathogenic variant, centre, sex, interval since last colonoscopy). H0: OR(HD-WLE vs HD-WLE + CAD EYE) = 1 vs H1: OR ≠ 1; significance if p ≤ 0.05. ORs with 95% CIs and p-values were reported for all covariates.",
    {"label": "Secondary analyses"},
    "Secondary endpoints were analysed descriptively and with regression models adjusted as for the primary analysis: logistic regression (binary), negative binomial or Poisson regression (counts, depending on overdispersion) and linear regression (continuous, transformed if needed). Diagnostic accuracy measures were derived from 2×2 tables with 95% CIs; lesions without CAD EYE output or reference standard were reported descriptively.",
    {"label": "Subgroup analyses"},
    "Exploratory analyses of all endpoints by previous colonoscopy result, interval since previous colonoscopy, pathogenic variant, centre, previous CAD EYE experience (≥20 vs <20 procedures) and, where ≥20 study colonoscopies were performed, by endoscopist, including grouping by historical ADR.",
    {"label": "Safety analyses"},
    "AEs and SAEs were summarised descriptively overall and by arm (patients with ≥1 event, number, type, relationship, AGREE grade, outcome); device-related events (ADE/SADE) per ISO 14155. No hypothesis tests were performed.",
]
out["9.7.2"] = [
    "Based on the CADLY pilot trial (ADR 26.1% with HD-WLE vs 36.0% with CADe), 362 evaluable patients per arm were required to detect this difference with 80% power at a two-sided α of 0.05 (Fisher's exact test, 1:1 allocation; PASS 11). Allowing for 5% drop-out, 764 patients (382 per arm) were to be randomised to obtain 724 evaluable patients.",
    {"placeholder": "[REVIEW — protocol §11.2.8 states '724 subjects need to be enrolled to obtain 362 evaluable per group', inconsistent with §11.2.3 (764 randomised). The CSR uses §11.2.3.]"},
]
out["9.8"] = [
    {"label": "Changes in study conduct"},
    DR("changes in study conduct not covered by amendments (e.g. site activation/closure — the Italian site listed in the protocol is absent from the SAP centre list)"),
    {"label": "Changes in planned analyses"},
    "The final SAP changed the definition of CAD EYE false positives because real-time alarm logs were not systematically documented. Lesions that were endoscopically detected, intended for histology (biopsied or resected) and histologically non-neoplastic were counted as potential false positives; obvious diminutive rectosigmoid hyperplastic lesions not sent for histology were excluded, and lesions with lost specimens or missing pathology were classified as non-evaluable. Results were reported as the proportion of colonoscopies with ≥1 false positive and the mean number per patient, by arm. The SAP also specified the PPS, a safety analysis set, diagnostic-accuracy and subgroup analyses not detailed in the protocol. No other endpoint definitions, models or sample-size assumptions were changed.",
    "The exploratory analyses restricted to the two largest and the seven smaller recruiting centres (Supplementary Tables 6a/6b) and by propofol use (Supplementary Table 11) were not specified in the SAP and are reported as post-hoc analyses.",
]
out["9.8.1"] = ["The study was conducted under protocol Version 6.0 dated 02 April 2025 (final version).",
                DR("amendment history: version numbers, dates, summary and rationale of changes, patients enrolled before each amendment")]

# ----------------------------------------------------------------- RESULTS
out["10.1"] = [
    "A total of 733 patients were included in the full analysis set: 369 in the HD-WLE arm and 364 in the HD-WLE + CAD EYE arm [Supplementary Table 2]. Of 1396 lesions documented, 1367 had an evaluable histological reference standard [Supplementary Table 12].",
    T("Table IV Disposition of patients", [["", f"{ARM1}", f"{ARM2}", "Total"],
        ["Screened", "[DR]", "[DR]", "[DR]"], ["Randomised", "[DR]", "[DR]", "[DR] (planned 764)"],
        ["Underwent study colonoscopy (safety set)", "[DR]", "[DR]", "[DR]"],
        ["Excluded post-randomisation (insufficient bowel preparation / incomplete colonoscopy)", "[DR]", "[DR]", "[DR]"],
        ["Full analysis set", "369", "364", "733"], ["Completed follow-up call", "[DR]", "[DR]", "[DR]"],
        ["Withdrawn (by reason)", "[DR]", "[DR]", "[DR]"]], "Supplementary Table 2 (FAS row); others DATA REQUIRED",
      "[DR] = DATA REQUIRED from disposition/CONSORT TLF. Source Data: FAS counts from Supplementary Table 2, overall row."),
    DR("Disposition TLF / CONSORT flow: screened, screen failures, randomised, colonoscopy performed, excluded for insufficient bowel preparation or incomplete colonoscopy, completed follow-up, withdrawn by reason, by arm"),
]
out["10.2"] = [DR("protocol deviation summary by category (missed evaluations, incorrect timing, non-adherence affecting rights/safety) and arm/site; PPS exclusions")]
out["11.1"] = [
    "Analysis sets were defined in Section 9.7.1. The FAS comprised 733 patients (HD-WLE 369; HD-WLE + CAD EYE 364) [Supplementary Table 2]. Four FAS patients had missing or non-evaluable sedation data and were excluded from the propofol analysis only [Supplementary Table 11].",
    DR("number randomised, safety analysis set and PPS by arm with reasons for exclusion"),
]
out["11.2"] = [
    "A complete baseline characteristics table per SAP Section 4 was not included in the source TLFs. The arms were balanced for pathogenic variant and centre, as expected from minimisation (Table 11-1, derived from the denominators of Supplementary Tables 7 and 2).",
    T("Table 11-1 Pathogenic variant and centre by arm (FAS)", [["Characteristic", f"{ARM1} (N=369) n (%)", f"{ARM2} (N=364) n (%)", "Total (N=733) n (%)"],
        ["Pathogenic variant", "", "", ""], ["  MLH1", "96 (26.0)", "98 (26.9)", "194 (26.5)"], ["  MSH2/EPCAM", "128 (34.7)", "123 (33.8)", "251 (34.2)"],
        ["  MSH6", "97 (26.3)", "98 (26.9)", "195 (26.6)"], ["  PMS2", "48 (13.0)", "45 (12.4)", "93 (12.7)"],
        ["Centre", "", "", ""], ["  A", "192 (52.0)", "186 (51.1)", "378 (51.6)"], ["  G", "122 (33.1)", "123 (33.8)", "245 (33.4)"],
        ["  H", "23 (6.2)", "26 (7.1)", "49 (6.7)"], ["  B, C, D, E, F, I (combined)", "32 (8.7)", "29 (8.0)", "61 (8.3)"]],
      "Supplementary Tables 7 and 2 (derived: denominators by stratum)", "Percentages derived from TLF denominators (rule G6, tagged 'derived' in trace)."),
    "Patients with colorectal cancer detected at the study colonoscopy (n = 12) had a median age of 55 years; 5 (41.7%) were female and 5 (41.7%) had previous CRC [Supplementary Table 9].",
    "The 37 participating endoscopists all routinely performed LS surveillance and were trained in optical diagnosis and chromoendoscopy; 26 (70.3%) had performed >50 CADe procedures before the study. Their median caecal intubation rate was 96% (IQR 95–98) and median historical ADR in average-risk screening 55% (IQR 35–65) [Supplementary Table 1].",
    DR("baseline table per SAP §4 by arm: age, sex, age at LS diagnosis, number of prior surveillance colonoscopies, previous CRC/surgery, last colonoscopy findings and interval, extracolonic cancers, symptoms, IBD"),
]
out["11.3"] = ["Not applicable: CAD EYE was operated by the investigator during a single procedure (protocol Section 8.3). Procedure characteristics by arm are summarised in Section 12.1."]
out["11.4"] = ["Each patient underwent one study colonoscopy and a follow-up call within 30 days.", DR("actual study period (FPFV–LPLV) and time from colonoscopy to follow-up call by arm")]
out["11.5.1"] = [
    {"label": "Primary endpoint: adenoma detection rate"},
    "In the FAS, at least one adenoma was detected in 114 of 369 patients (30.9%; 95% CI 26.4–35.8) in the HD-WLE arm and 123 of 364 patients (33.8%; 95% CI 29.1–38.8) in the HD-WLE + CAD EYE arm; overall ADR was 32.3% (237/733) [Supplementary Table 2]. These are crude rates.",
    DR("confirmatory primary analysis — adjusted logistic regression: OR (HD-WLE vs HD-WLE + CAD EYE) with 95% CI and p-value, and ORs of all covariates (SAP §5.1)"),
    {"label": "Secondary endpoints"},
    T("Table 11-2 Detection rates by arm (FAS)", [["Endpoint", f"{ARM1} n/N (%) [95% CI]", f"{ARM2} n/N (%) [95% CI]", "Source"],
        ["Adenoma detection rate (primary, crude)", "114/369 (30.9) [26.4–35.8]", "123/364 (33.8) [29.1–38.8]", "Supp. T2"],
        ["Advanced adenoma detection rate", "34/369 (9.2) [6.6–12.7]", "37/364 (10.2) [7.5–13.7]", "Supp. T7"],
        ["Sessile serrated lesion detection rate", "40/369 (10.8) [8.0–14.3]", "35/364 (9.6) [6.9–13.0]", "Supp. T3"],
        ["Advanced SSL detection rate", "10/369 (2.7) [1.5–4.9]", "8/364 (2.2) [1.1–4.3]", "Supp. T8"],
        ["Patients with colorectal cancer", "7/369", "5/364", "Supp. T9"]], "Supplementary Tables 2, 3, 7, 8, 9"),
    "Colorectal cancer was detected in 12 patients (HD-WLE 7, HD-WLE + CAD EYE 5). Of those with stage information, early-stage (Tis–T1) tumours were found in 1/7 vs 4/5 patients and advanced (T3–T4) tumours in 3/7 vs 0/5; one patient in the CAD EYE arm had metastatic disease [Supplementary Table 9].",
    T("Table 11-3 Histological classification of evaluable detected lesions", [["Histology / reference standard", f"{ARM1} n/N (%)", f"{ARM2} n/N (%)", "Total n/N (%)"],
        ["Obvious rectosigmoid hyperplastic lesion", "178/685 (26.0)", "190/682 (27.9)", "368/1367 (26.9)"], ["Normal mucosa", "94/685 (13.7)", "106/682 (15.5)", "200/1367 (14.6)"],
        ["Other, e.g. inflammation", "25/685 (3.6)", "31/682 (4.5)", "56/1367 (4.1)"], ["Hyperplastic polyp", "130/685 (19.0)", "112/682 (16.4)", "242/1367 (17.7)"],
        ["Sessile serrated lesion", "48/685 (7.0)", "44/682 (6.5)", "92/1367 (6.7)"], ["Tubular, tubulovillous or villous adenoma", "203/685 (29.6)", "194/682 (28.4)", "397/1367 (29.0)"],
        ["Colorectal cancer", "7/685 (1.0)", "5/682 (0.7)", "12/1367 (0.9)"], ["Total evaluable lesions", "685", "682", "1367"]], "Supplementary Table 12",
      "Of 1396 documented lesions, 29 were not retrieved or otherwise not evaluable and were excluded."),
    "Procedure times were similar between arms: mean (SD) withdrawal time 14.8 (4.8) vs 15.3 (5.1) min, procedure time 26.5 (12.2) vs 26.5 (9.9) min and caecal intubation time 7.4 (5.3) vs 7.1 (4.4) min for HD-WLE and HD-WLE + CAD EYE, respectively [Supplementary Table 10].",
    DR("lesion counts per colonoscopy, size and Paris morphology, proximal adenoma and proximal serrated polyp detection rates, regression estimates for secondary endpoints (SAP §5.2.1, §5.2.4)"),
    DR("CAD EYE differentiation 2×2 tables: sensitivity, specificity, PPV, NPV (primary and SSL/TSA-as-neoplastic classifications), endoscopist optical diagnosis comparison, non-classifiable lesions (SAP §5.2.3)"),
    DR("false positives: proportion of colonoscopies with ≥1 potential false positive and mean per patient, by arm (SAP §5.2.3)"),
    {"label": "Subgroup analyses (exploratory)"},
    "By pathogenic variant, ADR with HD-WLE vs HD-WLE + CAD EYE was 31.3% vs 36.7% (MLH1), 29.7% vs 35.0% (MSH2/EPCAM), 36.1% vs 32.7% (MSH6) and 22.9% vs 26.7% (PMS2) [Supplementary Table 7]; SSL detection rates are given in Supplementary Table 8. ADR by centre ranged widely because of small numbers outside centres A and G (centre A 35.9% vs 38.2%; centre G 27.0% vs 32.5%) [Supplementary Table 2]; results by endoscopist are presented in Supplementary Tables 4 and 5. ADR was 32.2% vs 34.8% in patients with and 26.9% vs 32.4% in patients without propofol sedation [Supplementary Table 11].",
    DR("subgroups by previous colonoscopy result, interval since previous colonoscopy and previous CAD EYE experience (SAP §6)"),
]
out["11.5.2"] = [
    "The primary model adjusted for all minimisation factors (Section 9.7.1). Because two centres contributed 85% of the FAS, post-hoc sensitivity analyses were performed by centre size [Supplementary Tables 6a, 6b]:",
    T("Table 11-4 Exploratory sensitivity analyses by centre size", [["Population / outcome", ARM1, ARM2, "Effect estimate (95% CI)", "p"],
        ["Centres A and G: ADR, n/N (%)", "102/314 (32.5)", "111/309 (35.9)", "OR 1.16 (0.83–1.63)", "0.383"],
        ["Centres A and G: adenoma count, mean (SD)", "0.6 (1.1)", "0.6 (1.0)", "RR 1.04 (0.80–1.35)", "0.788"],
        ["Centres A and G: SSL-DR, n/N (%)", "37/314 (11.8)", "32/309 (10.4)", "OR 0.89 (0.53–1.48)", "0.644"],
        ["Centres A and G: SSL count, mean (SD)", "0.1 (0.4)", "0.1 (0.4)", "RR 0.90 (0.56–1.43)", "0.645"],
        ["Seven smaller centres: ADR, n/N (%)", "12/55 (21.8)", "12/55 (21.8)", "OR 0.96 (0.38–2.43)", "0.925"]],
      "Supplementary Tables 6a, 6b", "Effect estimates adjusted for previous CRC, pathogenic variant, sex and interval since last colonoscopy. SSL-DR was not analysed in the smaller centres because of very low numbers."),
    "No adjustment for multiplicity was applied to secondary or subgroup analyses, which are exploratory.",
]
out["11.5.2.1"] = [
    "Per protocol and SAP, patients excluded after randomisation for insufficient bowel preparation or incomplete colonoscopy were not analysed, and missing values were described but not imputed (Section 9.7.1). Of 1396 documented lesions, 29 (2.1%) were not retrieved or not evaluable for histopathology and were excluded from lesion-level diagnostic analyses [Supplementary Table 12]. Sedation data were missing or non-evaluable for 4 FAS patients [Supplementary Table 11].",
    DR("number of randomised patients excluded for insufficient bowel preparation / incomplete colonoscopy by arm; missing primary-endpoint data; lesions without CAD EYE output"),
]
out["11.5.3"] = ["Individual efficacy response data are presented in by-patient listings in Appendix 16.2.6.", DR("listing identifiers")]
out["11.5.4"] = ["Not applicable. The study compared the presence versus absence of a device without different exposure levels."]
out["11.5.5"] = ["By-patient displays of lesion findings are provided in Appendix 16.2.6.", DR("listing identifiers")]
out["11.5.6"] = [PEND("efficacy conclusions are generated only after the confirmatory adjusted primary result (Section 11.5.1) is available (rule: SYNTHESIS from complete RESULTS)")]
out["12.1"] = [
    "Each patient in the FAS underwent one study colonoscopy: 369 with HD-WLE and 364 with HD-WLE + CAD EYE [Supplementary Table 10].",
    T("Table 12-1 Procedure characteristics by arm", [["Parameter", f"{ARM1} (n=369)", f"{ARM2} (n=364)"],
        ["Any sedation, n (%)", "368 (99.7)", "361 (99.2)"], ["  Propofol, n (%)", "264 (71.7)", "253 (70.1)"], ["  Midazolam and/or fentanyl, n (%)", "102 (27.7)", "109 (30.2)"],
        ["Butylscopolamine (Buscopan), n (%)", "47 (12.7)", "48 (13.2)"], ["Procedure time, min, mean (SD)", "26.5 (12.2)", "26.5 (9.9)"],
        ["Examination time, min, mean (SD)", "19.1 (10.6)", "19.4 (8.4)"], ["Caecal intubation time, min, mean (SD)", "7.4 (5.3)", "7.1 (4.4)"],
        ["Withdrawal time, min, mean (SD)", "14.8 (4.8)", "15.3 (5.1)"], ["Intervention time, min, mean (SD)", "4.3 (8.5)", "4.1 (6.4)"]],
      "Supplementary Table 10", "Withdrawal time excludes cleaning, lesion assessment, biopsy, polypectomy and other therapeutic interventions."),
    DR("safety analysis set N by arm (all randomised patients with a study colonoscopy, including those excluded from FAS)"),
]
out["12.2"] = ["Adverse events were collected and graded as described in Section 9.5.1."]
out["12.2.1"] = [DR("AE overview by arm: patients with ≥1 AE, SAE, procedure-related AE, ADE/SADE, AE leading to withdrawal, deaths (SAP §7)")]
out["12.2.2"] = [DR("AEs by type (perforation, bleeding, post-polypectomy syndrome, sedation-related, other), AGREE grade I–V and outcome, by arm")]
out["12.2.3"] = [DR("procedure-related and device-related events (ADE/SADE, ISO 14155) by arm")]
out["12.2.4"] = ["Adverse events by patient are listed in Appendix 16.2.7.", DR("listing identifier")]
out["12.3"] = [DR("SAEs and SADEs by arm with narratives; other significant AEs (perforation, significant bleeding, post-polypectomy syndrome)")]
out["12.4"] = [DR("deaths by arm with cause and relationship — state 'no deaths' only if the AE overview TLF reports zero")]
out["12.5"] = ["No clinical laboratory evaluations were planned or performed (protocol Schedule of Activities)."]
out["12.5.1"] = ["Not applicable."]
out["12.6"] = [
    "Vital signs, physical examination and ECG were not study assessments. Patient comfort (Modified Gloucester Comfort Scale) was comparable between arms: no discomfort was reported by 295 (79.9%) HD-WLE and 300 (82.4%) HD-WLE + CAD EYE patients; significant discomfort (score 4) occurred in 3 (0.8%) and 2 (0.5%), respectively, and no patient reported extreme discomfort [Supplementary Table 10].",
]
out["12.7"] = [PEND("safety conclusions require the AE/SAE/ADE tables (Sections 12.2–12.4)")]
out["13"] = [PEND("discussion and overall conclusions are generated after Sections 11.5.6 and 12.7 are complete")]
NUM = [("Table 14.1.1", "Supplementary table 1"), ("Table 14.1.2", "Supplementary table 9"),
       ("Table 14.2.1", "Supplementary table 2"), ("Table 14.2.2", "Supplementary table 3"), ("Table 14.2.3", "Supplementary table 4"),
       ("Table 14.2.4", "Supplementary table 5"), ("Table 14.2.5", "Supplementary table 6a"), ("Table 14.2.6", "Supplementary table 6b"),
       ("Table 14.2.7", "Supplementary table 7"), ("Table 14.2.8", "Supplementary table 8"), ("Table 14.2.9", "Supplementary table 11"),
       ("Table 14.2.10", "Supplementary table 12"), ("Table 14.3.1", "Supplementary table 10"), ("Listing 14.4.1", "Investigator list")]
CITED = {"Supplementary table 1": "9.1.2, 11.2", "Supplementary table 9": "11.2, 11.5.1", "Supplementary table 2": "Synopsis, 10.1, 11.1, 11.2, 11.5.1",
         "Supplementary table 3": "11.5.1", "Supplementary table 4": "11.5.1", "Supplementary table 5": "11.5.1", "Supplementary table 6a": "9.8, 11.5.2",
         "Supplementary table 6b": "9.8, 11.5.2", "Supplementary table 7": "Synopsis, 11.2, 11.5.1", "Supplementary table 8": "11.5.1",
         "Supplementary table 11": "9.8, 11.1, 11.5.1, 11.5.2.1", "Supplementary table 12": "10.1, 11.5.1, 11.5.2.1", "Supplementary table 10": "11.5.1, 12.1, 12.6",
         "Investigator list": "6, Appendix 16.1.5"}
_st = json.load(open(pathlib.Path(__file__).with_name("tlf_structured.json")))
CAT = {"Supplementary table 1": "SITE_INVESTIGATOR_CHARACTERISTICS", "Supplementary table 9": "DEMOGRAPHICS_BASELINE", "Supplementary table 10": "EXPOSURE_COMPLIANCE",
       "Supplementary table 12": "EFFICACY_SECONDARY", "Supplementary table 6a": "EFFICACY_SENSITIVITY", "Supplementary table 6b": "EFFICACY_SENSITIVITY",
       "Investigator list": "INVESTIGATOR_LIST"}
out["14"] = [T("Table 14.0 Index of TLF displays reproduced in Section 14", [["Number", "Source TLF", "Title", "Category (auto-classified)", "Cited in CSR section(s)"]] +
               [[n, t, _st[t]["title"], CAT.get(t, "EFFICACY_SUBGROUP"), CITED[t]] for n, t in NUM], "TLF package; rulebook TLF taxonomy",
               "No figures were present in the supplied TLF package.")]
for grp, label in [("14.1", "14.1 Demographic, baseline and administrative data"), ("14.2", "14.2 Efficacy data"), ("14.3", "14.3 Safety and exposure data"), ("14.4", "14.4 Listings")]:
    out["14"].append({"label": label})
    for n, t in NUM:
        if n.split()[1].startswith(grp + "."):
            out["14"].append({"tlf": t, "number": n, "summary": SUMM[n]})
out["14"].append({"label": "Figures"})
out["14"].append("The supplied TLF package contained no figures; Figure I (Section 9.1.1) is the only figure in this report.")
out["14"].append({"placeholder": "[DATA REQUIRED — main TLF package: disposition, baseline characteristics, adjusted primary analysis, secondary-endpoint models, diagnostic-accuracy 2×2 tables, false positives, AE/SAE/ADE tables and listings]"})
out["15"] = ["References are numbered as in the protocol reference list (protocol Section 19, references 1–39) and SAP Section 8; the full list is reproduced from those sources.",
             "Hüneburg R, van Bokhorst QNE, Pellisé M, et al. Artificial intelligence-assisted detection and optical differentiation of colorectal lesions in Lynch syndrome surveillance (CADLY2): a multicentre, open-label, randomised controlled superiority trial. Lancet Gastroenterol Hepatol 2026. doi:10.1016/S2468-1253(26)00163-9.",
             {"placeholder": "[AUTO — renumber references in citation order after medical review]"}]

pathlib.Path(__file__).with_name("llm_outputs.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
print("sections:", len([k for k in out if not k.startswith("_")]))
