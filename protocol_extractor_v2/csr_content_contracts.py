"""Generic CSR Content-Contract engine (Master Build Prompt §3/§5/§6).

For EVERY CSR template heading, derive a semantic contract that says what the heading is expected to
contain — content types (text / table / figure / listing), preferred source roles, the planned-vs-
method-vs-observed expectation, the content action, and the fallback — BEFORE any evidence is
selected. It is study-agnostic: no table numbers, study ids, drugs or diseases appear here. It
extends evidence_router.derive_contract (which gives domain / required_concepts / forbidden_domains)
with the content-type + source + action layer.

The contract defines what is NORMALLY appropriate; it NEVER forces an artifact to exist. If the
expected content type has no matching evidence, the correct result is NOT_AVAILABLE — never a
fabricated table/figure (spec §37/§38).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from csr_exc import swallow

# content actions (spec §10)
USE_DIRECT_SOURCE = "USE_DIRECT_SOURCE"
USE_DIRECT_TLF = "USE_DIRECT_TLF"
USE_SOURCE_PLUS_TLF = "USE_SOURCE_PLUS_TLF"
SUMMARIZE_RELATED = "SUMMARIZE_RELATED_EVIDENCE"
INSERT_ARTIFACT_ONLY = "INSERT_ARTIFACT_ONLY"
NOT_AVAILABLE = "NOT_AVAILABLE"
REVIEW_REQUIRED = "REVIEW_REQUIRED"

# evidence status (planned / method / observed, spec §24)
PLANNED, PLANNED_METHOD, ACTUAL, MIXED = "PLANNED", "PLANNED_METHOD", "ACTUAL", "MIXED"


@dataclass
class CSRContentContract:
    heading_id: str
    heading_title: str
    parent_heading: str = ""
    purpose: str = ""
    expected_text: bool = True
    expected_tables: bool = False
    expected_figures: bool = False
    expected_listings: bool = False
    expected_source_types: list = field(default_factory=list)   # PROTOCOL/SAP/TLF
    primary_evidence_status: str = PLANNED
    default_action: str = USE_DIRECT_SOURCE
    fallback_behavior: str = NOT_AVAILABLE
    writing_style: str = "concise_cs_report_prose"
    domain: str = ""
    forbidden_domains: list = field(default_factory=list)
    notes: str = ""

    def expected_content_types(self) -> list:
        out = []
        if self.expected_text:
            out.append("TEXT")
        if self.expected_tables:
            out.append("TABLE")
        if self.expected_figures:
            out.append("FIGURE")
        if self.expected_listings:
            out.append("LISTING")
        return out or ["NOT_AVAILABLE"]

    def to_dict(self) -> dict:
        sig = concept_signature(self.domain)
        return {"heading_id": self.heading_id, "heading_title": self.heading_title,
                "parent_heading": self.parent_heading, "purpose": self.purpose,
                "expected_content_types": self.expected_content_types(),
                "expected_source_types": list(self.expected_source_types),
                "primary_evidence_status": self.primary_evidence_status,
                "default_action": self.default_action, "fallback_behavior": self.fallback_behavior,
                "domain": self.domain, "forbidden_domains": list(self.forbidden_domains),
                "expected_table_type": sig.get("table_type", ""),
                "accept_content_concepts": sig.get("accept", ""),
                "reject_content_concepts": sig.get("reject", ""),
                "writing_style": self.writing_style, "notes": self.notes}


# Machine-readable TABLE/CONTENT concept signatures per clinical domain (Detailed Table Intelligence
# addendum §13-§15). `table_type` = the expected-table description handed to GPT; `accept` = a regex
# that a candidate TLF's actual content SHOULD match to belong here; `reject` = content that marks a
# wrong-subdomain table. Study-agnostic (clinical vocabulary, never table numbers / study ids).
CONCEPT_SIGNATURES = {
    "disposition": {
        "table_type": "Subject disposition / patient-flow table (enrolled, randomized, treated, completed, discontinued with reasons)",
        "accept": r"\b(disposition|screen(ed|ing)?|enrol|randomi[sz]ed|treated|received\s+treatment|completed|discontinu|withdraw|lost\s+to\s+follow|ongoing|analysis\s+(set|population))\b",
        "reject": r"\b(effect\s+estimate|hazard\s+ratio|odds\s+ratio|adverse\s+event|serious\s+adverse|haemoglob|neutrophil|creatinine|blood\s+pressure)\b"},
    "demographics": {
        "table_type": "Demographic / baseline-characteristics table (age, sex, race, baseline disease characteristics by arm)",
        "accept": r"\b(age|sex|gender|male|female|race|ethnic|ethnicity|baseline\s+characteristic|demograph|body\s*mass|\bbmi\b|\bweight\b|\bheight\b|median\s*\(iqr\)|years)\b",
        "reject": r"\b(adverse\s+event|serious\s+adverse|\bteae\b|effect\s+estimate|p\s*[=<]\s*0|hazard\s+ratio|odds\s+ratio|post-?baseline\s+shift)\b"},
    "compliance": {
        "table_type": "Treatment compliance / adherence table (doses administered/missed, interruptions, % compliant)",
        "accept": r"\b(complian|adheren|doses?\s+(administered|received|missed)|interrupt|dose\s+(reduction|modif)|treatment\s+duration|%?\s*complian|exposure)\b",
        "reject": r"\b(adverse\s+event|effect\s+estimate|hazard\s+ratio|demograph)\b"},
    "exposure": {
        "table_type": "Extent-of-exposure table (number exposed, treatment/exposure duration, cumulative dose by arm)",
        "accept": r"\b(exposure|duration\s+of\s+exposure|treatment\s+duration|cumulative\s+dose|doses?\s+(administered|received)|number\s+exposed|person-?(time|years)|interrupt)\b",
        "reject": r"\b(effect\s+estimate|adverse\s+event|serious\s+adverse|haemoglob|neutrophil|inclusion|exclusion)\b"},
    "efficacy": {
        "table_type": "Efficacy results table (endpoint, treatment groups, effect estimate, CI, p-value, response/time-to-event)",
        "accept": r"\b(endpoint|respon(se|der)|detection\s+rate|\badr\b|remission|effect\s+estimate|mean\s+difference|ls\s*mean|hazard\s+ratio|odds\s+ratio|\bor\b|\bhr\b|\brr\b|confidence\s+interval|95\s*%?\s*ci|p\s*[=<]\s*0|change\s+from\s+baseline|survival|time[- ]to[- ]event)\b",
        "reject": r"\b(serious\s+adverse|\bsae\b|haemoglob|neutrophil|creatinine|blood\s+pressure|physical\s+exam)\b"},
    "ae": {
        "table_type": "Adverse-event incidence table (TEAE by SOC/PT, n (%) by treatment group, severity/relatedness)",
        "accept": r"\b(adverse\s+event|\bae\b|\bteae\b|treatment[- ]emergent|system\s+organ\s+class|\bsoc\b|preferred\s+term|\bpt\b|incidence|severity|relatedness|causalit)\b",
        "reject": r"\b(effect\s+estimate|detection\s+rate|hazard\s+ratio|demograph|inclusion\s+criteria)\b"},
    "sae": {
        "table_type": "Serious-adverse-event table (SAE by SOC/PT, seriousness/hospitalisation/fatal by arm)",
        "accept": r"\b(serious\s+adverse|\bsae\b|life[- ]threatening|hospitali[sz]|disability|fatal|significant\s+adverse)\b",
        "reject": r"\b(effect\s+estimate|detection\s+rate|demograph)\b"},
    "death": {
        "table_type": "Deaths / mortality table (number of deaths, cause, treatment group, timing)",
        "accept": r"\b(death|deaths|fatal|mortalit|cause\s+of\s+death|case\s+fatalit)\b",
        "reject": r"\b(detection\s+rate|inclusion\s+criteria|demograph)\b"},
    "labs": {
        "table_type": "Clinical-laboratory table (haematology/chemistry/urinalysis values, shifts, abnormalities by arm)",
        "accept": r"\b(h?emoglob|h?ematolog|neutrophil|platelet|\bwbc\b|\balt\b|\bast\b|creatinine|bilirubin|glucose|chemistr|urinalys|laborator|reference\s+range|shift|abnormal)\b",
        "reject": r"\b(effect\s+estimate|detection\s+rate|adverse\s+event|blood\s+pressure|physical\s+exam)\b"},
    "vitals": {
        "table_type": "Vital-signs / ECG / physical-findings table (BP, pulse, temperature, ECG by arm)",
        "accept": r"\b(blood\s+pressure|systolic|diastolic|pulse|heart\s+rate|respiratory\s+rate|temperature|\becg\b|electrocardiogram|physical\s+exam)\b",
        "reject": r"\b(effect\s+estimate|haemoglob|neutrophil|adverse\s+event)\b"},
    "deviations": {
        "table_type": "Protocol-deviations table/listing (deviation type, patient, major/important, reason by arm)",
        "accept": r"\b(deviation|violation|protocol\s+deviation|inclusion/?exclusion|visit\s+window|major|important|significant)\b",
        "reject": r"\b(effect\s+estimate|adverse\s+event|haemoglob)\b"},
    # --- §5-§9 administrative / planned body tables (addendum: ethics, personnel, centres,
    #     schedule-of-assessments, amendments). These gate a TLF/admin TABLE selected into those
    #     headings; Protocol narrative is untouched (only direct_tlf is filtered). Study-agnostic.
    "ethics": {
        "table_type": "Ethics-committee / IRB approval table (site, investigator, EC name, chairman, protocol/amendment approval dates)",
        "accept": r"\b(ethic|\birb\b|\biec\b|institutional\s+review|independent\s+ethics|chairman|approval\s+date|committee)\b",
        "reject": r"\b(adverse\s+event|effect\s+estimate|h?emoglob|randomi[sz]|preferred\s+term)\b"},
    "administrative": {
        "table_type": "Principal-study-personnel table (sponsor, PI, CRA, statistician, data manager, CRO, roles)",
        "accept": r"\b(sponsor|investigator|principal\s+investigator|\bcra\b|monitor|statistician|data\s+manager|project\s+(manager|leader)|medical\s+(adviser|monitor)|\bcro\b|personnel|signator|role)\b",
        "reject": r"\b(adverse\s+event|effect\s+estimate|h?emoglob|age|sex|randomi[sz]ed\s+n\b|preferred\s+term)\b"},
    "location": {
        "table_type": "Enrolling-centres / study-sites table (centre, country/region, site, institution)",
        "accept": r"\b(centre|center|site|countr|region|institution|hospital|enrol(ling|ment)?\s+(centre|center|site)|investigational\s+site)\b",
        "reject": r"\b(adverse\s+event|effect\s+estimate|h?emoglob|preferred\s+term|\bage\b|\bsex\b)\b"},
    "timing": {
        "table_type": "Schedule-of-assessments / study-schedule table (visits, windows, screening/baseline/treatment/follow-up)",
        "accept": r"\b(visit|screening|baseline|follow-?up|week|\bday\b|cycle|assessment|schedule|time\s*point|window|period|procedure)\b",
        "reject": r"\b(effect\s+estimate|adverse\s+event|h?emoglob|preferred\s+term|odds\s+ratio)\b"},
    "amendments": {
        "table_type": "Protocol-amendment history table (amendment, date, version, change, reason, impact)",
        "accept": r"\b(amendment|version|change|rationale|reason|impact|substantial|date\s+of\s+amendment)\b",
        "reject": r"\b(adverse\s+event|effect\s+estimate|h?emoglob|preferred\s+term|detection\s+rate)\b"},
}


def concept_signature(domain: str) -> dict:
    """Return the table/content concept signature for a clinical domain, or {} if none is defined."""
    return CONCEPT_SIGNATURES.get((domain or "").lower(), {})


# ------------------------------------------------------------------ §2 Synopsis field contracts
# Each Synopsis field (ICH-E3 §2) with its EXPECTED SOURCE + FACT STATUS + whether a table belongs
# (Master prompt §6 + Source-Text addendum §8). Machine-readable so a synopsis builder / GPT can
# populate each field from the correct source. Study-agnostic. `planned_actual_split` marks fields
# that carry BOTH a planned (Protocol) and an actual (TLF) value that must never be merged.
SYNOPSIS_FIELDS = {
    "2.1": {"title": "Sponsor", "source": ["PROTOCOL"], "status": PLANNED, "table": False},
    "2.2": {"title": "Finished Product / Intervention", "source": ["PROTOCOL"], "status": PLANNED,
            "table": False, "note": "device studies: device terminology; no invented drug terms"},
    "2.3": {"title": "Active Ingredient", "source": ["PROTOCOL"], "status": PLANNED, "table": False,
            "note": "only where a drug intervention applies; omit for device/non-drug"},
    "2.4": {"title": "Study Title", "source": ["PROTOCOL"], "status": PLANNED, "table": False},
    "2.5": {"title": "Investigator(s)", "source": ["PROTOCOL"], "status": PLANNED, "table": False},
    "2.6": {"title": "Study Centre(s)", "source": ["PROTOCOL", "TLF"], "status": MIXED, "table": False,
            "planned_actual_split": True, "note": "planned centres=Protocol; actual=TLF/site records"},
    "2.7": {"title": "Study Period", "source": ["PROTOCOL", "TLF"], "status": MIXED, "table": False,
            "planned_actual_split": True},
    "2.8": {"title": "Phase", "source": ["PROTOCOL"], "status": PLANNED, "table": False},
    "2.9": {"title": "Objectives", "source": ["PROTOCOL"], "status": PLANNED, "table": False,
            "note": "explicit Protocol objectives only; NEVER derived from TLF titles/endpoint names"},
    "2.10": {"title": "Methodology", "source": ["PROTOCOL", "SAP"], "status": PLANNED, "table": False},
    "2.11": {"title": "Number of Patients", "source": ["PROTOCOL", "TLF"], "status": MIXED, "table": False,
             "planned_actual_split": True, "note": "PLANNED N=Protocol; ANALYSED N=TLF; never replace one with the other"},
    "2.12": {"title": "Diagnosis / Main Inclusion Criteria", "source": ["PROTOCOL"], "status": PLANNED, "table": False},
    "2.13": {"title": "Treatment", "source": ["PROTOCOL"], "status": PLANNED, "table": False},
    "2.14": {"title": "Duration", "source": ["PROTOCOL"], "status": PLANNED, "table": False},
    "2.15": {"title": "Primary/Secondary Criteria for Evaluation", "source": ["PROTOCOL", "SAP"], "status": PLANNED, "table": False},
    "2.16": {"title": "Statistical Methods", "source": ["SAP"], "status": PLANNED_METHOD, "table": False,
             "note": "SAP methodology only; NO results"},
    "2.17": {"title": "Efficacy Results", "source": ["TLF"], "status": ACTUAL, "table": True},
    "2.18": {"title": "Safety Results", "source": ["TLF"], "status": ACTUAL, "table": True},
    "2.19": {"title": "Summary Conclusion", "source": ["TLF", "SAP", "PROTOCOL"], "status": MIXED, "table": False,
             "note": "synthesis AFTER §10-§12 are populated; no new values"},
}


def synopsis_field_contract(field: str) -> dict:
    """Return the expected-source/fact-status contract for one Synopsis field (e.g. '2.11')."""
    return SYNOPSIS_FIELDS.get(field, {})


# ------------------------------------------------------------- §11.5.x efficacy micro-contracts
# Per §11.5 subsection: expected table type + accept/reject content signatures + artifact handling
# (Master prompt §14, 11.5.1-11.5.6). Reference contracts consumed by the efficacy builder / GPT;
# study-agnostic. `artifact_handling`: REFERENCE_SECTION_14 | REFERENCE_LISTING | NONE.
SECTION_11_5_SUBCONTRACTS = {
    "11.5.1": {"title": "Analysis of Efficacy",
               "table_type": "Primary/secondary efficacy results (endpoint, arms, effect estimate, CI, p-value)",
               "accept": r"\b(endpoint|respon(se|der)|effect\s+estimate|mean\s+difference|ls\s*mean|hazard\s+ratio|odds\s+ratio|\bor\b|\bhr\b|confidence\s+interval|95\s*%?\s*ci|p\s*[=<]\s*0|change\s+from\s+baseline|survival|time[- ]to[- ]event|detection\s+rate|\badr\b)\b",
               "reject": r"\b(adverse\s+event|serious\s+adverse|h?emoglob|neutrophil|blood\s+pressure|demograph|disposition)\b",
               "artifact_handling": "REFERENCE_SECTION_14"},
    "11.5.2": {"title": "Statistical / Analytical Issues",
               "table_type": "Analytical-issues (estimand change, sensitivity, multiplicity, model assumptions)",
               "accept": r"\b(estimand|sensitivity\s+analysis|multiplicit|model\s+assumption|analysis\s+population\s+change|protocol\s+deviation\s+from\s+analysis|interim)\b",
               "reject": r"\b(^|)\b(routine\s+efficacy|ordinary)\b", "artifact_handling": "NONE",
               "note": "do NOT select ordinary efficacy tables just because they contain p-values; else Not Applicable"},
    "11.5.2.1": {"title": "Handling of Dropouts or Missing Data",
                 "table_type": "Dropout / missing-data table (number, %, reason, imputation, censoring)",
                 "accept": r"\b(dropout|missing\s+data|imputation|imputed|censor|withdraw|discontinu|loss\s+to\s+follow)\b",
                 "reject": r"\b(effect\s+estimate|adverse\s+event|h?emoglob)\b", "artifact_handling": "REFERENCE_SECTION_14"},
    "11.5.3": {"title": "Tabulation of Individual Response Data",
               "table_type": "Patient-level response LISTING (subject id, treatment, individual response, baseline, follow-up)",
               "accept": r"\b(subject\s+(id|identifier|number)|patient\s+(id|number)|individual\s+(response|outcome)|per[- ]patient|listing)\b",
               "reject": r"\b(mean\b|median\b|\bsd\b|aggregate|summary\s+statistic)\b",
               "artifact_handling": "REFERENCE_LISTING",
               "note": "reference the listing; do NOT reproduce all patient rows in the body"},
    "11.5.4": {"title": "Drug Dose and Relationship to Response",
               "table_type": "Dose/exposure-response analysis (response by dose group / exposure-response)",
               "accept": r"\b(dose[- ]response|exposure[- ]response|response\s+by\s+dose|by\s+dose\s+group|dose\s+group)\b",
               "reject": r"\b(regimen\s+description|\bauc\b|\bcmax\b|\btmax\b)\b", "artifact_handling": "REFERENCE_SECTION_14",
               "note": "must connect DOSE/EXPOSURE to RESPONSE; else Not Applicable"},
    "11.5.5": {"title": "By-Patient Displays",
               "table_type": "Patient-level display (individual plot/table/trajectory)",
               "accept": r"\b(individual|per[- ]patient|by[- ]patient|patient[- ]level|subject[- ]level|waterfall|spaghetti|trajectory)\b",
               "reject": r"\b(mean\s+plot|median\s+plot|treatment[- ]group\s+summary|aggregate)\b",
               "artifact_handling": "REFERENCE_LISTING"},
    "11.5.6": {"title": "Efficacy Conclusions",
               "table_type": "None — synthesis only of §11.5 results already presented",
               "accept": r"", "reject": r"", "artifact_handling": "NONE",
               "note": "synthesize only populated §11.5 results; no new values/tables; no unsupported superiority/non-inferiority"},
}


def section_11_5_subcontract(sub: str) -> dict:
    """Return the micro-contract for a §11.5 subsection (e.g. '11.5.1')."""
    return SECTION_11_5_SUBCONTRACTS.get(sub, {})


# Content FAMILIES: a regex over the (number-stripped) heading -> content profile. Ordered most
# specific first. T/Tab/Fig/List booleans + sources + status + action. ICH-E3 structure, not study.
# (text, tables, figures, listings, sources, status, action, purpose)
_FAMILIES = [
    (r"synopsis", True, True, False, False, ["PROTOCOL", "SAP", "TLF"], MIXED, USE_SOURCE_PLUS_TLF,
     "Concise high-level overview of the whole study (planned design + key actual findings)."),
    (r"title page|document identit", True, False, False, False, ["PROTOCOL"], PLANNED, USE_DIRECT_SOURCE,
     "Identify the study and report; no result evidence."),
    (r"ethic|regulatory|informed consent", True, True, False, False, ["PROTOCOL"], PLANNED, USE_DIRECT_SOURCE,
     "Ethical/regulatory conduct; use ACTUAL approval evidence only if present, else Not available."),
    (r"investigator|administrative structure|study personnel", True, True, False, False,
     ["PROTOCOL", "TLF"], PLANNED, USE_DIRECT_SOURCE,
     "Who conducted/administered the study; preserve a real investigator/centre table if present."),
    (r"introduction|background", True, False, True, False, ["PROTOCOL"], PLANNED, USE_DIRECT_SOURCE,
     "Disease/clinical background and study rationale from the Protocol."),
    (r"objective", True, False, False, False, ["PROTOCOL"], PLANNED, USE_DIRECT_SOURCE,
     "Planned study objectives (Protocol statements are authoritative; not inferred from endpoints)."),
    (r"discussion of study design|design rational", True, False, False, False, ["PROTOCOL"], PLANNED,
     SUMMARIZE_RELATED, "Distinct design rationale; Not available if no separate rationale exists."),
    (r"study design|overall study design|investigational plan", True, True, True, False, ["PROTOCOL", "SAP"],
     PLANNED, USE_DIRECT_SOURCE, "Planned study design; use a real design schema figure if present."),
    (r"timing|schedule of assessment|study duration", True, True, True, False, ["PROTOCOL"], PLANNED,
     USE_DIRECT_SOURCE, "Study timing / schedule of assessments."),
    (r"location|centre|center|site", True, True, False, False, ["PROTOCOL", "TLF"], PLANNED,
     USE_DIRECT_SOURCE, "Study countries/centres/sites."),
    (r"inclusion|exclusion|eligibilit|selection of (study )?(subject|patient|population)", True, True,
     False, False, ["PROTOCOL"], PLANNED, USE_DIRECT_SOURCE,
     "Eligibility criteria; preserve detailed criteria, do not over-summarize."),
    (r"treatment|investigational (product|treatment)|dose|blinding|concomitant", True, True, True, False,
     ["PROTOCOL"], PLANNED, USE_DIRECT_SOURCE, "Planned treatments/dosing/assignment/blinding."),
    (r"variable|efficacy and safety variable|measurement|endpoint", True, True, True, False,
     ["PROTOCOL", "SAP", "TLF"], MIXED, USE_SOURCE_PLUS_TLF,
     "Endpoint/variable definitions (Protocol) + analysis method (SAP) + actual parameter (TLF)."),
    (r"data quality|quality assurance", True, False, False, False, ["PROTOCOL", "SAP"], PLANNED,
     SUMMARIZE_RELATED, "Data-quality procedures actually described; do not fabricate."),
    (r"sample size", True, False, False, False, ["PROTOCOL", "SAP"], PLANNED, USE_DIRECT_SOURCE,
     "Planned sample-size methodology; never replaced by actual enrolment."),
    (r"statistical (method|and analytical|analytical)|analysis plan|analytical plan", True, True, False,
     False, ["SAP"], PLANNED_METHOD, USE_DIRECT_SOURCE,
     "SAP statistical methodology ONLY; SAP sub-labels stay bold labels (not CSR headings); no results."),
    (r"amendment", True, True, False, False, ["PROTOCOL"], PLANNED, USE_DIRECT_SOURCE,
     "Protocol amendments actually documented."),
    (r"disposition|study population|protocol deviation", True, True, True, True, ["TLF", "PROTOCOL"],
     ACTUAL, USE_SOURCE_PLUS_TLF, "Actual disposition/population/deviations from the TLF (planned context from Protocol)."),
    (r"demographic|baseline", True, True, True, False, ["TLF"], ACTUAL, USE_DIRECT_TLF,
     "Actual demographic/baseline results."),
    (r"compliance|exposure|extent of exposure", True, True, False, True, ["TLF"], ACTUAL, USE_DIRECT_TLF,
     "Actual treatment exposure/compliance."),
    (r"efficacy", True, True, True, False, ["TLF", "SAP", "PROTOCOL"], ACTUAL, USE_SOURCE_PLUS_TLF,
     "Actual efficacy results (endpoint definition + method + observed result + artifact)."),
    (r"serious adverse|\bsae\b|adverse event|\bae\b|deaths?|death|laborator|vital sign|safety", True, True,
     True, True, ["TLF", "SAP", "PROTOCOL"], ACTUAL, USE_SOURCE_PLUS_TLF,
     "Actual safety results by domain (framework from Protocol/SAP, numbers from TLF)."),
    (r"discussion|overall conclusion|conclusion", True, False, False, False, ["TLF", "SAP", "PROTOCOL"],
     MIXED, SUMMARIZE_RELATED, "Evidence-grounded synthesis; no new evidence, no unsupported verdicts."),
    (r"tables, figures|tables and figures|appendi", False, True, True, True, ["TLF"], ACTUAL,
     INSERT_ARTIFACT_ONLY, "Complete validated TLF artifact registry (tables, then figures, then listings)."),
]


def _strip_num(h: str) -> str:
    return re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", h or "").strip()


def build_content_contract(section: str, heading: str, parent: str = "") -> CSRContentContract:
    """Derive a CSRContentContract for one CSR heading from its SEMANTICS (not its number). Reuses
    evidence_router.derive_contract for domain/forbidden_domains; adds content-type/source/action."""
    clean = _strip_num(heading)
    low = clean.lower()
    prof = None
    for entry in _FAMILIES:
        if re.search(entry[0], low):
            prof = entry
            break
    if prof is None:
        prof = (r"", True, False, False, False, ["PROTOCOL", "SAP", "TLF"], MIXED, SUMMARIZE_RELATED,
                "General CSR content; select the most relevant available evidence.")
    _, t, tab, fig, lst, sources, status, action, purpose = prof
    domain, forbidden = "", []
    try:
        import evidence_router as _er
        c = _er.derive_contract(section, heading)
        domain = c.get("domain", "")
        forbidden = c.get("forbidden_domains", [])
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_content_contracts")
    return CSRContentContract(
        heading_id=section, heading_title=clean, parent_heading=parent, purpose=purpose,
        expected_text=t, expected_tables=tab, expected_figures=fig, expected_listings=lst,
        expected_source_types=list(sources), primary_evidence_status=status,
        default_action=action, fallback_behavior=NOT_AVAILABLE, domain=domain,
        forbidden_domains=forbidden)


# Canonical CSR heading set (the fixed ICH-E3 template this app targets). A real template parse can
# override this list; the contracts are derived from heading SEMANTICS regardless of the numbers.
CSR_HEADINGS = [
    ("2", "Synopsis", ""), ("5", "Ethics and Regulatory Approval", ""),
    ("6", "Investigators and Study Administrative Structure", ""), ("7", "Introduction", ""),
    ("8", "Study Objectives", ""), ("9.1", "Overall Study Design and Plan", "9"),
    ("9.1.1", "Study Timing", "9.1"), ("9.1.2", "Study Location", "9.1"),
    ("9.2", "Discussion of Study Design", "9"), ("9.3.1", "Inclusion Criteria", "9.3"),
    ("9.3.2", "Exclusion Criteria", "9.3"), ("9.4.1", "Treatments Administered", "9.4"),
    ("9.4.6", "Blinding", "9.4"), ("9.4.7", "Prior and Concomitant Therapy", "9.4"),
    ("9.5.3", "Efficacy and Safety Variables", "9.5"), ("9.6", "Data Quality Assurance", "9"),
    ("9.7.1", "Statistical and Analytical Plans", "9.7"), ("9.7.2", "Determination of Sample Size", "9.7"),
    ("9.8", "Protocol Amendments", "9"), ("10.1", "Disposition of Patients", "10"),
    ("10.2", "Protocol Deviations", "10"), ("11.2", "Demographic and Baseline Characteristics", "11"),
    ("11.3", "Measurements of Treatment Compliance", "11"), ("11.5", "Efficacy Results", "11"),
    ("12.1", "Extent of Exposure", "12"), ("12.2", "Adverse Events", "12"),
    ("12.3", "Serious Adverse Events", "12"), ("12.4", "Deaths", "12"),
    ("12.5", "Clinical Laboratory Evaluation", "12"), ("12.6", "Vital Signs and Physical Findings", "12"),
    ("12.7", "Safety Conclusions", "12"), ("13", "Discussion and Overall Conclusions", ""),
    ("14", "Tables, Figures and Graphs", ""),
]


def build_all_contracts(headings=None) -> dict:
    """{heading_id -> CSRContentContract} for every CSR heading (the canonical set or a supplied one)."""
    out = {}
    for h in (headings or CSR_HEADINGS):
        sec, title, parent = (h[0], h[1], h[2] if len(h) > 2 else "")
        out[sec] = build_content_contract(sec, title, parent)
    return out
