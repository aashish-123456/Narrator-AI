"""ICH E3 per-section content guidance — the authoritative anchor for CSR RAG retrieval.

Problem it solves: retrieving source content against a 2-3 word CSR heading title
("Determination of Sample Size", "Treatment Compliance") is imprecise and pulls the
wrong protocol region. ICH E3 "Structure and Content of Clinical Study Reports"
(July 1996) describes, for EACH section, exactly what content belongs there. This
module encodes that guidance so the pipeline can:

  * build a RICH retrieval query per heading (``intent`` — what the section is about),
  * expand ``concepts`` (lexical keywords that the right source text contains),
  * ``exclude`` concepts that signal content belonging to a DIFFERENT section,
  * know the primary ``source`` role (PROTOCOL planned / SAP methods / TLF results).

Keys are the tool's template heading numbers (csr_content_contracts.CSR_HEADINGS).
Nothing here is study-specific; it is the generic ICH E3 contract.
"""
from __future__ import annotations

# number -> {title, intent, concepts[], exclude[], source}
ICH_E3: dict[str, dict] = {
    "2": {
        "title": "Synopsis",
        "intent": "A brief standalone summary of the whole study: objectives, methodology, "
                  "number of patients, diagnosis and inclusion, test product/dose, duration, "
                  "criteria for evaluation, statistical methods, and summarized efficacy/safety results.",
        "concepts": ["synopsis", "summary", "objectives", "methodology", "number of patients",
                     "statistical methods", "results", "conclusion"],
        "exclude": [], "source": "PROTOCOL",
    },
    "5": {
        "title": "Ethics and Regulatory Approval",
        "intent": "Confirmation that an Independent Ethics Committee or Institutional Review Board "
                  "reviewed the study; that the study was conducted per the Declaration of Helsinki "
                  "and GCP; and how and when informed consent was obtained from patients.",
        "concepts": ["ethics committee", "institutional review board", "irb", "iec", "declaration of helsinki",
                     "good clinical practice", "informed consent", "ethical conduct", "patient information"],
        "exclude": ["adverse event", "endpoint", "sample size", "randomisation", "abbreviation"],
        "source": "PROTOCOL",
    },
    "6": {
        "title": "Investigators and Study Administrative Structure",
        "intent": "The administrative structure of the study — principal/coordinating investigator, "
                  "steering/monitoring/evaluation committees, sponsor, statistician, central laboratory, "
                  "CRO, data monitoring committee — described briefly.",
        "concepts": ["principal investigator", "coordinating investigator", "steering committee",
                     "monitoring committee", "data monitoring", "sponsor", "statistician", "central laboratory",
                     "contract research organization", "cro", "administrative structure"],
        "exclude": ["adverse event", "endpoint", "inclusion criteria"], "source": "PROTOCOL",
    },
    "7": {
        "title": "Introduction",
        "intent": "A brief (about one page) statement placing the study in the context of the development "
                  "of the test product: the background, rationale and aims, target population, treatment, "
                  "duration and primary endpoint — at a high level. NOT the full objectives or endpoint lists.",
        "concepts": ["background", "rationale", "context", "development", "aims", "target population",
                     "disease", "unmet need", "previous studies", "introduction"],
        "exclude": ["inclusion criteria", "exclusion criteria", "statistical analysis", "randomisation scheme",
                    "schedule of assessments", "secondary endpoint", "sample size calculation"],
        "source": "PROTOCOL",
    },
    "8": {
        "title": "Study Objectives",
        "intent": "A statement of the overall purpose(s) of the study: the primary objective and the "
                  "secondary objectives.",
        "concepts": ["objective", "primary objective", "secondary objective", "purpose", "aim", "to compare",
                     "to evaluate", "to assess"],
        "exclude": ["inclusion criteria", "adverse event", "data management"], "source": "PROTOCOL",
    },
    "9.1": {
        "title": "Overall Study Design and Plan",
        "intent": "A brief clear description of the overall study design and configuration: parallel/cross-over, "
                  "randomised, blinded/open, controlled, number of arms, number of patients, control type, "
                  "method of assignment, and the sequence and duration of study periods.",
        "concepts": ["study design", "parallel", "cross-over", "randomised", "controlled", "open-label",
                     "double-blind", "two-arm", "multicenter", "prospective", "configuration", "trial design"],
        "exclude": ["adverse event", "sample size calculation", "statistical model"], "source": "PROTOCOL",
    },
    "9.1.1": {
        "title": "Study Timing",
        "intent": "The sequence and duration of all study periods — screening, run-in, treatment, "
                  "follow-up — and when randomisation occurred; the overall study duration and timeline.",
        "concepts": ["duration", "study period", "screening", "run-in", "treatment period", "follow-up",
                     "weeks", "months", "timeline", "visit schedule", "timing"],
        "exclude": ["adverse event", "endpoint", "inclusion criteria"], "source": "PROTOCOL",
    },
    "9.1.2": {
        "title": "Study Location",
        "intent": "The participating study centres / sites and countries where the study was conducted, "
                  "and the principal investigator per centre.",
        "concepts": ["centre", "center", "site", "country", "location", "participating", "institution",
                     "hospital", "multicenter"],
        "exclude": ["adverse event", "endpoint", "statistical"], "source": "PROTOCOL",
    },
    "9.2": {
        "title": "Discussion of Study Design",
        "intent": "Discussion of the specific control chosen and the study design: why this control and design, "
                  "known problems of the design, equivalence/non-inferiority considerations, choice of doses, "
                  "and how bias was guarded against.",
        "concepts": ["choice of control", "study design", "rationale for design", "control group", "placebo",
                     "active control", "equivalence", "non-inferiority", "bias", "design justification"],
        "exclude": ["adverse event", "sample size"], "source": "PROTOCOL",
    },
    "9.3.1": {
        "title": "Inclusion Criteria",
        "intent": "The patient population and the selection/inclusion criteria used to enter patients into "
                  "the study — diagnostic criteria, disease severity, age/sex, and screening criteria.",
        "concepts": ["inclusion criteria", "eligibility", "patients included", "diagnostic criteria",
                     "aged", "written informed consent", "diagnosis of"],
        "exclude": ["exclusion", "adverse event", "statistical"], "source": "PROTOCOL",
    },
    "9.3.2": {
        "title": "Exclusion Criteria",
        "intent": "The criteria for exclusion at entry into the study and their rationale (safety, "
                  "administrative, or lack of suitability).",
        "concepts": ["exclusion criteria", "excluded", "contraindication", "not eligible",
                     "pregnancy", "prior", "unable to"],
        "exclude": ["inclusion criteria", "adverse event"], "source": "PROTOCOL",
    },
    "9.3.3": {
        "title": "Withdrawal of Patients From Therapy or Assessment",
        "intent": "The predetermined reasons for removing patients from therapy or assessment, and any "
                  "planned follow-up observations in withdrawn patients.",
        "concepts": ["withdrawal", "discontinuation", "removal from study", "withdraw", "discontinue",
                     "lost to follow-up", "reasons for withdrawal"],
        "exclude": ["inclusion criteria", "adverse event incidence"], "source": "PROTOCOL",
    },
    "9.4.1": {
        "title": "Treatments Administered",
        "intent": "The precise treatments or diagnostic agents administered in each arm and period, "
                  "including route, mode of administration, dose and dosage schedule.",
        "concepts": ["treatment administered", "arm", "dose", "route of administration", "regimen",
                     "intervention", "received", "study treatment"],
        "exclude": ["adverse event", "inclusion criteria", "statistical"], "source": "PROTOCOL",
    },
    "9.4.2": {
        "title": "Description of Investigational Products",
        "intent": "A brief description of the test product(s)/investigational product(s): formulation, "
                  "strength, batch number, manufacturer, and source of comparator/placebo.",
        "concepts": ["investigational product", "test product", "formulation", "strength", "batch",
                     "manufacturer", "device", "comparator", "placebo"],
        "exclude": ["adverse event", "endpoint"], "source": "PROTOCOL",
    },
    "9.4.3": {
        "title": "Method of Assigning Patients to Treatment Groups",
        "intent": "The methods used to assign patients to treatment groups — randomisation, stratification, "
                  "blocking, allocation ratio and how it was executed.",
        "concepts": ["randomisation", "randomization", "assignment", "stratified", "allocation", "block",
                     "1:1 ratio", "randomised to"],
        "exclude": ["adverse event", "endpoint"], "source": "PROTOCOL",
    },
    "9.4.4": {
        "title": "Selection of Doses in the Study",
        "intent": "The doses or dose ranges used for all treatments and the basis for choosing them "
                  "(prior human experience, animal data). For a device study, no drug dose is selected.",
        "concepts": ["dose selection", "dose range", "basis for dose", "doses used", "dose rationale"],
        "exclude": ["adverse event", "inclusion criteria"], "source": "PROTOCOL",
    },
    "9.4.5": {
        "title": "Selection and Timing of Dose for Individual Patients",
        "intent": "Procedures for selecting each patient's dose and the timing of dosing (time of day, "
                  "interval, relation to meals); titration procedures if any.",
        "concepts": ["timing of dose", "titration", "dose for each patient", "dosing schedule",
                     "time of administration"],
        "exclude": ["adverse event", "endpoint"], "source": "PROTOCOL",
    },
    "9.4.6": {
        "title": "Blinding",
        "intent": "The specific procedures used to carry out blinding/masking, circumstances for "
                  "unblinding, and whether the study was open-label.",
        "concepts": ["blinding", "masking", "double-blind", "single-blind", "open-label", "unblinding",
                     "blind was broken", "sealed code"],
        "exclude": ["adverse event", "inclusion criteria"], "source": "PROTOCOL",
    },
    "9.4.7": {
        "title": "Prior and Concomitant Therapy",
        "intent": "Which drugs or procedures were allowed before and during the study, how their use was "
                  "recorded, and rules for permitted or prohibited concomitant therapy.",
        "concepts": ["concomitant therapy", "prior therapy", "concomitant medication", "permitted",
                     "prohibited", "previous treatment", "comedication"],
        "exclude": ["adverse event incidence", "endpoint"], "source": "PROTOCOL",
    },
    "9.4.8": {
        "title": "Treatment Compliance",
        "intent": "The measures taken to ensure and document treatment compliance — e.g., drug "
                  "accountability, diary cards, drug-level measurements in body fluids, or medication "
                  "event monitoring. For a device/procedure study, how adherence to the procedure was ensured.",
        "concepts": ["compliance", "adherence", "drug accountability", "diary card", "medication event",
                     "drug level", "accountability"],
        "exclude": ["adverse event", "endpoint", "inclusion criteria"], "source": "PROTOCOL",
    },
    "9.5.1": {
        "title": "Efficacy and Safety Measurements Assessed",
        "intent": "The specific efficacy and safety variables assessed, laboratory tests conducted, their "
                  "schedule (flow chart / schedule of assessments), the methods for measuring them, and the "
                  "persons responsible. How adverse-event data were obtained.",
        "concepts": ["efficacy variable", "safety variable", "measurement", "assessment", "laboratory test",
                     "schedule of assessments", "flow chart", "visit", "endpoint assessed"],
        "exclude": ["inclusion criteria", "randomisation"], "source": "PROTOCOL",
    },
    "9.5.2": {
        "title": "Appropriateness of Measurements",
        "intent": "Justification of any non-standard efficacy or safety assessment, or of a surrogate "
                  "endpoint, with respect to reliability, accuracy and relevance.",
        "concepts": ["appropriateness", "surrogate endpoint", "validated", "reliability", "standard measure",
                     "justification of measurement"],
        "exclude": ["adverse event", "inclusion criteria"], "source": "PROTOCOL",
    },
    "9.5.3": {
        "title": "Efficacy and Safety Variables",
        "intent": "The primary (and secondary) efficacy variable(s)/endpoint(s) used to determine efficacy, "
                  "with how they are defined and why they were chosen.",
        "concepts": ["primary endpoint", "primary efficacy variable", "secondary endpoint", "endpoint",
                     "outcome measure", "defined as", "efficacy variable"],
        "exclude": ["inclusion criteria", "randomisation scheme"], "source": "PROTOCOL",
    },
    "9.6": {
        "title": "Data Quality Assurance",
        "intent": "The quality assurance and quality control systems used to assure data quality — "
                  "monitoring, data verification, training, central laboratory, data audits, CRF handling.",
        "concepts": ["quality assurance", "quality control", "data management", "monitoring", "data verification",
                     "audit", "crf", "source data", "data validation"],
        "exclude": ["adverse event", "endpoint", "inclusion criteria"], "source": "PROTOCOL",
    },
    "9.7.1": {
        "title": "Statistical and Analytical Plans",
        "intent": "The statistical analyses PLANNED in the protocol/SAP: which analyses, comparisons and "
                  "tests were planned, the primary analysis model, analysis populations (ITT/FAS, per-protocol, "
                  "safety), handling of covariates, subgroups, and interim analyses.",
        "concepts": ["statistical analysis", "analysis population", "intention-to-treat", "per-protocol",
                     "full analysis set", "safety analysis set", "primary analysis", "regression", "model",
                     "covariate", "interim analysis", "significance level", "statistical methods"],
        "exclude": ["adverse event definition", "inclusion criteria", "sample size calculation"],
        "source": "SAP",
    },
    "9.7.2": {
        "title": "Determination of Sample Size",
        "intent": "The planned sample size and the basis for it: the statistical assumptions, the effect "
                  "size / difference to detect, power, significance level, and the sample-size calculation method.",
        "concepts": ["sample size", "power", "effect size", "difference to detect", "alpha", "significance level",
                     "number of patients required", "sample size calculation", "assumptions"],
        "exclude": ["adverse event", "serious adverse", "inclusion criteria", "randomisation scheme",
                    "investigator", "ethics"], "source": "SAP",
    },
    "9.8": {
        "title": "Protocol Amendments",
        "intent": "Changes in the conduct of the study or planned analyses instituted after the start — "
                  "protocol amendments, their timing, reasons, and implications.",
        "concepts": ["amendment", "protocol amendment", "change in conduct", "change in analysis",
                     "modification", "revised", "deviation from protocol plan"],
        "exclude": ["adverse event definition", "serious adverse", "inclusion criteria", "ethics committee"],
        "source": "PROTOCOL",
    },
    "10.1": {
        "title": "Disposition of Patients",
        "intent": "A clear accounting of all patients: numbers screened, randomised/enrolled, completing and "
                  "discontinuing each phase, with reasons for discontinuation by treatment arm (a flow chart).",
        "concepts": ["disposition", "screened", "randomised", "enrolled", "completed", "discontinued",
                     "withdrawn", "patient flow", "analysed", "number of patients"],
        "exclude": ["adverse event incidence", "inclusion criteria"], "source": "TLF",
    },
    "10.2": {
        "title": "Protocol Deviations",
        "intent": "Important protocol deviations summarised by category and centre — entry-criteria violations, "
                  "withdrawal-criteria not applied, wrong treatment/dose, excluded concomitant treatment.",
        "concepts": ["protocol deviation", "protocol violation", "deviation", "did not satisfy", "wrong treatment",
                     "major deviation", "important deviation"],
        "exclude": ["adverse event incidence", "endpoint result"], "source": "TLF",
    },
    "11.1": {
        "title": "Data Sets Analysed",
        "intent": "Exactly which patients were included in each analysis set (ITT/full analysis set, "
                  "per-protocol set, safety set), precisely defined, and patients excluded with reasons.",
        "concepts": ["analysis set", "full analysis set", "intention-to-treat", "per-protocol set", "safety set",
                     "data sets analysed", "population", "excluded from analysis"],
        "exclude": ["adverse event incidence", "inclusion criteria"], "source": "SAP",
    },
    "11.2": {
        "title": "Demographic and Other Baseline Characteristics",
        "intent": "Group data for critical demographic and baseline characteristics (age, sex, race, disease "
                  "factors, baseline values), and comparability of treatment arms.",
        "concepts": ["demographic", "baseline characteristics", "age", "sex", "gender", "race", "baseline",
                     "median age", "comparability", "disease history"],
        "exclude": ["adverse event", "serious adverse", "efficacy endpoint result"], "source": "TLF",
    },
    "11.3": {
        "title": "Measurements of Treatment Compliance",
        "intent": "Summary and analysis of individual-patient compliance with the treatment regimen, by "
                  "treatment group and time interval (and drug concentrations if measured).",
        "concepts": ["treatment compliance", "compliance", "adherence", "drug concentration",
                     "compliance by group"],
        "exclude": ["adverse event", "efficacy endpoint", "demographic"], "source": "TLF",
    },
    "11.4": {
        "title": "Study Duration",
        "intent": "The actual duration of treatment/exposure and follow-up for the analysed patients.",
        "concepts": ["study duration", "duration of treatment", "duration of follow-up", "time on study",
                     "exposure duration"],
        "exclude": ["adverse event", "inclusion criteria"], "source": "TLF",
    },
    "11.5": {
        "title": "Efficacy Results",
        "intent": "The analysis of efficacy — treatment groups compared for all primary and secondary "
                  "efficacy endpoints: point estimate of the treatment difference, confidence interval, "
                  "and hypothesis-test results (p-values, odds/hazard ratios).",
        "concepts": ["efficacy result", "primary endpoint result", "treatment effect", "odds ratio",
                     "hazard ratio", "confidence interval", "p value", "point estimate", "response rate",
                     "detection rate", "analysis of efficacy"],
        "exclude": ["adverse event incidence", "serious adverse", "laboratory abnormality"], "source": "TLF",
    },
    "11.5.1": {
        "title": "Analysis of Efficacy",
        "intent": "Treatment-group comparison for the primary and secondary efficacy endpoints with effect "
                  "sizes, confidence intervals and hypothesis tests.",
        "concepts": ["analysis of efficacy", "primary endpoint", "treatment comparison", "odds ratio",
                     "hazard ratio", "confidence interval", "p value", "effect estimate"],
        "exclude": ["adverse event", "serious adverse"], "source": "TLF",
    },
    "11.5.2.1": {
        "title": "Handling of Dropouts or Missing Data",
        "intent": "How dropouts and missing data were handled in the efficacy analysis — imputation methods, "
                  "dropout rates, and sensitivity to missing data.",
        "concepts": ["missing data", "dropout", "imputation", "last observation carried forward", "lost to follow-up",
                     "handling of missing", "incomplete data"],
        "exclude": ["adverse event incidence", "demographic"], "source": "SAP",
    },
    "12.1": {
        "title": "Extent of Exposure",
        "intent": "The extent of exposure to the study treatment: number of patients exposed, the duration of "
                  "exposure, and the dose/number of procedures to which they were exposed, by arm.",
        "concepts": ["extent of exposure", "exposure", "number exposed", "duration of exposure", "cumulative dose",
                     "number of procedures", "patients exposed"],
        "exclude": ["serious adverse", "death", "efficacy endpoint", "inclusion criteria"], "source": "TLF",
    },
    "12.2": {
        "title": "Adverse Events",
        "intent": "The overall adverse-event experience: incidence of treatment-emergent adverse events by "
                  "system organ class and preferred term, by treatment arm, with rates.",
        "concepts": ["adverse event", "treatment-emergent", "teae", "incidence", "system organ class",
                     "preferred term", "adverse reaction", "ae by arm"],
        "exclude": ["serious adverse only", "death only", "efficacy endpoint", "demographic"], "source": "TLF",
    },
    "12.2.1": {
        "title": "Brief Summary of Adverse Events",
        "intent": "A brief narrative describing the overall adverse-event experience, supported by the "
                  "detailed AE tabulations; how AEs were collected and rated (intensity, causality).",
        "concepts": ["adverse event", "overall adverse event experience", "brief summary", "intensity",
                     "causality", "severity", "assessment of adverse"],
        "exclude": ["efficacy endpoint", "demographic", "sample size"], "source": "PROTOCOL",
    },
    "12.2.2": {
        "title": "Incidence of Adverse Events",
        "intent": "The incidence tables of adverse events by system organ class and preferred term, with "
                  "number and rate of patients per treatment arm.",
        "concepts": ["incidence", "adverse event", "system organ class", "preferred term", "n (%)",
                     "number of patients with", "rate of occurrence"],
        "exclude": ["serious adverse only", "death", "efficacy"], "source": "TLF",
    },
    "12.2.3": {
        "title": "Treatment Related Adverse Events",
        "intent": "Adverse events assessed as related to the study treatment/device, by system organ class "
                  "and preferred term and by treatment arm.",
        "concepts": ["treatment-related", "drug-related", "device-related", "related adverse event",
                     "causality related", "adverse device effect"],
        "exclude": ["death", "efficacy endpoint", "demographic"], "source": "TLF",
    },
    "12.2.4": {
        "title": "Listing of Adverse Events by Patients",
        "intent": "A by-patient listing of all adverse events (preferred and reported term) with severity, "
                  "seriousness, action taken, outcome and causality.",
        "concepts": ["listing of adverse events", "by patient", "adverse event listing", "patient identifier",
                     "reported term", "outcome"],
        "exclude": ["efficacy", "demographic"], "source": "TLF",
    },
    "12.3": {
        "title": "Serious Adverse Events",
        "intent": "Serious adverse events and other significant adverse events: the definition applied, the "
                  "SAEs observed (listings and narratives), and their relation to the study treatment.",
        "concepts": ["serious adverse event", "sae", "life-threatening", "hospitalization", "significant adverse",
                     "serious", "saes observed"],
        "exclude": ["general adverse event incidence", "death only", "efficacy"], "source": "TLF",
    },
    "12.4": {
        "title": "Deaths",
        "intent": "All deaths during the study and the post-treatment follow-up, listed by patient, with "
                  "cause and relation to the study treatment.",
        "concepts": ["death", "deaths", "mortality", "fatal", "cause of death", "died"],
        "exclude": ["efficacy endpoint", "non-fatal adverse event", "demographic"], "source": "TLF",
    },
    "12.5": {
        "title": "Clinical Laboratory Evaluation",
        "intent": "Evaluation of laboratory parameters: laboratory values over time, individual patient "
                  "changes (shift tables), and clinically significant abnormalities, by treatment arm.",
        "concepts": ["laboratory", "lab value", "haematology", "chemistry", "shift table", "abnormal value",
                     "clinically significant abnormality", "laboratory parameter"],
        "exclude": ["vital sign", "efficacy endpoint", "adverse event incidence"], "source": "TLF",
    },
    "12.6": {
        "title": "Vital Signs, Physical Findings and Other Observations Related to Safety",
        "intent": "Vital signs, physical findings and other safety observations analysed and presented like "
                  "laboratory variables, by treatment arm.",
        "concepts": ["vital sign", "blood pressure", "heart rate", "physical finding", "weight", "temperature",
                     "physical examination"],
        "exclude": ["laboratory", "efficacy endpoint", "adverse event incidence"], "source": "TLF",
    },
    "12.7": {
        "title": "Safety Conclusions",
        "intent": "An overall review of the safety evaluation: key safety findings, events leading to "
                  "withdrawal/dose change, serious events, deaths, and the implications for use.",
        "concepts": ["safety conclusion", "overall safety", "safety profile", "well tolerated", "safety summary",
                     "safety evaluation"],
        "exclude": ["efficacy endpoint", "inclusion criteria"], "source": "TLF",
    },
    "13": {
        "title": "Discussion and Overall Conclusions",
        "intent": "A brief discussion of the efficacy and safety results and the benefit-risk relationship, "
                  "referring to the results above — new/unexpected findings, clinical relevance; not a repeat "
                  "of results nor new results.",
        "concepts": ["discussion", "conclusion", "benefit-risk", "overall conclusion", "clinical relevance",
                     "interpretation", "in conclusion"],
        "exclude": ["inclusion criteria", "randomisation scheme"], "source": "TLF",
    },
    "14": {
        "title": "Tables, Figures and Graphs",
        "intent": "The demographic, efficacy and safety summary tables and figures referred to but not placed "
                  "in the text.",
        "concepts": ["table", "figure", "graph", "summary table"],
        "exclude": [], "source": "TLF",
    },
}


def guidance(number: str, title: str = "") -> dict:
    """Return the ICH E3 guidance for a heading number, else a title-only fallback."""
    g = ICH_E3.get(str(number or "").strip())
    if g:
        return g
    return {"title": title, "intent": title, "concepts": [], "exclude": [], "source": ""}


def retrieval_query(number: str, title: str = "") -> str:
    """The rich semantic retrieval query for a heading (ICH E3 intent, else the title)."""
    g = guidance(number, title)
    return (g.get("intent") or g.get("title") or title or "").strip()


def concepts_for(number: str, title: str = "") -> list[str]:
    """ICH E3 lexical concepts for a heading, merged with words from its title."""
    import re
    g = guidance(number, title)
    out = list(g.get("concepts") or [])
    for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", title or ""):
        wl = w.lower()
        if wl not in {"and", "the", "for", "study", "results", "section", "other", "with"} and wl not in out:
            out.append(wl)
    return out


def exclude_for(number: str, title: str = "") -> list[str]:
    return list(guidance(number, title).get("exclude") or [])


def primary_source(number: str, title: str = "") -> str:
    return guidance(number, title).get("source") or ""
