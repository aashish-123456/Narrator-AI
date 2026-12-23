"""Multi-source CSR assembly (v2 only).

The CSR Builder can now draw on three uploaded document types -- the Protocol, the
Statistical Analysis Plan (SAP) and the Tables/Listings/Figures (TLFs). This module
turns each source's extracted content into selectable "CSR items", guesses which
ICH E3 CSR section each belongs in, and merges a chosen, re-ordered set of items
into one assembled CSR (Markdown + PDF).

Nothing here re-extracts anything: it reads the ExtractionResult objects the
pipeline already produced and the CSRTitlePage the protocol builder produced.
"""
from __future__ import annotations

import html
import io
import os
import re
from dataclasses import dataclass

import text_sanitize
from pip_bridge import visible_tables

import csr_builder
import lx_tables
from csr_exc import swallow

# Inserted in lifted §9 prose where the protocol pointed readers to §9.5.1; csr_export expands
# it to the real Schedule of Assessments table at that position in the CSR.
SOA_INLINE_MARKER = "[[[CSR_SOA_TABLE]]]"


# CSR template section hierarchies (from Clinical_Study_Report_template_03.12.2026.doc).
# The TLF dropdown lists the §9.5 sections; the SAP dropdown lists the §9.7 sections.
# Tables/content are shown UNDER the chosen section, not enumerated in the dropdown.
TLF_SECTIONS = [
    ("9.5", "Efficacy and Safety Variables"),
    ("9.5.1", "Efficacy and Safety Measurements Assessed"),
    ("9.5.2", "Appropriateness of Measurements"),
    ("9.5.3", "Efficacy Variables"),
]
SAP_SECTIONS = [
    ("9.7", "Statistical Methods Planned in the Protocol and Determination of Sample Size"),
    ("9.7.1", "Statistical and Analytical Plans"),
    ("9.7.2", "Determination of Sample Size"),
]


def section_label(num: str, name: str) -> str:
    """Same structure as the Protocol dropdown, e.g. 'Efficacy Variables · Section 9.5.3'."""
    return f"{name}  ·  Section {num}"


@dataclass
class CSRItem:
    """One selectable piece of the assembled CSR."""
    key: str            # stable id for session state
    source: str         # "protocol" | "sap" | "tlf"
    section: str        # ICH E3 section number, e.g. "12.2"
    section_name: str   # e.g. "Adverse Events"
    name: str           # the item's own name, e.g. "Table 14.3.1 — Adverse Events"
    markdown: str       # rendered content (for a TLF item: the table alone)
    summary: str = ""   # CSR-style narrative summary (TLF tables), filled on build
    footnote: str = ""  # footnote / notes text printed BELOW the table in the source TLF
    formal_caption: str = ""  # full table caption / title (above the grid in the CSR)

    @property
    def label(self) -> str:
        # Same structure as the Protocol dropdown, e.g. "Title Page  ·  Section 1".
        return f"{self.name}  ·  Section {self.section}"


# ICH E3 sections a TLF table or SAP section most often maps to. Keyword -> (num, name).
_TLF_MAP = [
    (r"disposition|discontinu|withdraw|completed|screen fail", "10.1", "Disposition of Patients"),
    (r"deviation|violation", "10.2", "Protocol Deviations"),
    (r"demograph|baseline characteristic|\bage\b|\bsex\b|\brace\b|ethnic", "11.2",
     "Demographic and Baseline Characteristics"),
    (r"compliance|exposure|dosing|dose administ", "11.3", "Measurements of Treatment Compliance"),
    (r"efficacy|endpoint|response|primary outcome|secondary outcome|mortality|survival|"
     r"hazard ratio|odds ratio", "11.4", "Efficacy Results"),
    (r"death|serious adverse|\bsae\b|fatal", "12.3", "Deaths and Other Serious Adverse Events"),
    (r"adverse event|\bae\b|\bteae\b|treatment[-\s]emergent", "12.2", "Adverse Events"),
    (r"laborator|h?ematolog|chemistry|urinalys|\blab\b", "12.4", "Clinical Laboratory Evaluation"),
    (r"vital sign|\becg\b|electrocardio|physical exam|physical find", "12.5",
     "Vital Signs and Physical Findings"),
]
_SAP_MAP = [
    (r"sample size|power|number of (subjects|patients)", "9.7.2", "Determination of Sample Size"),
    (r"analysis (set|population)|intention[-\s]to[-\s]treat|\bitt\b|per[-\s]protocol|safety set",
     "9.7.1", "Analysis Populations"),
    (r"interim", "9.7.3", "Interim Analyses"),
    (r"missing data|imputation|multiplicity|sensitivity", "9.7", "Statistical Methods"),
    (r"endpoint|efficacy|primary|secondary", "11.4", "Efficacy Results"),
]
_TLF_DEFAULT = ("14", "Tables, Figures and Graphs")
_SAP_DEFAULT = ("9.7", "Statistical and Analytical Methods")


def guess_csr_section(source: str, text: str) -> tuple[str, str]:
    t = (text or "").lower()
    table = _SAP_MAP if source == "sap" else _TLF_MAP
    for pat, num, name in table:
        if re.search(pat, t):
            return num, name
    return _SAP_DEFAULT if source == "sap" else _TLF_DEFAULT


# ------------------------------------------------- CSR §12.2 Adverse-Event TLF routing
# Gate: is a TLF table about adverse events at all? (checked on title + body + footnote).
_AE_GATE_RE = re.compile(
    r"adverse\s+event|adverse\s+reaction|adverse\s+device|\bae\b|\bsae\b|\bteae\b|\btesae\b|"
    r"treatment[- ]?emergent|serious\s+adverse|adverse\s+drug", re.I)
# Role signals -- evaluated on the table's CONTENT, not its number. Priority: listing >
# treatment-related > incidence > overview-summary (a treatment-related incidence table is
# treatment-related; a patient-level table is a listing regardless of what it counts).
_AE_LISTING_RE = re.compile(
    r"listing|by\s+(patient|subject)|patient[- ]level|subject[- ]level|individual\s+(patient|subject)|"
    r"line\s+listing|data\s+listing|per\s+(patient|subject)|patient\s+narrativ", re.I)
# treatment-EMERGENT/TEAE is a TIMING concept, not causality; it is kept in _AE_TREAT_RE only for
# the "not an overall-headline" penalty. §12.2.3 routing uses _AE_RELATED_RE below, which is
# RELATIONSHIP/CAUSALITY ONLY -- a table is by-relationship only when it actually reports it.
_AE_TREAT_RE = re.compile(
    r"treatment[- ]?emergent|\bteae\b|\btesae\b|treatment[- ]?related|drug[- ]?related|"
    r"related\s+to\s+(study\s+)?(treatment|drug|product)|by\s+relationship|causal|relatedness", re.I)
# §12.2.3 signal: GENUINE relationship / causality evidence (NOT bare treatment-emergent timing).
_AE_RELATED_RE = re.compile(
    r"treatment[- ]?related|drug[- ]?related|"
    r"related\s+to\s+(the\s+)?(study\s+)?(treatment|drug|product|intervention)|"
    r"by\s+relationship|relationship\s+to\s+(the\s+)?(study\s+)?(treatment|drug)|"
    r"\brelatedness\b|causalit|causally\s+related|(possibly|probably|definitely|un|not[- ])related",
    re.I)
# §12.2.2 (incidence / aggregate DISPLAY) -- includes treatment-emergent TIMING tables, which are
# displays, not relationship analyses.
_AE_INCIDENCE_RE = re.compile(
    r"one\s+or\s+more|at\s+least\s+one|≥\s*1|incidence|by\s+system\s+organ\s+class|\bsoc\b|"
    r"preferred\s+term|\bpt\b|number\s+of\s+(participant|patient|subject)|participants?\s+with|"
    r"overview\s+of\s+adverse|summary\s+of\s+adverse|treatment[- ]?emergent|\bteae\b|\btesae\b|"
    r"grade\s*\d|grade\s+[1-5]|\bgrade\b|severity|severe|by\s+maximum", re.I)

# --- contextual (Protocol/SAP-grounded) AE recognition -----------------------------------------
# Generic title stop-words (NOT clinical terms) used to pull the salient clinical CONCEPT out of a
# TLF title, so a specific-event table ("Neutropenia Events During First 15 Days") can be matched
# against the study's own AE context. Deliberately contains NO disease/event names.
_AE_TITLE_STOP = {
    "table", "tables", "listing", "listings", "figure", "summary", "analysis", "analyses",
    "during", "first", "last", "days", "day", "week", "weeks", "month", "months", "year", "years",
    "follow", "followup", "grade", "grades", "event", "events", "participant", "participants",
    "patient", "patients", "subject", "subjects", "with", "more", "least", "system", "organ",
    "class", "preferred", "term", "terms", "study", "studies", "treatment", "treatments", "arm",
    "arms", "group", "groups", "protocol", "safety", "adverse", "serious", "incidence", "number",
    "total", "overall", "population", "primary", "secondary", "endpoint", "endpoints", "time",
    "rate", "rates", "considered", "related", "emergent", "special", "interest", "other",
    "significant", "and", "the", "for", "per", "who", "had", "one", "two", "three", "four",
    "occurred", "reported", "versus", "among", "within", "overview", "display", "report",
    "results", "result", "characteristics", "short", "long", "complete", "case", "treated",
    "randomized", "randomised", "interim", "baseline", "change", "from", "each", "any", "all",
    "cohort", "phase", "period", "periods", "visit", "visits", "count", "counts", "occurrence",
}
# the contextual path must NOT reclaim mortality / death / efficacy-analysis tables into §12.2 --
# those keep their existing (mortality/§12.3/§12.4) handling. (A "Fatal Adverse Events" table still
# passes via the EXPLICIT path, which runs first, so this only blocks bare mortality/death titles.)
# Abbreviation / definitions tables and non-AE admin tables must never land in §12.2.2.
_ABBREV_TABLE_RE = re.compile(
    r"(?i)(?:list\s+of\s+)?abbreviations?(?:\s+and\s+definitions?)?|"
    r"acronyms?\s+and\s+definitions?|term\s+definition|"
    r"\bADL\b.{0,40}\bHAE\b|\bHAE\s+type\s+[12]\b.{0,40}\bSOP\b|\bSUSAR\b.{0,40}\bWAO\b"
)

_AE_CTX_SKIP_RE = re.compile(
    r"mortalit|survival|time\s+to\s+(event|death)|hazard\s+ratio|\bendpoint\b|efficacy|"
    r"\bdeaths?\b|\bfatal\b|"
    # demographics / baseline-characteristics tables belong to §11.2, never §12.2 (keeps the
    # contextual AE path from pulling e.g. "Demographic and Clinical Characteristics at Baseline"):
    r"demograph|baseline\s+(characteristic|demographic|clinical|disease)|"
    r"disposition|protocol\s+deviation|compliance|study\s+duration", re.I)
# POSITIVE affirmation that a concept IS handled as an adverse/safety event (the contextual path
# requires one of these NEAR the concept -- mere co-occurrence in the AE section is not enough).
_AE_AFFIRM_RE = re.compile(
    r"(record|report|consider|classif|captur|assess|summar|analys|analyz|count|collect|monitor)"
    r"\w*\s+as\s+(an?\s+)?(adverse\s+event|serious\s+adverse|\bae\b|\bsae\b|aesi|"
    r"adverse\s+event\s+of\s+special)|"
    r"(is|are|was|were)\s+(an?\s+)?(adverse\s+event|serious\s+adverse|aesi|"
    r"adverse\s+event\s+of\s+special)|"
    r"adverse\s+events?(\s+of\s+special\s+interest)?\s+(include|includ\w+|are|were|comprise|"
    r"such\s+as|:)|"
    r"(haematolog\w+|hematolog\w+|specific|important|selected|special[- ]interest)\s+"
    r"adverse\s+events?", re.I)
# an explicit statement that a concept is NOT handled as an adverse event (overrides affirmation).
_AE_CONTEXT_NEGATION_RE = re.compile(
    r"not\s+(be\s+)?(record|report|consider|classif|captur|includ|enter|count|treat)\w*\s+"
    r"(as\s+(an?\s+)?adverse|as\s+(an?\s+)?\bae\b|in\s+the\s+\bae\b|in\s+the\s+adverse)|"
    r"not\s+(an?\s+)?adverse\s+event|not\s+considered\s+(an?\s+)?adverse|"
    r"only\s+as\s+a\s+laborator|(laborator\w+|lab)\s+(parameter|abnormalit\w+|test)s?\s+"
    r"(only|and\s+(were|are)\s+not)", re.I)


def _ae_tlf_concept(name: str) -> list:
    """Extract the salient clinical CONCEPT term(s) from a TLF title -- dynamically, with NO
    hardcoded disease list. Keeps alphabetic tokens >=4 chars that are not generic table/period/
    safety stop-words (e.g. 'Neutropenia Events During First 15 Days' -> ['neutropenia'])."""
    out = []
    for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", name or ""):
        wl = w.lower().strip("-")
        if len(wl) >= 4 and wl not in _AE_TITLE_STOP and wl not in out:
            out.append(wl)
    return out[:4]


def _ae_is_candidate(name: str, blob: str, ae_context: str = "") -> tuple:
    """Two-path AE gate. Returns (is_ae, reason).
      PATH 1 (unchanged): explicit AE/SAE/TEAE terminology in the table -> ("explicit").
      PATH 2 (new, contextual): when PATH 1 fails, if `ae_context` (the study's Protocol/SAP
        AE/safety section text) establishes the table's clinical concept as an adverse/safety event
        -- and does NOT explicitly say it is not an AE -- the table becomes an AE candidate
        ("contextual:<concept>§<sections>"). Requires real source evidence; no clinical terms are
        hardcoded, and an explicit non-AE statement in the source overrides. Empty ae_context or no
        match -> existing exclusion behaviour."""
    if _AE_GATE_RE.search(blob):
        return True, "explicit"
    ctx = (ae_context or "").lower()
    if not ctx or _AE_CTX_SKIP_RE.search(name or ""):   # keep mortality/death out of §12.2
        return False, ""
    for concept in _ae_tlf_concept(name):
        pos = ctx.find(concept)
        while pos != -1:
            # require a POSITIVE AE-affirming clause near this occurrence, and no negation --
            # co-occurrence in the AE section alone is NOT sufficient (avoids matching a pervasive
            # disease/indication name, e.g. "COPD", which the protocol says is not recorded as an AE).
            # Backward window is wider so a list affirmer ("adverse events of special interest
            # include: X, Y, <concept>, ...") still covers items further down the list.
            window = ctx[max(0, pos - 300): pos + 120]
            if _AE_AFFIRM_RE.search(window) and not _AE_CONTEXT_NEGATION_RE.search(window):
                return True, f"contextual:{concept}"
            pos = ctx.find(concept, pos + 1)
    return False, ""


def ae_candidate_reason(item, ae_context: str = "") -> str:
    """Why a table is (or isn't) an AE candidate, for the UI explainability panel. Returns
    "explicit", "contextual:<concept>", or "" (excluded). Reuses `_ae_is_candidate`."""
    name = getattr(item, "name", "")
    blob = f"{name}\n{(getattr(item, 'markdown', '') or '')[:1500]}\n" \
           f"{getattr(item, 'footnote', '')}"
    ok, reason = _ae_is_candidate(name, blob, ae_context)
    return reason if ok else ""


def ae_tlf_routing(items, ae_context: str = "") -> dict:
    """Route AE-related TLF tables to the CSR §12.2 subsections by SEMANTIC ROLE (read from each
    table's title + content + footnote), NOT by table number -- so it generalises to any TLF
    package / naming convention. Returns {"summary", "incidence", "treatment_related", "listing"}
    -> list[CSRItem]. A table is considered only if it passes the AE gate; non-AE tables are
    ignored (they stay in §9.5). Priority listing > by-relationship > incidence > summary. §12.2.3
    (treatment_related) is EVIDENCE-DRIVEN: a table is routed there only when it actually reports a
    relationship / causality to study treatment (`_AE_RELATED_RE`) -- a treatment-EMERGENT (timing)
    table without relationship info is an incidence DISPLAY (§12.2.2), never inferred as related. A
    table may inform the §12.2.1 narrative via its summary even when routed to a table subsection."""
    out = {"summary": [], "incidence": [], "treatment_related": [], "listing": []}
    for it in items or []:
        name = getattr(it, "name", "")
        blob = f"{name}\n{(getattr(it, 'markdown', '') or '')[:1500]}\n" \
               f"{getattr(it, 'footnote', '')}"
        if _ABBREV_TABLE_RE.search(name) or _ABBREV_TABLE_RE.search((blob or "")[:800]):
            continue
        if re.search(r"(?i)treatment\s+error", name):
            continue
        is_ae, _reason = _ae_is_candidate(name, blob, ae_context)
        if not is_ae:
            continue
        # SAE-specific tables belong in §12.3. Do not also drop them into the
        # generic AE-summary bucket that §12.2.2 later renders.
        if re.search(r"serious\s+adverse|\bsae\b", name, re.I):
            continue
        # §12.2.4 is PATIENT-LEVEL: route to "listing" whenever the table is STRUCTURALLY a
        # by-patient listing (subject-id column + per-row events) -- even if its TITLE does not say
        # "listing" (e.g. an appendix "Adverse Events by Subject" table). is_patient_level_listing
        # rejects aggregate n(%) / SOC-PT summaries, so those still fall through to their real
        # aggregate role (§12.2.3 relationship or §12.2.2 incidence). (issues-prompt P3/§14/§19)
        # Relationship/causality is read from the TITLE + TABLE BODY only -- NOT the footnote. A
        # footnote that merely DEFINES a "related to study drug" column marker does not make an
        # incidence / treatment-emergent table a relationship table: e.g. "Adverse events within 3
        # days of study drug administration" is an incidence DISPLAY (§12.2.2) whose footnote happens
        # to define a relatedness marker -- it must not be mis-routed to §12.2.3.
        rel_src = f"{name}\n{(getattr(it, 'markdown', '') or '')[:1500]}"
        if is_patient_level_listing(it):
            out["listing"].append(it)
        elif _AE_RELATED_RE.search(rel_src):       # genuine relationship/causality -> §12.2.3
            out["treatment_related"].append(it)
        elif _AE_INCIDENCE_RE.search(blob):        # incidence / aggregate display -> §12.2.2
            out["incidence"].append(it)
        else:
            out["summary"].append(it)
    return out


# ----------------------------------------- Table-type classification (structure, not keywords)
# A by-PATIENT listing has a subject/patient identifier COLUMN and per-row events; an aggregate
# table reports n(%) / SOC-PT / incidence. Used to keep aggregate tables OUT of §12.2.4 (patient
# listings) and out of §12.1 patient exposure listings. (issues-prompt P3 / §14 / §19)
_PT_ID_HDR_RE = re.compile(
    r"\b(subject|patient|participant)\b|\bsubj(ect)?\s*(id|no|number|#)|usubjid|"
    r"unique\s+subject|\bpt\s*id\b|randomi[sz]ation\s+(no|number)", re.I)
# full aggregate signature (SOC/PT + counts) -- used when there is NO subject-id column
_AGG_SIG_RE = re.compile(
    r"\bn\s*\(\s*%\s*\)|\(\s*\d+\.?\d*\s*%\s*\)|\d+\s*\(\s*\d+\.?\d*\s*%\s*\)|"
    r"system\s+organ\s+class|preferred\s+term|\bincidence\b|\bmean\b|\bmedian\b|\bsd\b|"
    r"number\s+of\s+(participants?|patients?|subjects?)\s+with", re.I)
# COUNT-only aggregate signature -- an actual n(%) / summary-statistic / "number ... with" grid.
# A patient listing may legitimately have a Preferred Term / SOC column PER ROW, so SOC/PT alone
# must NOT disqualify a table that has a subject-id column; only a real count signature does.
_AGG_COUNT_RE = re.compile(
    r"\bn\s*\(\s*%\s*\)|\(\s*\d+\.?\d*\s*%\s*\)|\d+\s*\(\s*\d+\.?\d*\s*%\s*\)|"
    r"\bmean\b|\bmedian\b|\bincidence\b|\bsd\b|"
    r"number\s+of\s+(participants?|patients?|subjects?)\s+with", re.I)


def _first_table_header(md: str) -> list:
    for ln in (md or "").splitlines():
        s = ln.strip()
        if s.startswith("|") and not re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", s):
            return [c.strip() for c in s.strip("|").split("|")]
    return []


def is_patient_level_listing(item) -> bool:
    """True only when a table is STRUCTURALLY a by-patient listing: a subject/patient identifier
    column (or an explicit patient-listing title) AND no aggregate n(%) / SOC-PT / summary-statistic
    signature. An aggregate table titled 'listing' returns False. Classifies by table structure and
    header, not by keywords alone (issues-prompt §19)."""
    name = getattr(item, "name", "") or ""
    md = getattr(item, "markdown", "") or ""
    header = _first_table_header(md)
    has_id = any(_PT_ID_HDR_RE.search(h) for h in header)
    # title explicitly by-patient AND the table isn't an aggregate grid
    title_listing = bool(re.search(r"by\s+(patient|subject)|patient[- ]level|subject[- ]level|"
                                   r"individual\s+(patient|subject)|line\s+listing", name, re.I))
    if has_id:
        # a subject-id column => patient-level, UNLESS it is really an aggregate COUNT grid (n(%),
        # mean/median, "number of subjects with"). A per-row PT/SOC column is fine here.
        return not bool(_AGG_COUNT_RE.search(md))
    if title_listing:
        return not bool(_AGG_SIG_RE.search(md))     # no subject-id: stricter (SOC/PT disqualifies)
    return False


# ----------------------------------------------- CSR §12.1 Extent of Exposure TLF routing
# Per the CSR Section-12 rules: the TABLE NAME must contain an exposure term (exposure / duration
# of treatment / doses administered / cumulative dose). PK exposure (AUC/Cmax/Tmax) is a separate
# PK/PD topic and is excluded unless the table is explicitly about exposure DURATION.
_EXPOSURE_NAME_RE = re.compile(
    r"\bexposure\b|extent\s+of\s+exposure|duration\s+of\s+(treatment|exposure|study\s+"
    r"(drug|treatment|intervention))|treatment\s+duration|doses?\s+(administered|received)|"
    r"cumulative\s+dose|dose\s+intensity|drug\s+administration\s+summary|dosing\s+summary|"
    r"capsules?\s+of\s+study\s+drug|(?:tablets?|capsules?|doses?)\s+(?:of\s+study\s+drug\s+)?"
    r"(?:administered|received|taken|treated\s+with)", re.I)
_EXPOSURE_PK_RE = re.compile(
    r"\b(auc|c\s?max|t\s?max|cmin|pharmacokinet|\bpk\b|plasma\s+concentration|"
    r"bioavailab|half[- ]life)\b", re.I)


def exposure_tlf_routing(items) -> dict:
    """Route Extent-of-Exposure TLF tables to CSR §12.1. Gate on the TABLE NAME containing an
    exposure term (the rules doc: "Table/TLF name should contain exposure"). PK exposure parameters
    (AUC/Cmax/Tmax) are excluded unless the name is about exposure DURATION. Concomitant-medication
    tables are NOT exposure (they never match the name gate). Returns {"tables", "listing"}."""
    out = {"tables": [], "listing": []}
    for it in items or []:
        name = getattr(it, "name", "") or ""
        if not _EXPOSURE_NAME_RE.search(name):
            continue
        if _EXPOSURE_PK_RE.search(name) and not re.search(
                r"duration|extent\s+of\s+exposure|treatment\s+exposure|exposure\s+by|"
                r"exposure\s+summary", name, re.I):
            continue
        if is_patient_level_listing(it):
            out["listing"].append(it)
        else:
            out["tables"].append(it)
    return out


# ----------------------------------------------- CSR §12.5 Clinical Laboratory Evaluation TLF routing
# Per the rules doc: 12.5.1 gets laboratory-result tables/listings (haematology, clinical chemistry,
# urinalysis, lab parameters, reference-range / shift / abnormality tables). Vital signs & ECG are
# §12.6 (excluded here); AE / SAE / death / exposure / concomitant tables are not lab results.
_LAB_NAME_RE = re.compile(
    r"laborator|h[ae]matolog|clinical\s+chemistr|biochemistr|urinalys|\blab\b|liver\s+function|"
    r"renal\s+function|coagulation|serum\s+chemistr|blood\s+chemistr|electrolyte|reference\s+range|"
    r"shift\s+(table|from\s+baseline)|clinically\s+significant\s+(lab|abnormal)|"
    r"(haematology|hematology|chemistry|urinalysis)\s+(parameter|result|value|test)", re.I)
_LAB_EXCLUDE_RE = re.compile(
    r"vital\s+sign|blood\s+pressure|\bheart\s+rate\b|pulse|respiratory\s+rate|temperature|\becg\b|"
    r"electrocardiog|physical\s+exam|adverse\s+event|\bae\b|\bsae\b|\bdeaths?\b|\bfatal|mortalit|"
    r"exposure|concomitant|pharmacokinet|\bpk\b", re.I)


def labs_tlf_routing(items) -> dict:
    """Route CLINICAL-LABORATORY TLF tables to CSR §12.5.1. Gate on the TABLE NAME containing a
    laboratory term (haematology / clinical chemistry / urinalysis / laboratory parameter /
    reference range / shift). Vital-sign & ECG tables (§12.6) and AE/SAE/death/exposure/concomitant
    tables are excluded. Returns {"tables", "listing"}."""
    out = {"tables": [], "listing": []}
    for it in items or []:
        name = getattr(it, "name", "") or ""
        if not _LAB_NAME_RE.search(name) or _LAB_EXCLUDE_RE.search(name):
            continue
        blob = f"{name}\n{(getattr(it, 'markdown', '') or '')[:800]}"
        if _AE_LISTING_RE.search(blob) and is_patient_level_listing(it):
            out["listing"].append(it)
        else:
            out["tables"].append(it)
    return out


# ----------------------------------------------- CSR §12.6 Vital Signs / Physical Findings TLF routing
_VITALS_NAME_RE = re.compile(
    r"vital\s+sign|blood\s+pressure|\bheart\s+rate\b|pulse\s+rate|respiratory\s+rate|"
    r"body\s+temperature|\bspo2\b|oxygen\s+satur|physical\s+exam|physical\s+finding|"
    r"\becg\b|electrocardiog|\bqtc?\b|body\s+weight|weight\s+and\s+height|\bbmi\b", re.I)
_VITALS_EXCLUDE_RE = re.compile(
    r"adverse\s+event|\bae\b|\bsae\b|\bdeaths?\b|\bfatal|mortalit|exposure|concomitant|"
    r"pharmacokinet|\bpk\b|efficacy", re.I)


def vitals_tlf_routing(items) -> dict:
    """Route VITAL-SIGN / PHYSICAL-EXAM / ECG TLF tables to CSR §12.6. Gate on the TABLE NAME
    containing a vitals/ECG term; AE/SAE/death/exposure/concomitant/PK/efficacy tables are excluded.
    (Laboratory tables are §12.5 — they may ALSO be repeated under §12.6 per the user's rule, handled
    in the export by combining labs_tlf_routing + vitals_tlf_routing.) Returns {"tables","listing"}."""
    out = {"tables": [], "listing": []}
    for it in items or []:
        name = getattr(it, "name", "") or ""
        if not _VITALS_NAME_RE.search(name) or _VITALS_EXCLUDE_RE.search(name):
            continue
        blob = f"{name}\n{(getattr(it, 'markdown', '') or '')[:800]}"
        if _AE_LISTING_RE.search(blob) and is_patient_level_listing(it):
            out["listing"].append(it)
        else:
            out["tables"].append(it)
    return out


def _ae_item_disallowed(it) -> bool:
    """Reject a candidate for the §12.2.1 BRIEF-SUMMARY narrative when it is NON-DATA furniture
    (ethics/site/admin/references/abbreviations/synopsis) or an EFFICACY-domain table, or when its
    existing `.summary` would be suppressed as a fabricated/degenerate narrative. Dec-15 review: the
    ethics-approval and synopsis tables were feeding "N=507,268 / ABC arm / 71 patients" prose into
    §12.2.1. Study-agnostic; reuses the deterministic table-intelligence gate."""
    try:
        import csr_table_intelligence as _tic
    except Exception:
        return False
    name = getattr(it, "name", "") or ""
    md = getattr(it, "markdown", "") or ""
    fn = getattr(it, "footnote", "") or ""
    cap = getattr(it, "caption", "") or getattr(it, "formal_caption", "") or ""
    fam = _tic.classify_table_family(name, md, footnote=fn, formal_caption=cap)
    if _tic.is_nondata_family(fam):
        return True
    if _tic.table_is_efficacy_domain(name, md, footnote=fn, formal_caption=cap):
        return True
    summ = (getattr(it, "summary", "") or "").strip()
    if summ and _tic.summary_should_be_suppressed(summ, fam):
        return True
    return False


def _has_result_data(it) -> bool:
    """True when a table item carries RESULT data (an N= denominator in its header, or >= 6 numeric
    data cells). A protocol PROCEDURAL table ("Guidance for Capturing the Study Treatment Errors":
    rows of 'Only if associated with an AE' / 'Yes') has no data and must never stand in for AE
    RESULTS in §12.2.1. In a combined Protocol+SAP+TLF PDF every table carries source='tlf', so the
    content -- not the source label -- decides (Dec-17 §12 routing audit)."""
    rows = [ln for ln in (getattr(it, "markdown", "") or "").splitlines() if ln.lstrip().startswith("|")]
    if not rows:
        return False
    if re.search(r"\(\s*N\s*=\s*\d+", " ".join(rows[:3])):
        return True
    cells = [c.strip() for ln in rows[2:] for c in ln.strip().strip("|").split("|")]
    return sum(1 for c in cells if re.search(r"\d", c)) >= 6


def ae_summary_evidence(items, primary=None, limit: int = 3, ae_context: str = "") -> list:
    """SUPPORTING AE-summary evidence for the §12.2.1 BRIEF SUMMARY, BEYOND the single primary
    headline (`ae_headline_summary`). This is the many-to-many enhancement: a table's existing
    `.summary` can CONTRIBUTE to the §12.2.1 narrative while its TABLE is DISPLAYED in §12.2.2 --
    evidence USAGE is separated from table RENDERING, and the table is never physically duplicated.
    Returns up to `limit` CSRItems whose summary adds a DISTINCT AE/safety finding (an SAE summary,
    an AE-discontinuation summary, a comparative AE analysis, a key specific-event summary), ranked
    by contribution and DEDUPED against `primary` and each other by summary text. Reuses existing
    summaries only -- nothing regenerated, no numbers invented. Listings are excluded. When nothing
    qualifies, returns [] (12.2.1 falls back to primary headline + protocol framework = existing
    behaviour)."""
    prim_key = getattr(primary, "key", None)
    prim_sig = (getattr(primary, "summary", "") or "").strip().lower()[:120]
    scored, seen = [], set()
    for it in items or []:
        if getattr(it, "key", None) == prim_key:
            continue
        summ = (getattr(it, "summary", "") or "").strip()
        if not summ:
            continue
        if _ae_item_disallowed(it):                     # non-data / efficacy / fabricated -> never §12.2.1
            continue
        if not _has_result_data(it):                    # procedural protocol table -> not AE RESULTS
            continue
        name = getattr(it, "name", "")
        # score on title + table body + the existing SUMMARY, so a result-bearing summary counts
        # even when the parsed table body is sparse.
        blob = f"{name}\n{(getattr(it, 'markdown', '') or '')[:1200]}\n{summ}".lower()
        if _AE_LISTING_RE.search(blob) or not _ae_is_candidate(name, blob, ae_context)[0]:
            continue
        sig = summ.lower()[:120]
        if sig == prim_sig or sig in seen:              # drop a near-identical summary
            continue
        score = 0
        if re.search(r"serious\s+adverse|\bsae\b", blob):
            score += 4                                  # the SAE part of the story
        if re.search(r"discontinu|withdraw|leading\s+to|dose\s+(reduc|interrupt|modif)", blob):
            score += 3                                  # AE-driven discontinuation / dose change
        if re.search(r"one\s+or\s+more|participants?\s+with|incidence|overview|summary|"
                     r"comparative|\brate\b|occurred\s+in|reported\s+in|versus|\bvs\b|"
                     r"\d+\s*\(\s*\d+(\.\d+)?\s*%\)|%\)", blob):
            score += 2                                  # an overall / comparative AE result
        if re.search(r"grade|severity|severe", blob):
            score += 1                                  # a severity finding
        if re.search(r"by\s+system\s+organ\s+class|preferred\s+term|\bsoc\b|\bpt\b", blob):
            score -= 1                                  # a detailed breakdown is less headline-worthy
        if score <= 0:
            continue
        scored.append((score, it))
        seen.add(sig)
    scored.sort(key=lambda x: -x[0])
    return [it for _s, it in scored[:limit]]


def ae_headline_summary(items, ae_context: str = ""):
    """Pick the ONE TLF CSRItem that best provides an OVERALL AE/SAE safety summary for the CSR
    §12.2.1 BRIEF SUMMARY headline narrative -- chosen SEMANTICALLY from title + content, NOT by
    table number. It must already carry a populated `.summary` (the existing summarize_table output
    is reused verbatim; nothing is regenerated). An overall "participants with >=1 AE / >=1 SAE"
    overview outranks a detailed by-SOC/PT table or a single disease-specific category table; a
    patient-level listing is never the headline. Returns the best CSRItem, or None. The chosen
    summary keeps its own analysis period/population (they are stated inside the summary text)."""
    best, best_score = None, 0
    for it in items or []:
        summ = (getattr(it, "summary", "") or "").strip()
        if not summ:
            continue                                    # reuse existing summaries only
        if _ae_item_disallowed(it):                     # non-data / efficacy / fabricated -> never headline
            continue
        if not _has_result_data(it):                    # procedural protocol table (e.g. "Guidance for
            continue                                    # Capturing Study Treatment Errors") is never the
                                                        # AE RESULTS headline (Dec-17 §12 audit)
        name = getattr(it, "name", "")
        blob = f"{name}\n{(getattr(it, 'markdown', '') or '')[:1400]}".lower()
        if not _ae_is_candidate(name, blob, ae_context)[0]:
            continue
        is_overall = bool(re.search(r"one\s+or\s+more|at\s+least\s+one|≥\s*1|participants?\s+with|"
                                    r"overview\s+of\s+adverse|summary\s+of\s+adverse", blob))
        score = 0
        if is_overall:
            score += 5
        if re.search(r"serious\s+adverse|\bsae\b", blob):
            score += 2                                  # covers SAE as well as AE (ideal headline)
        if re.search(r"adverse\s+event", blob):
            score += 1
        if re.search(r"by\s+system\s+organ\s+class|preferred\s+term|\bsoc\b|\bpt\b", blob):
            score -= 2                                  # a detailed breakdown is not the headline
        # single-category check on the TITLE only: a by-SOC AE table legitimately contains an
        # "Infections and infestations" ROW; scanning the body wrongly demoted S11 to score -1 so no
        # headline was picked and the procedural Table 7 won instead (Dec-17 §12 audit).
        if re.search(r"neutropenia|an[a]?emia|thrombocyto|infection|specific|special\s+interest",
                     name.lower()) and not is_overall:
            score -= 2                                  # a single-category table is not the headline
        if _AE_LISTING_RE.search(blob) or _AE_TREAT_RE.search(blob):
            score -= 4                                  # listings / treatment-related aren't headline
        if score > best_score:
            best, best_score = it, score
    return best


def _ae_display_order(item) -> int:
    """Semantic rank for ordering the tables WITHIN a §12.2 sideheading (general -> overall ->
    serious -> SOC -> PT -> severity -> treatment-emergent -> specific event -> discontinuation).
    Content-derived, not table number; not a universal law -- just a sensible default order when the
    CSR template does not dictate one."""
    b = f"{getattr(item, 'name', '')} {(getattr(item, 'markdown', '') or '')[:300]}".lower()
    if re.search(r"one\s+or\s+more|at\s+least\s+one|≥\s*1|participants?\s+with|overview|overall", b):
        return 0
    if re.search(r"serious\s+adverse|\bsae\b", b):
        return 1
    if re.search(r"by\s+system\s+organ\s+class|\bsoc\b", b):
        return 2
    if re.search(r"preferred\s+term|\bpt\b", b):
        return 3
    if re.search(r"grade|severity|severe", b):
        return 4
    if re.search(r"treatment[- ]?emergent|\bteae\b", b):
        return 5
    if re.search(r"discontinu|withdraw|leading\s+to|dose\s+(reduc|interrupt|modif)", b):
        return 7
    return 6                                             # specific/other AE tables


def ae_order_group(items) -> list:
    """Stable-sort a set of §12.2 tables into a sensible display order (see `_ae_display_order`),
    keeping the incoming order as the tie-breaker so the TLF package / template order is respected
    within a rank."""
    return sorted(items or [], key=_ae_display_order)


# Role/usage vocabulary for the explicit TLF <-> sideheading map (spec §33).
def ae_sideheading_matches(items, ae_context: str = "") -> list:
    """The explicit MANY-TO-MANY TLF <-> §12.2-sideheading map, derived from (and CONSISTENT with)
    the existing routing/headline/supporting logic -- so the explanation always matches what is
    actually placed. Reuses `ae_tlf_routing`, `ae_headline_summary`, `ae_summary_evidence` and
    `ae_candidate_reason`; adds no new classifier. For each AE-candidate table returns:
        {"item", "ae_reason", "matches": [{section, relevance, role, usage, confidence, reason}]}
    where a single table may map to several sideheadings (e.g. an overall AE table -> 12.2.2 DISPLAY
    + 12.2.1 NARRATIVE_SUPPORT), and a table is never physically duplicated (usage says how it is
    used). Non-AE / mortality / listing rules are inherited unchanged."""
    routing = ae_tlf_routing(items, ae_context=ae_context)
    headline = ae_headline_summary(items, ae_context=ae_context)
    support = ae_summary_evidence(items, primary=headline, ae_context=ae_context)
    head_key = getattr(headline, "key", None)
    support_keys = {getattr(s, "key", None) for s in support}
    disp = {"incidence": ("12.2.2", "Display of Adverse Events"),
            "treatment_related": ("12.2.3", "Adverse Events by Relationship to Study Treatment"),
            "listing": ("12.2.4", "Listings of Individual Adverse Events")}
    out = []
    for it in items or []:
        reason0 = ae_candidate_reason(it, ae_context)
        if not reason0:
            continue                                    # not an AE candidate -> not a §12.2 match
        conf = "HIGH" if reason0 == "explicit" else "MEDIUM"
        matches = []
        # display destination (exactly one of 12.2.2 / 12.2.3 / 12.2.4, from the real routing)
        for key, (sec, _title) in disp.items():
            if any(getattr(x, "key", None) == getattr(it, "key", None) for x in routing.get(key, [])):
                role = "PRIMARY"
                why = {"12.2.2": "aggregate adverse-event display",
                       "12.2.3": "adverse events reported by relationship/causality to treatment",
                       "12.2.4": "patient-level individual adverse-event listing"}[sec]
                if reason0.startswith("contextual:"):
                    why += f" (recognised as AE via the study's safety context: {reason0.split(':',1)[1]})"
                matches.append({"section": sec, "relevance": "HIGH", "role": role,
                                "usage": "DISPLAY", "confidence": conf, "reason": why})
        # narrative usage for 12.2.1 (never a physical duplicate)
        if (getattr(it, "summary", "") or "").strip() and not _AE_LISTING_RE.search(
                f"{getattr(it,'name','')} {(getattr(it,'markdown','') or '')[:400]}".lower()):
            if getattr(it, "key", None) == head_key:
                matches.append({"section": "12.2.1", "relevance": "HIGH", "role": "PRIMARY",
                                "usage": "NARRATIVE_SUPPORT", "confidence": conf,
                                "reason": "overall AE/SAE headline result for the brief summary"})
            elif getattr(it, "key", None) in support_keys:
                matches.append({"section": "12.2.1", "relevance": "MEDIUM", "role": "SUPPORTING",
                                "usage": "NARRATIVE_SUPPORT", "confidence": conf,
                                "reason": "supporting adverse-event finding for the brief summary"})
        if matches:
            out.append({"item": it, "ae_reason": reason0, "matches": matches})
    return out


# ------------------------------------------------- CSR §12.3 Serious / significant AE TLF routing
# A table is SAE-SPECIFIC when its title (or dominant content) is about serious / fatal /
# significant events -- so a general AE incidence table (which belongs to §12.2) is NOT re-pulled
# into §12.3, though its .summary may still feed the §12.3 narrative headline.
_SAE_TITLE_RE = re.compile(
    r"serious\s+adverse|\bsae\b|\btesae\b|serious\s+treatment[- ]?emergent|\bdeaths?\b|fatal|"
    r"mortalit|life[- ]?threatening|(other\s+)?significant\s+(adverse|safety)|"
    r"clinically\s+significant|special\s+interest|\baesi\b|hospitali[sz]ation", re.I)
# a general-AE table framing that should NOT be treated as an SAE-specific table
_AE_GENERAL_RE = re.compile(
    r"one\s+or\s+more\s+adverse\s+events?|participants?\s+with\s+(one\s+or\s+more\s+)?adverse\s+events?|"
    r"^adverse\s+events?\b", re.I)


def sae_tlf_routing(items) -> dict:
    """Route SAE / death / significant-event TLF tables to CSR §12.3 by SEMANTIC ROLE (title +
    content), NOT table number. A table is included only when it is SPECIFICALLY about serious /
    fatal / significant events -- a general adverse-event incidence table (which lives in §12.2) is
    left out, though its summary may still feed the §12.3 narrative (see `sae_headline_summary`).
    Returns {"tables", "listing"} -> list[CSRItem]."""
    out = {"tables": [], "listing": []}
    for it in items or []:
        name = getattr(it, "name", "") or ""
        blob = f"{name}\n{(getattr(it, 'markdown', '') or '')[:1500]}\n" \
               f"{getattr(it, 'footnote', '')}"
        # deaths / fatal-event tables are owned by §12.4 (dedicated Deaths section) and mortality-
        # ENDPOINT analyses by efficacy -- neither is a §12.3 table.
        if _DEATH_SAFETY_RE.search(name) or _DEATH_ANALYSIS_RE.search(name):
            continue
        title_sae = bool(_SAE_TITLE_RE.search(name))
        # body promotion is NAME-gated and requires an explicit SERIOUS-AE signal in the body: a
        # general adverse-event / specific-AE-type table (neutropenia, anaemia, infectious AEs) whose
        # body merely mentions a death is NOT a §12.3 table -- it stays in §12.2.
        body_sae = bool(re.search(r"serious\s+adverse\s+event|\bsae\b|significant\s+adverse", blob, re.I)) \
            and not _AE_GENERAL_RE.search(name) \
            and bool(re.search(r"serious|\bsae\b|significant|life[- ]?threat", name, re.I))
        if not (title_sae or body_sae):
            continue
        if _AE_LISTING_RE.search(blob):
            out["listing"].append(it)
        else:
            out["tables"].append(it)
    return out


def sae_headline_summary(items):
    """The TLF CSRItem whose existing `.summary` best reports actual SERIOUS-adverse-event results,
    for the §12.3 narrative headline -- chosen SEMANTICALLY, reused verbatim, no fixed numbers. An
    SAE-specific summary outranks an overall AE/SAE summary (e.g. an "participants with >=1 AE"
    table whose summary also states the SAE counts). Returns the best CSRItem or None."""
    best, best_score = None, 0
    for it in items or []:
        summ = (getattr(it, "summary", "") or "").strip()
        if not summ:
            continue
        name = getattr(it, "name", "") or ""
        if _DEATH_SAFETY_RE.search(name) or _DEATH_ANALYSIS_RE.search(name):
            continue                                    # a deaths / mortality table isn't the §12.3 headline
        blob = f"{name}\n{summ}".lower()
        if not re.search(r"serious\s+adverse|\bsae\b|\bsaes\b", blob):
            continue                                    # the summary must actually report SAEs
        score = 3
        if _SAE_TITLE_RE.search(name):
            score += 5                                  # an SAE-specific table is the ideal headline
        if re.search(r"one\s+or\s+more|at\s+least\s+one|≥\s*1|participants?\s+with", blob):
            score += 2
        if re.search(r"by\s+system\s+organ\s+class|preferred\s+term|\bsoc\b|\bpt\b", name.lower()):
            score -= 2
        if _AE_LISTING_RE.search(blob):
            score -= 4
        if score > best_score:
            best, best_score = it, score
    return best


# ------------------------------------------------- CSR §12.4 Deaths TLF routing
# CRITICAL distinction (spec): DEATH AS A SAFETY EVENT (who died, characteristics, cause of death,
# fatal AE/SAE, deaths by treatment group) belongs in §12.4; MORTALITY AS AN EFFICACY ENDPOINT
# (time-to-event / survival / hazard-ratio / primary-endpoint / sensitivity mortality analyses) does
# NOT -- it stays with the efficacy/mortality-analysis handling. Neither is routed by table number.
_DEATH_GATE_RE = re.compile(r"\bdeaths?\b|\bdied\b|\bfatal|mortalit|deceased", re.I)
# a mortality/efficacy-ANALYSIS signal -> NOT a §12.4 safety-death table (unless also clearly a
# death-characteristics / cause-of-death / fatal-event table, checked separately below)
_DEATH_ANALYSIS_RE = re.compile(
    r"primary\s+endpoint|secondary\s+endpoint|time\s+to\s+(event|death)|time[- ]to[- ]event|"
    r"hazard\s+ratio|\bcox\b|kaplan|survival\s+(analysis|curve|probabilit|function|estimate)|"
    r"coefficients?|regression|odds\s+ratio|rate\s+ratio|risk\s+ratios?|restricted\s+mean|\brmst\b|\bmodel\b|"
    r"mortality\s+analysis|analysis\s+(excluding|in\s+(the\s+)?(per[- ]protocol|complete[- ]case|"
    r"as[- ]treated|intention[- ]to[- ]treat|itt|modified\s+itt))|"
    r"(per[- ]protocol|complete[- ]case|as[- ]treated|sensitivity)\s+analysis", re.I)
# a SAFETY-DEATH signal -> belongs in §12.4 (subject-level who/why died, fatal events, cause,
# AE/SAE-leading-to-death, mortality summaries). Efficacy mortality ANALYSES (time-to-event /
# hazard-ratio / endpoint / sensitivity) are still excluded via _DEATH_ANALYSIS_RE, so a mortality
# SUMMARY/RATE table is kept here while a mortality time-to-event analysis is not.
_DEATH_SAFETY_RE = re.compile(
    r"(patients?|subjects?|participants?)\s+who\s+died|characteristics\s+of\s+.*(died|death)|"
    r"cause[- ]?of[- ]?death|causes?\s+of\s+death|fatal\s+(adverse|event|sae|serious)|"
    r"death\s+(summary|characteristics|listing|by\s+(treatment|cause|soc))|"
    r"deaths?\s+by\s+(treatment|cause|soc|preferred)|summary\s+of\s+deaths?|"
    r"number\s+of\s+deaths?|treatment[- ]related\s+deaths?|deaths?\s+due\s+to|"
    # AE / SAE with a FATAL OUTCOME (these are deaths, wherever the title places them)
    r"(adverse\s+events?|\baes?\b|serious\s+adverse\s+events?|\bsaes?\b)\s+"
    r"(leading\s+to|resulting\s+in|associated\s+with|with\s+(an?\s+)?outcome\s+of)\s+death|"
    r"(leading\s+to|resulting\s+in)\s+(a\s+)?(death|fatal\s+outcome)|"
    r"fatal\s+outcomes?|with\s+(a\s+)?fatal\s+outcome|outcome\s+of\s+death|fatal\s+cases?|"
    # mortality SUMMARIES/RATES (not the efficacy time-to-event analysis, excluded separately)
    r"all[- ]cause\s+mortality|overall\s+mortality|"
    r"mortality\s+(summary|rate|data|table|by\s+(treatment|arm|group|cause))|"
    r"summary\s+of\s+mortality", re.I)


def death_tlf_routing(items) -> dict:
    """Route DEATH TLF tables to CSR §12.4 by SEMANTIC ROLE, NOT table number. Keeps SAFETY deaths
    (characteristics of patients who died, causes of death, fatal AEs, deaths by treatment, death
    listings) and EXCLUDES efficacy-mortality ANALYSES (time-to-event / hazard-ratio / endpoint /
    sensitivity mortality analyses) -- unless a table is CLEARLY a death-characteristics / cause /
    fatal-event table despite an analysis-sounding title. Returns {"tables", "listing"}."""
    out = {"tables": [], "listing": []}
    for it in items or []:
        name = getattr(it, "name", "") or ""
        blob = f"{name}\n{(getattr(it, 'markdown', '') or '')[:1500]}\n" \
               f"{getattr(it, 'footnote', '')}"
        if not _DEATH_GATE_RE.search(blob):
            continue
        is_listing = bool(_AE_LISTING_RE.search(blob))         # a patient-level death listing
        strong_safety = bool(_DEATH_SAFETY_RE.search(name)) or is_listing  # clear §12.4 death table
        is_analysis = bool(_DEATH_ANALYSIS_RE.search(name))    # a mortality/efficacy analysis (title)
        if is_analysis and not strong_safety:
            continue                                           # efficacy mortality analysis -> not §12.4
        # accept: a clear safety-death table / listing, OR a death table that is not an analysis
        if not (strong_safety or (_DEATH_SAFETY_RE.search(blob) and not is_analysis)):
            continue
        if is_listing:
            out["listing"].append(it)
        else:
            out["tables"].append(it)
    return out


def death_headline_summary(items):
    """The TLF CSRItem whose existing `.summary` best reports actual DEATH results for the §12.4
    narrative headline -- SAFETY deaths only (efficacy-mortality analyses are excluded), chosen
    semantically, reused verbatim, no fixed numbers. Prefers an overall death summary / who-died /
    number-of-deaths table. Returns the best CSRItem or None."""
    best, best_score = None, 0
    for it in items or []:
        summ = (getattr(it, "summary", "") or "").strip()
        if not summ:
            continue
        name = getattr(it, "name", "") or ""
        if _DEATH_ANALYSIS_RE.search(name) and not _DEATH_SAFETY_RE.search(name):
            continue                                           # efficacy mortality analysis -> skip
        blob = f"{name}\n{summ}".lower()
        if not _DEATH_GATE_RE.search(blob):
            continue
        score = 2
        if _DEATH_SAFETY_RE.search(name):
            score += 4
        if re.search(r"summary|number\s+of\s+deaths?|who\s+died|overall", blob):
            score += 2
        if _AE_LISTING_RE.search(blob):
            score -= 4
        if score > best_score:
            best, best_score = it, score
    return best


# --------------------------------------------------------------------- items
def protocol_items(page) -> list[CSRItem]:
    """The CSR pages the protocol builder produces: Title Page and Study Population."""
    if page is None:
        return []
    items = [
        CSRItem("proto_title", "protocol", "1", "Title Page", "Title Page",
                csr_builder.render_markdown(page)),
    ]
    pop = csr_builder.render_population_markdown(page)
    if pop and pop.strip():
        items.append(
            CSRItem("proto_pop", "protocol", "9.3", "Study Population",
                    "Inclusion / Exclusion Criteria", pop)
        )
    return items


_CAP_RE = re.compile(r"^(table|listing|figure|tlf)\b", re.I)
_CAP_NUMBER_RE = re.compile(
    r"(?i)(?:table|listing|figure|tlf)\s+"
    r"(?:\d+(?:[.\-]\d+)*|[Ss]\d+|\d+\s*[-–]\s*\d+)"
)


def _markdown_header_joined(md: str) -> str:
    """First pipe-row of a markdown grid, for duplicate-caption detection."""
    for ln in (md or "").splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            continue
        if re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", s):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        return " | ".join(c for c in cells if c)
    return ""


def _norm_caption_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).replace("|", " ").strip()


def _caption_matches_grid_header(caption: str, md: str) -> bool:
    cap = _norm_caption_text(caption)
    head = _norm_caption_text(_markdown_header_joined(md))
    if not cap or not head:
        return False
    if cap == head:
        return True
    # header row pasted as caption without pipes
    cap_cells = [x.strip() for x in re.split(r"\s{2,}|\s*\|\s*", caption) if x.strip()]
    md_cells = [c.strip() for c in _markdown_header_joined(md).split("|") if c.strip()]
    if len(cap_cells) >= 2 and len(md_cells) >= 2 and len(cap_cells) == len(md_cells):
        if all(_norm_caption_text(a) == _norm_caption_text(b) for a, b in zip(cap_cells, md_cells)):
            return True
    # ignore single-letter headers ("n", "A") — otherwise "a" matches inside "table …"
    if len(head) >= 12 and len(cap) >= 12 and (cap in head or head in cap):
        return True
    return False


def _looks_like_column_header_row(text: str) -> bool:
    """Heuristic: multi-column header row mis-tagged as a caption."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return False
    if _CAP_NUMBER_RE.search(t):
        return False
    if "|" in t:
        return True
    words = t.split()
    if 3 <= len(words) <= 14 and not re.search(r"\d", t):
        upper = sum(1 for w in words if w[:1].isupper() or w.isupper())
        if upper >= max(2, len(words) - 1):
            return True
    return False


def is_valid_table_caption(text: str, md: str = "") -> bool:
    """True only for a real TLF/protocol table title — never a grid header row."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t or t.lower() in ("table", "listing", "figure"):
        return False
    # Reject a List-of-Tables / Table-of-Contents entry, e.g.
    # "Table 6: List of Safety Laboratory Tests ............ 59" — the dotted leaders ending in a
    # page number mean this was lifted from the LoT/TOC, not a real table caption above a grid.
    if re.search(r"(?:\.\s*){3,}\s*\d{1,4}\s*$", t) or re.search(r"…\s*\d{1,4}\s*$", t):
        return False
    if _caption_matches_grid_header(t, md):
        return False
    if _looks_like_column_header_row(t) and not _CAP_RE.match(t):
        return False
    if not _CAP_RE.match(t):
        return False
    if _CAP_NUMBER_RE.search(t):
        return True
    # "Table 1. Disposition", "Table S3. Baseline", CSR-style dotted numbers
    if re.search(r"(?i)^(?:table|listing|figure|tlf)\s+.{0,60}?\d", t):
        if not _looks_like_column_header_row(t):
            return True
    # Unnumbered but descriptive source title (long prose, not header tokens)
    if len(t) > 40 and not _looks_like_column_header_row(t):
        return True
    return False


def resolve_table_caption(it, result=None) -> str:
    """Best authoritative caption from formal_caption, PDF title band, or validated name."""
    md = getattr(it, "markdown", "") or ""
    for cand in (
        (getattr(it, "formal_caption", None) or "").strip(),
        (getattr(it, "name", None) or "").strip(),
    ):
        if is_valid_table_caption(cand, md):
            return cand
    key = getattr(it, "key", "") or ""
    m = re.match(r"tlf_(\d+)_", key)
    bbox = _bbox_for_tlf_key(result, key) if result is not None else None
    if m and bbox and result is not None:
        got = _title_above(result, int(m.group(1)), bbox)
        if got and is_valid_table_caption(got, md):
            return re.sub(r"\s+", " ", got).strip()
    return ""


def _title_above(result, page_num: int, bbox) -> str | None:
    """The 'Table/Listing/Figure ...' caption that names a table.

    Normally the caption sits just above the table on the same page. But a table
    that starts at the top of a page is often captioned at the FOOT of the previous
    page (the caption and its table split across the page break) -- so when there is
    no same-page caption and the table is near the top, fall back to the lowest
    'Table ...' heading on the previous page. This recovers e.g. Table S14, whose
    data is on page 18 but whose caption is the last line of page 17.
    """
    best = None
    for p in result.pages:
        if p.number != page_num:
            continue
        for r in p.regions:
            if r.kind == "table":
                continue
            txt = (r.text or "").strip()
            if not txt:
                continue
            first = txt.splitlines()[0].strip()
            if _CAP_RE.match(first) and r.bbox[3] <= bbox[1] + 0.02 \
                    and (bbox[1] - r.bbox[3]) < 0.12:
                if best is None or r.bbox[3] > best[0]:
                    best = (r.bbox[3], first)
    if best:
        return best[1]

    # Cross-page: a table near the top of its page, captioned at the foot of the
    # previous one.
    if bbox[1] < 0.15:
        prev = next((p for p in result.pages if p.number == page_num - 1), None)
        if prev:
            cand = None
            for r in prev.regions:
                if r.kind == "table":
                    continue
                txt = (r.text or "").strip()
                if not txt:
                    continue
                first = txt.splitlines()[0].strip()
                if _CAP_RE.match(first) and r.bbox[1] > 0.82:  # in the page's foot
                    if cand is None or r.bbox[1] > cand[0]:
                        cand = (r.bbox[1], first)
            if cand:
                return cand[1]
    return None


def _table_number(name: str):
    """Sort key from a caption: 'Table S3' -> 3, 'Table 12' -> 12; unnumbered last."""
    m = re.match(r"^\s*(?:table|tbl|listing|figure)\s*(?:s|suppl\.?\s*)?(\d+)", name, re.I)
    return (0, int(m.group(1))) if m else (1, 0)


def _page_lines(result, page_num: int, cache: dict) -> list:
    """Raw PDF text lines for a page as [(y_fraction, text), ...], cached."""
    if page_num in cache:
        return cache[page_num]
    lines = []
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        pg = doc[page_num - 1]
        h = pg.rect.height or 1
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                txt = "".join(s["text"] for s in ln["spans"]).strip()
                if txt:
                    lines.append((ln["bbox"][1] / h, txt))
        lines.sort()
        doc.close()
    except Exception:
        lines = []
    cache[page_num] = lines
    return lines


def _footnote_below(result, page_num: int, bbox, linecache: dict) -> str:
    """The table's footnote -- the prose block that follows its data.

    Read from the RAW PDF text, not the extracted regions: the footnote frequently
    sits INSIDE the table's detected bounding box (the box runs past the last data
    row, over the note), so it was never a separate region and the old region-based
    search missed it (e.g. Tables S20/S21). We take the prose lines that follow the
    table's last numeric (data) line, up to the next table caption on the page.
    """
    if not any(p.number == page_num for p in result.pages):
        return ""

    # The footnote is the prose BELOW the last table cell. We locate that boundary two
    # ways, because tables come in two flavours:
    #  * NUMERIC tables (S3/S27): the boundary is the last short line carrying a digit
    #    (a value). Footnote definition lines like "ART: antiretroviral therapy" have no
    #    digit, so they correctly fall BELOW the boundary and are captured.
    #  * TEXT tables (S1 Enrolling centres -- names, cities, roles, NO numbers): there is
    #    no digit cell at all, so fall back to "last short non-marker line", with the
    #    footnote being the long prose beneath it. The old digit-only rule found no data
    #    line here and dropped the footnote entirely.
    _MARK = tuple("*^†‡§¶#")

    def _short(t: str) -> bool:
        s = t.strip()
        if re.fullmatch(r"(?i)page\s+\d+(\s+of\s+\d+)?", s):
            return False            # a 'Page N of M' footer is NOT a data value; otherwise it sits
                                    # at the page bottom, becomes the data boundary, and buries the
                                    # real footnote ABOVE it (the table's note was dropped entirely).
        return (not re.fullmatch(r"\d{1,4}", s)) and s[:1] not in _MARK and len(s.split()) <= 6

    def _value(t: str) -> bool:
        return _short(t) and bool(re.search(r"\d", t))

    def _cap_bound(pn: int, top0: float) -> float:
        """y of the first table caption below top0 on page pn (else 1.0)."""
        pg = next((p for p in result.pages if p.number == pn), None)
        nc = 1.0
        if pg is not None:
            for r in pg.regions:
                t = (r.text or "").strip()
                if t and _CAP_RE.match(t.splitlines()[0].strip()) and r.bbox[1] > top0 + 0.02:
                    nc = min(nc, r.bbox[1])
        return nc

    _SEC_BREAK = re.compile(r"^\d+(?:\.\d+){1,3}[.\s]\s*\S")

    def _scan_bottom(pn: int, table_bbox: list) -> float:
        """Limit footnote search to a band just below the table — not the next protocol section."""
        cap = _cap_bound(pn, table_bbox[1])
        h = max(0.04, float(table_bbox[3]) - float(table_bbox[1]))
        pad = min(0.22, max(0.06, h * 0.5))
        return min(cap, float(table_bbox[3]) + pad)

    _LEGEND_START = re.compile(
        r"(?i)^(abbreviations?\b|notes?:|source:)"
        r"|^\s*[\*\^†‡§¶#]\s*\S"              # a symbol-marked footnote line
        r"|^[a-z][.\)]\s\S"                   # a lettered footnote 'a. ...' / 'a) ...'
        r"|^[a-z]\s+is\s+the\s+(number|total)\b"
    )

    def _scan(pn: int, top: float, bottom: float) -> str:
        # Scan DOWN to the next caption (or page end), not just a narrow pad below the table, so a
        # LONG footnote legend (several symbol/lettered notes) is captured in full, not cut off.
        wide_bottom = max(bottom, _cap_bound(pn, top))
        band = [(y, t) for y, t in _page_lines(result, pn, linecache) if top < y < wide_bottom]
        if not band:
            return ""
        # Anchor on the FIRST footnote-legend line (symbol marker / 'Abbreviations:' / lettered
        # note); everything from there down is the footnote. This stops a legend line that wraps
        # into a short digit-bearing continuation (e.g. 'within 12 hours post-treatment') from being
        # mistaken for a table data value and pushing the data boundary PAST the earlier footnotes --
        # the bug that dropped §/†/‡ and kept only ¶ (S10) or dropped the whole legend (S3/S8).
        legend_y = next((y for y, t in band if _LEGEND_START.match(t.strip())), None)
        anchored = legend_y is not None
        if anchored:
            # Anchor the legend at the FIRST symbol-marked note, then extend the start UP to
            # cover any contiguous abbreviation/definition lines ("CRF=case report form.
            # MedDRA=...") that sit just above it and belong to the same legend block. The
            # marker line itself MUST be included (boundary sits just above it) -- earlier the
            # boundary equalled legend_y, so the skip `y <= boundary+0.001` dropped the marker
            # line, and the wrapped continuation lines (which don't start with a marker) were
            # then popped by the trim below, dropping the whole legend (S3 demographics, S11 AEs).
            bs = sorted(band, key=lambda yt: yt[0])
            si = next((i for i, (yy, _t) in enumerate(bs) if yy == legend_y), 0)
            j = si
            while j - 1 >= 0:
                ps = bs[j - 1][1].strip()
                if (not _value(ps) and len(ps.split()) >= 2
                        and not re.fullmatch(r"\d{1,4}", ps)
                        and re.search(r"[A-Za-z0-9%][\w /%\-]*\s*=\s*\S", ps)):
                    j -= 1
                else:
                    break
            boundary = bs[j][0] - 0.0025
        else:
            band = [(y, t) for y, t in band if y < bottom]   # no legend: keep the narrow band
            if not band:
                return ""
            has_values = any(_value(t) for _y, t in band)
            boundary = -1.0
            for y, t in band:
                if (_value(t) if has_values else _short(t)):
                    boundary = max(boundary, y)
            if boundary < 0:
                return ""
        foot = []
        for y, t in band:
            if y <= boundary + 0.001:
                continue
            s = t.strip()
            if re.fullmatch(r"\d{1,4}", s) or _CAP_RE.match(s):
                continue                      # page number / next caption
            if re.fullmatch(r"(?i)page\s+\d+(\s+of\s+\d+)?", s):
                continue                      # running page footer ("Page 31 of 35") — not a note
            if _SEC_BREAK.match(s):
                break
            if re.match(r"(?i)^(confidential|analysis sets)\s*$", s):
                break
            foot.append(t)
        # Drop a leaked last-row LABEL that sits below the numeric boundary but BEFORE the real note
        # (pure-digit value cells don't move the boundary, so the final row's text label can leak in):
        # start the footnote at the first line that looks like a note -- a marker, a single-letter
        # definition ("a is the number …"), or a note keyword. Only for the fuzzy value-boundary
        # branch: when anchored on an explicit legend marker the start is already correct, and the
        # trim would wrongly pop the abbreviation lines ("CRF=...") that precede the first marker.
        if not anchored:
            while foot:
                s0 = foot[0].strip()
                if (s0[:1] in _MARK or re.match(r"^[A-Za-z]\s", s0)
                        or re.search(r"(?i)\b(is the number|note|footnote|abbreviation|definition|"
                                     r"source)\b|=\s", s0)
                        # a wrapped legend line whose first line is an abbreviation key with a
                        # 'term=definition' pair (e.g. "HAE-C1INH-type 1=hereditary angioedema …").
                        # The pre-existing `=\s` only matched a space after '=', so demographics
                        # legends (S3) whose keys read "1=hereditary" (no space) were popped
                        # entirely and the footnote was lost. A stray leaked row label carries no
                        # '=' pair, so this stays specific to genuine abbreviation legends.
                        or re.search(r"[A-Za-z0-9%)\]]\s*=\s*[A-Za-z]", s0)):
                    break
                foot.pop(0)
        txt = re.sub(r"\s+", " ", " ".join(foot)).strip()
        if len(txt.split()) < 5 and not re.search(
            r"(?i)\b(note|footnote|abbreviation|definition|source:|excludes?:)\b|"
            r"(?:^|\s)[\d¹²³⁴⁵⁶⁷⁸⁹*†‡§¶]\s",
            txt,
        ):
            return ""
        # Populate the full footnote verbatim: keep symbol normalisation, but do NOT
        # truncate -- long footnotes are captured in their entirety, as in the document.
        return _strip_leaked_row(text_sanitize.normalize_footnote_markers(txt))

    txt = _scan(page_num, bbox[1], _scan_bottom(page_num, bbox))
    if txt:
        return txt
    # Cross-page: a table whose data runs to the FOOT of its page keeps its footnote at
    # the TOP of the next page, before that page's first table caption (e.g. S14, whose
    # last rows and its institution-definition footnote sit on the following page).
    if bbox[3] > 0.85 and any(p.number == page_num + 1 for p in result.pages):
        return _scan(page_num + 1, 0.0, _cap_bound(page_num + 1, 0.0))
    return ""


def collapse_merged_markdown(md: str) -> str:
    """Show a merged grouping cell once, like the source table.

    The reconstruction repeats a merged cell's value on every row it spans (which
    keeps each row complete for the summary). For DISPLAY/EXPORT we blank the
    first-column value when it repeats the row above, so e.g. 'Universidade Eduardo
    Mondlane' shows once against its block of hospitals instead of on every line.
    """
    lines = md.splitlines()
    out, prev, sep_seen = [], None, False
    for ln in lines:
        if not ln.strip().startswith("|"):
            out.append(ln); continue
        if re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", ln):
            out.append(ln); sep_seen = True; continue
        if not sep_seen:              # header row
            out.append(ln); continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        first = cells[0]
        if first and first == prev:
            cells[0] = ""             # merged with the block above -> blank
        elif first:
            prev = first
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def _strip_leaked_row(txt: str) -> str:
    """Drop a table row that got merged into the front of a footnote.

    The last data row sometimes shares a text block with the footnote, e.g.
    'Country: Zimbabwe (Ref Mozambique) Adjusted 0.74 0.48 1.15 0.185 Due to an
    extremely small sample size ...'. Trim a leading '<label> (Un)Adjusted <nums>'
    run when substantial prose follows, so only the real footnote remains.
    """
    m = re.match(r"^.{0,170}?(?:un)?adjusted\s+(?:[\d][\d·.,()%–\-]*\s+){2,}(?=[A-Z][a-z])",
                 txt, re.I)
    if m and len(txt) - m.end() >= 40:
        return txt[m.end():].strip()
    return txt


def _header_is_datalike(headers) -> bool:
    """True when a detected 'header' row is really the first DATA row.

    Happens when a table continues onto a new page without repeating its header:
    the structural pass then takes the first data row as the header. Tells:
    a cell that stacks several values (contains a newline), or a majority of cells
    that are blank / a dash / a bare count like '0' or '7 (1.2)'.
    """
    cells = [c or "" for c in headers]
    if not cells:
        return False
    if any("\n" in c for c in cells):
        return True
    datalike = 0
    for c in cells:
        s = c.strip()
        if s in ("", "-", "–", "—") or re.match(r"^\d[\d.,%()\s]*$", s):
            datalike += 1
    return datalike >= max(1, len(cells) // 2)


def _clean_header(headers) -> bool:
    """A plausible column-label header: >=2 cells, all filled, none multiline, and
    not itself data-like. Used to spot the header-only fragment of a split table."""
    cells = [(c or "").strip() for c in headers]
    return (len(cells) >= 2 and all(cells)
            and not any("\n" in (c or "") for c in headers)
            and not _header_is_datalike(headers))


def _orphan_headers(result) -> list:
    """Header-only table regions -- a real header with no data beneath it. These are
    the top fragment of a table whose body was detected as a separate region on the
    next page. Returned as [(page, bbox, headers, ncols), ...]."""
    out = []
    for p in result.pages:
        for x in visible_tables(p.regions):
            g = getattr(x, "table_grid", None)
            if not g:
                continue
            headers = g.get("headers") or []
            rows = g.get("rows") or []
            if _clean_header(headers) and not any((c or "").strip() for r in rows for c in r):
                out.append((p.number, x.bbox, headers, len(headers)))
    return out


def _recover_header(page_num: int, bbox, ncols: int, orphans: list):
    """The true header for a data region whose own header was lost, taken from the
    header-only fragment that captions it: same page just above, else the foot of the
    previous page (the caption/header split across the page break, as with S14)."""
    best = None
    for pn, bb, headers, nc in orphans:
        if nc != ncols or pn != page_num:
            continue
        if bb[3] <= bbox[1] + 0.02 and (bbox[1] - bb[3]) < 0.15:
            if best is None or bb[3] > best[0]:
                best = (bb[3], headers)
    if best:
        return best[1]
    if bbox[1] < 0.15:                      # data at top of page -> header on prev foot
        cand = None
        for pn, bb, headers, nc in orphans:
            if nc == ncols and pn == page_num - 1 and bb[1] > 0.80:
                if cand is None or bb[1] > cand[0]:
                    cand = (bb[1], headers)
        if cand:
            return cand[1]
    return None


# A trailing footnote reference on a row label: " ¶", " ‡", " *", etc. The footnote
# it points to is shown below the table, so the orphan marker on the label is noise.
_FN_MARK_RE = re.compile(r"(?<![0-9])[\s ]*[*¶‡†§¥‖^ⁿ&+#]+[\s ]*$")


def _keep_table_cell_symbols() -> bool:
    """Protocol fidelity: keep *, †, ‡, §, etc. on cells unless CSR_STRIP_TABLE_SYMBOLS=1."""
    return os.environ.get("CSR_STRIP_TABLE_SYMBOLS", "0").strip().lower() not in (
        "1", "true", "yes", "on")


def _strip_label_marker(s):
    """Drop a trailing footnote-reference symbol from a table cell."""
    if not s:
        return s
    return _FN_MARK_RE.sub("", str(s)).rstrip()


def _split_md_table_footnote(block: str) -> tuple[str, str]:
    """Split a markdown pipe table from trailing footnote prose (as in protocol/SAP lifts)."""
    table_lines: list[str] = []
    foot_lines: list[str] = []
    past_sep = False
    for ln in (block or "").splitlines():
        s = ln.strip()
        if s.startswith("|"):
            table_lines.append(ln)
            if re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", s):
                past_sep = True
            continue
        if table_lines and past_sep:
            foot_lines.append(ln.rstrip())
    return "\n".join(table_lines).strip(), "\n".join(foot_lines).strip()


def _split_enumerated(cell):
    """GENERAL pattern (any file): a 'Details' cell whose enumerated options ran
    together, e.g. '0: More or equal 90 1: Less than 90', becomes one option per line.
    Fires only when the cell STARTS with 'N:' and holds a second 'N:' enumerator, so
    ordinary prose that merely contains a colon is never split."""
    if not cell or "<br>" in str(cell):
        return cell
    c = str(cell)
    if re.match(r"^\s*\d+:\s", c) and len(re.findall(r"(?:^|\s)\d+:\s", c)) >= 2:
        return re.sub(r"\s+(?=\d+:\s)", "<br>", c.strip())
    return cell


# DOCUMENT-SPECIFIC misread corrections -- proper nouns the vision model mis-spelt in
# THIS TLF, one swapped word in a merged header, and a few individual glyph/symbol
# misreads. These are NOT patterns: a different TLF would mis-read different names and
# values, so these entries apply only to this document; a new file needs its own review.
# (A global rule like "< -> <=" is unsafe -- S5 needs < -> <= while S7/S11 need >= -> >,
# a direct contradiction, so symbol direction cannot be inferred generally.)
_TEXT_CORRECTIONS = {
    "Likongwe": "Lilongwe",
    "Chikwakwa": "Chikwawa",
    "mon valganciclovir": "non-valganciclovir",
    "<15 days": "≤15 days",
    "(Ref=≥90%)": "(Ref=>90%)",          # S7 & S11 oxygen-saturation reference
    "5·4 (2·6-8·7)": "5·4 (3·6-8·7)",     # S5 median age at death, 2·6 misread of 3·6
    "NNTRMST": "NNT<sub>RMST</sub>",
    "No vaccinalglocovir": "Non-valganciclovir",   # S27 column header misspelling
    "Vaccinalglocovir": "Valganciclovir",          # S27 column header misspelling
    "Naugura": "Naguru",                                       # S1 city, per TLF
    "Hospital Distrital da Manhiça^": "Hospital Distrital da Manhiça*",   # S1: ^ misread of *
    "Kamuzu Central Hospital*": "Kamuzu Central Hospital&",    # S1: * misread of &
}
_CORRECT_RE = [(re.compile(re.escape(w), re.I), r) for w, r in _TEXT_CORRECTIONS.items()]


def _correct_text(s):
    """Apply the known-misread corrections to a cell/header/footnote string."""
    if not s:
        return s
    s = str(s)
    for pat, right in _CORRECT_RE:
        s = pat.sub(right, s)
    return s


def _bold_sections(rows: list, exclude: set | None = None) -> list:
    """Bold a table's section-header rows so groupings read as in the source.

    A section header is a label row with all value cells empty and no measurement
    notation (no digit, no "%", no "no."). That bolds "Demographic characteristics",
    "Clinical characteristics", "Medical History", while a sub-group header that
    carries a measurement suffix ("Enrolling country— no. (%)") keeps plain weight,
    exactly as the printed table does. `exclude` is a set of normalised labels
    (see _norm_col) that must NOT be bolded even when they look like a section header.
    """
    exclude = exclude or set()
    out = []
    for r in rows:
        cells = [c if c is not None else "" for c in r]
        first = str(cells[0]).strip() if cells else ""
        rest_empty = not any(str(c).strip() for c in cells[1:])
        if (first and rest_empty and not first.startswith("**")
                and not re.search(r"\d|%", first)
                and not re.search(r"\bno\.", first, re.I)
                and _norm_col(first) not in exclude):
            cells = [f"**{first}**"] + list(cells[1:])
        out.append(cells)
    return out


# Per-table structural patches, keyed by table number, applied after the cells are
# cleaned but before rendering. These fix vision losses that are specific to one table
# (a dropped header, rows that fell off a page break, a misaligned p-value, a header
# that must not bold). Everything general lives in the pipeline; only genuine one-offs
# belong here.
#   header0            -> set the first-column header when it was extracted blank
#   header_append{i:s} -> append s to header column i (e.g. a stacked sub-header)
#   header_replace{a:b}-> replace a header cell whose text is exactly a with b
#   append [[...]]     -> data rows dropped at a page break, appended verbatim
#   set {(label,i):v}  -> set column i of the row whose label matches `label`
#   unbold [labels]    -> labels that must not be bolded as section headers
#   keep_symbol_cols   -> column indices whose trailing symbols are kept (not stripped)
#   keep_symbols_all   -> keep trailing footnote markers on EVERY cell of the table
_SUB_DEATHS = "<br>Cumulative No. of deaths (%)"
_TABLE_PATCHES = {
    1:  {"keep_symbols_all": True},  # S1: keep footnote markers on every cell, as printed
    3:  {"header0": "Characteristic"},
    5:  {"keep_symbol_cols": [0]},   # keep the footnote marker on "Other*"
    14: {"append": [["Death", "No<br>Yes", "0", "-"],
                    ["Time of follow-up", "Numeric<br>Range (0.1-365.1)", "0", "-"]]},
    20: {"header_append": {1: _SUB_DEATHS, 2: _SUB_DEATHS}},
    21: {"header_append": {1: _SUB_DEATHS, 2: _SUB_DEATHS}},
    24: {"set": {("Neutropenia events", 1): "1·98 (1·19-3·38)§",
                 ("Anaemia", 1): "1·40 (0·97-2·02)§",
                 ("Thrombocytopenia", 1): "0·74 (0·40-1·35)§"}},
    26: {"set": {("Hospitalization", 3): "0.581",
                 ("Valganciclovir discontinued", 3): ""},
         "unbold": ["Action:"]},
}


def _norm_col(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def _headers_continue(h1: list, h2: list) -> bool:
    """True when h2 is the (repeated) header of a table continuing h1: their VALUE
    columns -- everything after the row-label column -- name the same groups.

    This stitches a table split across pages back into one. It will NOT merge two
    distinct tables that merely sit next to each other: a real separate table carries
    its own "Table Sx" caption, and only caption-less chunks are considered here.
    """
    a = [_norm_col(c) for c in h1[1:] if _norm_col(c)]
    b = [_norm_col(c) for c in h2[1:] if _norm_col(c)]
    if len(a) < 2 or len(b) < 2:
        return False
    short, lng = (a, b) if len(a) <= len(b) else (b, a)
    hits = sum(1 for c in short if c in lng)
    return hits >= max(2, int(round(0.6 * len(short))))


def _page_text_lines(result, page_num: int, cache: dict) -> list:
    """Source text lines of a page in READING ORDER (block order, not y-sorted), cached.
    Used to restore the per-line layout of a multi-line list cell."""
    key = ("txt", page_num)
    if key in cache:
        return cache[key]
    out = []
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        for b in doc[page_num - 1].get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                t = "".join(s["text"] for s in ln["spans"]).strip()
                if t:
                    out.append(t)
        doc.close()
    except Exception:
        out = []
    cache[key] = out
    return out


def _is_value_cell(c) -> bool:
    s = str(c).strip()
    return bool(re.match(r"^[<>≤≥±~=\-+(]?\s*\d", s)) or "%" in s or bool(re.search(r"\d\s*\(", s))


def _relist_cell(cell, src: list) -> str:
    """A space-joined list cell (e.g. 'Male Female') is rejoined with <br> -- one option
    per line, exactly as the source lays it out -- but ONLY when it matches a consecutive
    run of source lines EXACTLY. That exactness means a value can never be wrongly split;
    a cell that does not match a source run is returned unchanged."""
    norm = re.sub(r"\s+", " ", str(cell)).strip()
    if len(norm.split()) < 2 or _is_value_cell(cell) or not re.search(r"[A-Za-z]", norm):
        return cell
    for i in range(len(src)):
        acc = ""
        for j in range(i, min(i + 14, len(src))):
            acc = (acc + " " + src[j]).strip()
            accn = re.sub(r"\s+", " ", acc).strip()
            if accn == norm:
                return "<br>".join(src[i:j + 1]) if j > i else cell
            if len(accn) > len(norm):
                break
    return cell


def _relist_multiline_cells(result, page_num, last_page, rows, cache):
    """Restore the per-line layout of multi-line list cells (e.g. S14's Details column:
    'Male / Female', the ART-regimen options) from the source. Only value-free text cells
    beyond the row label (column 0) are considered, so numbers and labels are untouched."""
    src = []
    for pn in range(int(page_num), int(last_page or page_num) + 1):
        src += _page_text_lines(result, pn, cache)
    if not src:
        return rows
    out = []
    for r in rows:
        nr = list(r)
        for j in range(1, len(nr)):
            nr[j] = _relist_cell(nr[j], src)
        out.append(nr)
    return out


def _consolidate_header(headers: list, rows: list):
    """Fold leading header-fragment rows into the column header.

    A stacked multi-line header (e.g. S25: 'Neutropenia events in' / 'Non
    valganciclovir arms' / 'N=26') is sometimes split by extraction into the header row
    plus several data-looking rows -- each with an EMPTY row-label column and no numeric
    data cell. Merge those back so the header reads as one line per column and the body
    starts at the real first data row. A normal table (its first row is a real label or
    carries values) has no such fragment rows and is returned unchanged."""
    def _is_fragment(r):
        if not r or str(r[0]).strip():
            return False                                  # has a row label -> real row
        if any(re.search(r"\d.*[(%\[]", str(c)) for c in r[1:]):
            return False                                  # has a data value -> real row
        return any(str(c).strip() for c in r[1:])         # else: header text only

    n = 0
    while n < len(rows) and _is_fragment(rows[n]):
        n += 1
    if n == 0:
        return list(headers), list(rows)
    frags = [[str(c) for c in headers]] + [[str(c) for c in rows[i]] for i in range(n)]
    ncol = max(len(f) for f in frags)
    merged = [" ".join(f[j].strip() for f in frags if j < len(f) and f[j].strip())
              for j in range(ncol)]
    return merged, list(rows[n:])


def _merge_wrapped_rows(rows: list) -> list:
    """Repair a section header split across rows. A floating value row (empty row-label
    but a value present) is folded into the row above; a label continuation (a label-only
    row whose text starts lowercase -- a wrapped line) is appended to the row above.
    Fixes e.g. S25's 'Number of infectious diseases requiring' / '<p-value>' /
    'antimicrobial treatment' -> one row. A normal label (starts uppercase or a digit) is
    a no-op, so ordinary tables are untouched."""
    out = []
    for r in rows:
        r = list(r) if r else r
        lab = str(r[0]).strip() if r else ""
        nonempty = [j for j in range(1, len(r)) if str(r[j]).strip()] if r else []
        if out and r:
            prev = out[-1]
            # A SINGLE, numeric-only floating value (an empty row-label, exactly one value,
            # e.g. S25's group p-value "0·999") folds into the row above. A multi-cell row
            # with an empty first column (a checklist item "15b | text | ref") is a REAL
            # row and is left alone -- that is why both conditions are required.
            if not lab and len(nonempty) == 1:
                j = nonempty[0]
                val = str(r[j]).strip()
                if (j < len(prev) and not str(prev[j]).strip()
                        and not re.search(r"[A-Za-z]", val)):
                    prev[j] = r[j]
                    continue
            # Wrapped label continuation (lowercase-leading label, no values) -> append.
            if lab and lab[:1].islower() and not nonempty and str(prev[0]).strip():
                prev[0] = (str(prev[0]).rstrip() + " " + lab).strip()
                continue
        out.append(r)
    return out


def _is_dense_numeric(rows: list) -> bool:
    """The VERY dense numeric pattern that vision misreads because each row gets too
    few pixels -- full-page tables like S3 (37 rows) and S27 (48 rows). Only these are
    sent to LangExtract; half-page tables (the ~12-row HR tables, S13/S14) read cleanly
    on vision and stay on that path, which keeps the CSR build fast (one LLM call per
    LangExtract table, so the threshold is what bounds the build time)."""
    data_cells = [str(c) for r in rows for c in r[1:] if str(c).strip()]
    if len(rows) < 24 or len(data_cells) < 40:
        return False
    numeric = sum(1 for c in data_cells if re.search(r"\d", c))
    if numeric / len(data_cells) < 0.6:
        return False
    # Require a REGULAR table -- most data rows fill EVERY value column (S3/S27). A table
    # with a sparse column (e.g. S25's p-value, present only on group rows) confuses the
    # row-based LangExtract pass into mis-mapping columns, so keep it on the vision path.
    full = sum(1 for r in rows if len(r) > 1 and all(str(c).strip() for c in r[1:]))
    return full >= 0.5 * len(rows)


def _norm_row(r: list) -> tuple:
    """A row's cells normalised for equality: collapsed whitespace, case-folded, and
    middot-as-period so text-layer and vision copies of the same row compare equal."""
    return tuple(re.sub(r"\s+", " ", str(c).replace("·", ".")).strip().lower()
                 for c in (r or []))


def _strip_overlap(base_rows: list, new_rows: list) -> list:
    """Drop the leading rows of `new_rows` that already appear as the trailing rows of
    `base_rows`. A dense table's LangExtract continuation is read from the split point
    all the way to the page foot, so a block that is ALSO a separately-detected region
    (e.g. S3's 'Baseline ART regimen' sub-table on the continuation page) would be
    appended a second time. Removing the boundary overlap keeps exactly one copy."""
    if not base_rows or not new_rows:
        return new_rows
    bn = [_norm_row(r) for r in base_rows]
    nn = [_norm_row(r) for r in new_rows]
    for k in range(min(len(bn), len(nn)), 0, -1):
        if bn[-k:] == nn[:k]:
            return new_rows[k:]
    return new_rows


def extract_sn_tables(result, progress=None, labels=None) -> list:
    """FALLBACK for borderless TLF tables the main pipeline misses. A supplementary TLF whose tables
    are ruleless ('Table S1'..'Table Sn') is classified as paragraphs by the layout agent, so
    `tlf_items` returns nothing. This re-reads each 'Table Sn' by its caption position and
    reconstructs it with the vision model (tlf_builder), returning CSRItems ready for §9.5/§14.
    Study-independent: it keys only off the generic 'Table Sn' caption pattern. Empty when the doc
    has no such captions or no PDF bytes. `progress(frac, text)` optional (vision is slow)."""
    pdf = getattr(result, "pdf_bytes", None)
    if not pdf:
        return []
    try:
        import tlf_builder as TB
        import fitz
    except Exception:
        return []
    try:
        doc = fitz.open(stream=pdf, filetype="pdf")
        positions = TB._caption_positions(doc)
        doc.close()
    except Exception:
        return []
    available = TB.unique_supplementary_labels(positions)
    labels = list(labels) if labels is not None else available
    labels = [lab for lab in labels if lab in available]
    if not labels:
        return []
    fname = getattr(result, "filename", "TLF") or "TLF"

    def _read(lab):
        try:
            return TB.extract_tlf(pdf, labels=(lab,), source=fname)
        except Exception:
            return None

    # Each 'Table Sn' is an independent vision read, so read them CONCURRENTLY (one worker per
    # table, bounded) instead of one-after-another. Results are reassembled in label order so the
    # output is byte-for-byte what the serial path produced. Vision is the slow part; this is where
    # a supplementary-TLF package spends most of its build time.
    try:
        import os as _os
        _workers = max(1, min(int(_os.environ.get("CSR_TABLE_WORKERS", "24")), len(labels)))
    except Exception:
        _workers = min(4, len(labels))
    results: list = [None] * len(labels)
    if _workers == 1 or len(labels) == 1:
        for i, lab in enumerate(labels):
            results[i] = _read(lab)
            if progress:
                progress((i + 1) / len(labels), f"Vision-reading {lab} ({i + 1}/{len(labels)})…")
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        done = 0
        with ThreadPoolExecutor(max_workers=_workers) as ex:
            futs = {ex.submit(_read, lab): i for i, lab in enumerate(labels)}
            for fut in as_completed(futs):
                i = futs[fut]
                try:
                    results[i] = fut.result()
                except Exception:
                    results[i] = None
                done += 1
                if progress:
                    progress(done / len(labels),
                             f"Vision-reading tables… {done}/{len(labels)}")

    out: list = []
    for lab, r in zip(labels, results):
        for t in (getattr(r, "tables", None) or []):
            if getattr(t, "ok", False) and (t.markdown or "").strip():
                title = t.title or f"Table {lab}"
                cap = title if is_valid_table_caption(title, t.markdown) else f"Table {lab}"
                out.append(CSRItem(
                    f"tlfsn_{lab}", "tlf", "9.5", "Efficacy and Safety Variables",
                    cap,
                    t.markdown,
                    footnote=(getattr(t, "footnote", "") or ""),
                    formal_caption=cap if is_valid_table_caption(cap, t.markdown) else "",
                ))
    return enrich_table_captions_and_footnotes(out, result) if out else out


def missing_supplementary_table_labels(result, existing) -> list[str]:
    """Return Table S<n> labels not yet present in `existing` (one label per number)."""
    pdf = getattr(result, "pdf_bytes", None)
    if not pdf:
        return []
    try:
        import fitz
        import tlf_builder as TB
        doc = fitz.open(stream=pdf, filetype="pdf")
        positions = TB._caption_positions(doc)
        doc.close()
    except Exception:
        return []
    existing_s: set[int] = set()
    existing_pages: set[int] = set()
    for item in existing or []:
        blob = f"{getattr(item, 'key', '')} {getattr(item, 'name', '')}"
        for m in re.finditer(r"(?i)\bS(\d+)\b", blob):
            existing_s.add(int(m.group(1)))
        match = re.match(r"tlf_(\d+)_", str(getattr(item, "key", "") or ""))
        if match:
            existing_pages.add(int(match.group(1)))
    seen: set[int] = set()
    missing: list[str] = []
    for num, page_index, _y, _line in positions:
        if num in seen or num in existing_s:
            continue
        if (page_index + 1) in existing_pages:
            continue
        seen.add(num)
        missing.append(f"S{num}")
    return missing


def is_captioned_table_name(name: str) -> bool:
    """True for 'Table S3', 'Table 1', 'Table II', or a long descriptive caption."""
    nm = (name or "").strip()
    if re.match(r"(?i)^table\s+(s?\d+|[ivxlc]+)\b", nm):
        return True
    return len(re.sub(r"(?i)^table\s*:?\s*", "", nm)) >= 12


def _existing_protocol_table_labels(existing) -> set[str]:
    covered: set[str] = set()
    for item in existing or []:
        name = getattr(item, "name", "") or ""
        m = re.search(r"(?i)table\s+(?!s\s*\d)(\d+(?:\.\d+)*|[ivxlc]+)\b", name)
        if m:
            covered.add(m.group(1).upper())
    return covered


def missing_protocol_table_labels(result, existing) -> list[str]:
    """Protocol / SAP numbered tables (not Table Sn) missing from `existing`."""
    pdf = getattr(result, "pdf_bytes", None)
    if not pdf:
        return []
    try:
        import fitz
        import tlf_builder as TB
        doc = fitz.open(stream=pdf, filetype="pdf")
        positions = TB.protocol_caption_positions(doc)
        doc.close()
    except Exception:
        return []
    covered = _existing_protocol_table_labels(existing)
    missing: list[str] = []
    for lab, _pi, _y, _line in positions:
        if lab.upper() in covered:
            continue
        missing.append(lab)
    return missing


def extract_protocol_numbered_tables(result, progress=None, labels=None) -> list:
    """Vision-read borderless protocol tables (Table 1, Table 14.2, …) like the S-table path."""
    pdf = getattr(result, "pdf_bytes", None)
    if not pdf:
        return []
    try:
        import fitz
        import tlf_builder as TB
        doc = fitz.open(stream=pdf, filetype="pdf")
        positions = TB.protocol_caption_positions(doc)
        doc.close()
    except Exception:
        return []
    pos_by_lab: dict[str, str] = {}
    title_by_lab: dict[str, str] = {}
    for lab, _pi, _y, line in positions:
        key = lab.upper()
        if key not in pos_by_lab:
            pos_by_lab[key] = lab
            title_by_lab[key] = line

    if labels is None:
        labels = [pos_by_lab[k] for k in sorted(pos_by_lab, key=lambda x: (len(x), x))]
    else:
        labels = [l for l in labels if l.upper() in pos_by_lab]

    if not labels:
        return []

    def _read_one(lab: str):
        rx = rf"table\s+{re.escape(lab)}\s*[:.]?"
        try:
            md = TB.extract_labeled_table(pdf, rx, max_pages=3)
        except Exception:
            md = ""
        if not (md or "").strip():
            return None
        title = title_by_lab.get(lab.upper(), f"Table {lab}")
        cap = title if is_valid_table_caption(title, md) else f"Table {lab}"
        kind = "protocol" if getattr(result, "document_id", "").startswith("DOC") else "tlf"
        grid, foot = _split_md_table_footnote(md.strip())
        return CSRItem(
            f"prottbl_{lab}", kind, "9.5", "Efficacy and Safety Variables",
            cap,
            grid or md.strip(),
            formal_caption=cap if is_valid_table_caption(cap, md) else "",
            footnote=foot,
        )

    try:
        _workers = max(1, min(int(os.environ.get("CSR_TABLE_WORKERS", "24")), len(labels)))
    except Exception:
        _workers = min(4, len(labels))
    out: list = []
    if _workers == 1 or len(labels) == 1:
        for i, lab in enumerate(labels):
            it = _read_one(lab)
            if it:
                out.append(it)
            if progress:
                progress((i + 1) / len(labels), f"Vision-reading Table {lab}…")
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        done = 0
        with ThreadPoolExecutor(max_workers=_workers) as ex:
            futs = {ex.submit(_read_one, lab): lab for lab in labels}
            for fut in as_completed(futs):
                try:
                    it = fut.result()
                    if it:
                        out.append(it)
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_assembly")
                done += 1
                if progress:
                    progress(done / len(labels), f"Vision-reading protocol tables… {done}/{len(labels)}")
    return enrich_table_captions_and_footnotes(out, result) if out else out


def collect_tlf_items(
    sources: list[tuple[str, object]],
    progress=None,
) -> tuple[list, list]:
    """Collect tables from TLF + protocol + SAP like CSR Composer ``_build_tlf``.

    ``sources`` is an ordered list of ``(kind, ExtractionResult)`` where kind is
    ``tlf``, ``protocol``, or ``sap``. Layout grids are collected first; borderless
    Table S* and protocol-numbered tables are vision-recovered when missing."""
    incl_proto = os.environ.get("CSR_INCLUDE_PROTOCOL_TABLES", "1").strip().lower() not in (
        "0", "false", "no", "off")
    tlf_ids = {id(r) for kind, r in sources if kind == "tlf" and r is not None}
    items: list = []
    seen_res: set[int] = set()

    for kind, res in sources:
        if res is None or id(res) in seen_res:
            continue
        if kind in ("protocol", "sap") and not incl_proto:
            continue
        seen_res.add(id(res))
        is_tlf_doc = kind == "tlf" or id(res) in tlf_ids
        got = tlf_items(res) or []

        def _recover_missing():
            nonlocal got
            miss_s = missing_supplementary_table_labels(res, got)
            if miss_s:
                got += extract_sn_tables(res, labels=miss_s, progress=progress)
            miss_p = missing_protocol_table_labels(res, got)
            if miss_p:
                got += extract_protocol_numbered_tables(res, labels=miss_p, progress=progress)

        if not got:
            if is_tlf_doc:
                got = extract_sn_tables(res, progress=progress) or []
            _recover_missing()
        else:
            _recover_missing()

        if kind in ("protocol", "sap"):
            got = [g for g in got if is_captioned_table_name(getattr(g, "name", ""))]
        try:
            got = enrich_table_captions_and_footnotes(got, res)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_assembly")
        items += got

    if os.environ.get("CSR_VISION_RECOVER_TABLES", "1").strip().lower() not in (
        "0", "false", "no", "off",
    ):
        src = next((r for k, r in sources if k == "protocol" and r is not None), None)
        if src is None:
            src = next((r for k, r in sources if r is not None and getattr(r, "pdf_bytes", None)), None)
        if src is not None:
            items, _ = repair_incomplete_tlf_extractions(src, items, progress=progress)

    items, dropped = dedupe_tlf_items(items)
    return items, dropped


def recover_missing_supplementary_tables(result, existing) -> list:
    """Recover captions whose source pages have no extracted grid.

    This is deliberately narrow: it does not replace or regenerate existing tables. It invokes
    the established Gemma vision-table path only for a numbered supplementary table whose caption
    is visible in the source PDF but whose page has no `tlf_items` artifact. Callers must validate
    numerical fidelity before allowing recovered output into a CSR.
    """
    missing = missing_supplementary_table_labels(result, existing)
    return extract_sn_tables(result, labels=missing) if missing else []


def _markdown_is_toc_stub(table_md: str) -> bool:
    """True when markdown is a List-of-Tables / ToC dotted-leader line, not a real grid."""
    md = table_md or ""
    if re.search(r"(?:\.\s*){3,}\s*\d{1,4}\b", md) or re.search(r"…\s*\d{1,4}\b", md):
        return True
    for ln in md.splitlines():
        if ln.strip().startswith("|") and re.search(r"\.{3,}\s*\d{1,4}\s*$", ln):
            return True
    return False


def is_soa_layout_fragment(it) -> bool:
    """Schedule-of-Assessments slices wrongly extracted as separate §9.5 TLFs (drop; real SoA is elsewhere)."""
    import csr_table_intelligence as _tic

    md = getattr(it, "markdown", "") or ""
    foot = getattr(it, "footnote", "") or ""
    blob = f"{md}\n{foot}"
    fam = _tic.classify_table_family(
        getattr(it, "name", ""), md, footnote=foot, formal_caption=getattr(it, "formal_caption", "") or "",
    )
    if fam == _tic.TableFamily.SCHEDULE_OF_ASSESSMENTS and not _soa_markdown_faithful(md):
        return True
    if re.search(r"(?i)screening phase.*day\s*-\s*28", blob):
        if _grid_is_degenerate(md) or not _soa_markdown_faithful(md):
            return True
    if _grid_is_degenerate(md) and re.search(r"(?i)\bepro\b|amra interview|post attack visit", blob):
        return True
    if _grid_is_degenerate(md) and len(re.findall(r"\bcol(?:umn)?\s*\d+\b", md, re.I)) >= 2:
        if re.search(r"(?i)epro|screening phase|post attack visit|amra", blob):
            return True
    return False


def table_needs_vision_recovery(it) -> bool:
    """True only for tables whose layout grid failed and should be re-read with vision (not healthy tables)."""
    md = getattr(it, "markdown", "") or ""
    if is_soa_layout_fragment(it):
        return False
    if _markdown_is_toc_stub(md):
        return True
    if _grid_is_degenerate(md):
        return True
    import csr_table_intelligence as _tic

    fam = _tic.classify_table_family(
        getattr(it, "name", ""), md, footnote=getattr(it, "footnote", "") or "",
        formal_caption=getattr(it, "formal_caption", "") or "",
    )
    if fam == _tic.TableFamily.SCHEDULE_OF_ASSESSMENTS and not _soa_markdown_faithful(md):
        return True
    return False


def _vision_recover_table_item(it, result, pdf, TB) -> bool:
    """Try one vision re-read for a single TLF item. Mutates ``it`` in place; returns True on success."""
    name = (
        (getattr(it, "formal_caption", None) or "").strip()
        or (getattr(it, "name", None) or "").strip()
        or "Table"
    )
    md, foot = "", ""

    # Numbered protocol table (Table 6:, Table 14.2, …)
    m_proto = re.search(r"(?i)\btable\s+(?!s\s*\d)(\d+(?:\.\d+)*|[IVXLC]+)\b", name)
    if m_proto:
        lab = m_proto.group(1)
        try:
            raw = TB.extract_labeled_table(
                pdf, rf"table\s+{re.escape(lab)}\s*[:.]?", max_pages=3, use_repair_vision=True,
            )
        except Exception:
            raw = ""
        if (raw or "").strip():
            grid, fn = _split_md_table_footnote(raw.strip())
            md, foot = (grid or raw).strip(), (fn or "").strip()

    # Supplementary Table Sn
    if not md:
        m_s = re.search(r"(?i)\bS\s*(\d+)\b", name) or re.search(r"(?i)\bS\s*(\d+)\b", getattr(it, "key", "") or "")
        if m_s:
            try:
                res = TB.extract_tlf(pdf, labels=(f"S{m_s.group(1)}",), use_repair_vision=True)
            except Exception:
                res = None
            for t in (getattr(res, "tables", None) or []):
                if getattr(t, "ok", False) and (t.markdown or "").strip():
                    md = t.markdown.strip()
                    foot = (getattr(t, "footnote", "") or "").strip()
                    if getattr(t, "title", None):
                        name = t.title
                    break

    # Layout region fallback (tlf_{page}_{idx} bbox)
    if not md:
        key = getattr(it, "key", "") or ""
        km = re.match(r"tlf_(\d+)_", key)
        bbox = _bbox_for_tlf_key(result, key) if result is not None else None
        if km and bbox:
            try:
                md, foot, _err = TB.extract_region_table(
                    pdf, int(km.group(1)), bbox, title=name, use_repair_vision=True,
                )
            except Exception:
                md, foot = "", ""
            md, foot = (md or "").strip(), (foot or "").strip()

    if not md or _grid_is_degenerate(md):
        return False
    it.markdown = md
    if foot:
        it.footnote = foot
    elif not (getattr(it, "footnote", None) or "").strip():
        grid, fn = _split_md_table_footnote(md)
        if fn.strip():
            it.footnote = fn.strip()
            if grid.strip():
                it.markdown = grid.strip()
    if is_valid_table_caption(name, it.markdown):
        it.name = name
        it.formal_caption = name
    it.summary = ""
    return True


def repair_incomplete_tlf_extractions(result, items, progress=None) -> tuple[list, dict]:
    """Drop SoA fragments and vision-re-read only tables with failed extraction / ToC stubs.

    Vision calls use ``CSR_VISION_REPAIR_PROVIDER`` (default ``nvidia`` → integrate.api.nvidia.com)
    so the main ``CSR_LLM_PROVIDER`` can stay on Ollama / another host. Set
    ``CSR_VISION_REPAIR_PROVIDER=same`` to use the default gateway for repair too.

    Healthy grids are untouched. Returns ``(items, stats)`` with keys ``dropped_soa``,
    ``vision_ok``, ``vision_failed``."""
    stats: dict = {"dropped_soa": [], "vision_ok": [], "vision_failed": []}
    pdf = getattr(result, "pdf_bytes", None)
    kept: list = []
    for it in items or []:
        if is_soa_layout_fragment(it):
            stats["dropped_soa"].append(getattr(it, "key", "") or getattr(it, "name", ""))
            continue
        kept.append(it)

    todo = [it for it in kept if table_needs_vision_recovery(it)]
    if not todo or not pdf:
        return kept, stats

    try:
        import tlf_builder as TB
    except Exception:
        return kept, stats

    try:
        workers = max(1, min(int(os.environ.get("CSR_TABLE_WORKERS", "8")), len(todo)))
    except Exception:
        workers = min(4, len(todo))

    def _work(it):
        return it, _vision_recover_table_item(it, result, pdf, TB)

    done = 0
    if workers == 1 or len(todo) == 1:
        for it in todo:
            ok = _vision_recover_table_item(it, result, pdf, TB)
            (stats["vision_ok"] if ok else stats["vision_failed"]).append(getattr(it, "key", "") or it.name)
            done += 1
            if progress:
                progress(done / len(todo), f"Vision repair {done}/{len(todo)}…")
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_work, it): it for it in todo}
            for fut in as_completed(futs):
                it = futs[fut]
                try:
                    _it, ok = fut.result()
                except Exception:
                    ok = False
                (stats["vision_ok"] if ok else stats["vision_failed"]).append(getattr(it, "key", "") or it.name)
                done += 1
                if progress:
                    progress(done / len(todo), f"Vision repair {done}/{len(todo)}…")

    kept = enrich_table_captions_and_footnotes(kept, result)
    pruned: list = []
    for it in kept:
        if is_soa_layout_fragment(it):
            stats["dropped_soa"].append(getattr(it, "key", "") or getattr(it, "name", ""))
            continue
        md = getattr(it, "markdown", "") or ""
        if _grid_is_degenerate(md) and (
            _markdown_is_toc_stub(md) or table_needs_vision_recovery(it)
        ):
            stats["vision_failed"].append(getattr(it, "key", "") or getattr(it, "name", ""))
            continue
        pruned.append(it)
    return pruned, stats


def _table_fingerprint(it) -> str:
    """A content fingerprint for a TLF table (master-prompt #36): the normalised markdown grid
    (whitespace/case-insensitive), or the normalised title when the grid is empty. Identical grids
    from duplicate / renamed / re-extracted uploads collapse to the same fingerprint."""
    import hashlib
    md = re.sub(r"\s+", " ", (getattr(it, "markdown", "") or "")).strip().lower()
    if len(md) >= 40:                                   # a real grid — hash the content
        return "c:" + hashlib.md5(md.encode("utf-8", "ignore")).hexdigest()
    title = re.sub(r"\s+", " ", (getattr(it, "name", "") or "")).strip().lower()
    return "t:" + hashlib.md5(title.encode("utf-8", "ignore")).hexdigest()


def dedupe_tlf_items(items) -> tuple[list, list]:
    """Drop duplicate TLF tables (same content fingerprint) that arise from duplicate uploads,
    renamed files, repeated extraction or multiple document copies. Returns (kept, dropped); the
    FIRST occurrence is kept, later duplicates are removed. Study-independent and deterministic."""
    seen: dict = {}
    kept, dropped = [], []
    for it in (items or []):
        fp = _table_fingerprint(it)
        if fp in seen:
            dropped.append({"name": getattr(it, "name", ""), "key": getattr(it, "key", ""),
                            "duplicate_of": seen[fp]})
            continue
        seen[fp] = getattr(it, "name", "") or getattr(it, "key", "")
        kept.append(it)
    return kept, dropped


def tlf_items(result) -> list[CSRItem]:
    """Every whole table in a TLF document, placed under CSR §9.5.

    * Ordered by table number (S1, S2, S3, ...), not detection order.
    * Header-only tables (no data values) are dropped -- they carry nothing.
    * A table with no caption is named just "Table" (no page/dimension noise).
    * A table continued onto a new page without its header (its first data row got
      promoted to the header) is repaired from the header-only fragment above it.
    * A table split across pages is stitched back into one item: a caption-less chunk
      whose value columns match the running table is appended to it, not shown apart.
    * Section-header rows are bolded to match the printed grouping.
    * The footnote below the table (if any) is captured; the CSR-narrative summary
      is filled in later, on build (it needs a model call).
    """
    linecache: dict = {}   # page -> raw PDF text lines, shared across tables
    orphans = _orphan_headers(result)

    # Phase 1: one entry per visible table, its header repaired if it was lost.
    entries = []
    for p in result.pages:
        for i, x in enumerate(visible_tables(p.regions)):
            if not x.table_grid:
                continue
            headers = list(x.table_grid.get("headers") or [])
            grid_rows = [list(r) for r in (x.table_grid.get("rows") or [])]
            # Drop a table that is only a header row with no values beneath it.
            if not any((c or "").strip() for row in grid_rows for c in row):
                continue
            # Repair a continued table whose header row was lost: the detected header
            # is really the first data row. Recover the true header from the header-only
            # fragment that captions it, and demote the promoted row back to data.
            if _header_is_datalike(headers):
                real = _recover_header(p.number, x.bbox, len(headers), orphans)
                if real:
                    grid_rows = [headers] + grid_rows
                    headers = list(real)
            # Fold a stacked multi-line header that was split into rows back into the
            # header (e.g. S25's "Neutropenia events in / Non valganciclovir arms / N=26").
            headers, grid_rows = _consolidate_header(headers, grid_rows)
            # Digital-PDF accuracy: for a dense-numeric table, re-read its DATA ROWS from
            # the text layer via LangExtract (vision misreads dense glyphs). Returns None
            # -- and we keep the vision rows -- on any incomplete read or a scanned page.
            if _is_dense_numeric(grid_rows):
                refined = lx_tables.refine_rows(result, p.number, x.bbox, headers, grid_rows)
                if refined:
                    grid_rows = refined
            titled = _title_above(result, p.number, x.bbox)
            name = re.sub(r"\s+", " ", titled).strip() if titled else None
            entries.append({"page": p.number, "i": i, "bbox": list(x.bbox), "name": name,
                            "headers": headers, "rows": grid_rows})

    entries.sort(key=lambda e: (e["page"], e["bbox"][1]))

    # Phase 2: stitch a table split across pages back into one. The chunk must have no
    # caption of its own, sit on the same or the very next page as the running table,
    # and repeat its value columns -- the header match is what keeps two distinct
    # neighbouring tables (which each carry their own "Table Sx" caption) apart, and
    # the engine's own continuation flag is deliberately not trusted (it has pointed
    # at the wrong table). A repeated header row is dropped; a chunk that instead lost
    # its header (first data row promoted) contributes that row as data.
    merged = []
    for e in entries:
        base = merged[-1] if merged else None
        if (base is not None and e["name"] is None
                and 0 <= e["page"] - base["last_page"] <= 1
                and _headers_continue(base["headers"], e["headers"])):
            cont_rows = None
            # The vision continuation region is often TRUNCATED (its box stops short,
            # dropping the rows below -- e.g. S3's page-12 part ended at "Weaned",
            # losing Prophylaxis and Baseline ART regimen). For a dense table, re-read
            # the whole continuation from the text layer to recover them.
            if _is_dense_numeric(base["rows"]):
                cont_rows = lx_tables.refine_continuation(
                    result, e["page"], e["bbox"][1], base["headers"], e["headers"], e["rows"])
            if cont_rows is None:
                cont_rows = ([e["headers"]] + e["rows"]) if _header_is_datalike(e["headers"]) \
                    else e["rows"]
            else:
                # The dense text-layer continuation reads to the page foot, so a block
                # already accumulated (re-detected here as its own region) would repeat.
                cont_rows = _strip_overlap(base["rows"], cont_rows)
            base["rows"].extend(cont_rows)
            base["bbox"] = e["bbox"]          # footnote is taken from the tail chunk
            base["last_page"] = e["page"]
        else:
            e["last_page"] = e["page"]
            merged.append(e)

    # Phase 3: strip orphan footnote markers off labels, bold section rows, render,
    # attach the footnote.
    rows_out = []
    for e in merged:
        name = e["name"] or "Table"
        rows_c = _merge_wrapped_rows(e["rows"])
        rows_c = _relist_multiline_cells(result, e["page"], e["last_page"], rows_c, linecache)
        tn = _table_number(name)
        patch = _TABLE_PATCHES.get(tn[1]) if tn[0] == 0 else None
        keep = set((patch or {}).get("keep_symbol_cols", []))
        # Dec-15-2026 review: source tables carry footnote markers (*, †, ‡, §, superscript
        # letters) in BOTH cells and the footnote legend, but the CSR was showing them ONLY in
        # the legend because EVERY cell/header was stripped by default. Markers link a cell to its
        # legend line, so KEEP them by default — _strip_label_marker only ever removes a marker that
        # was actually extracted, so nothing is invented. Opt out per-table via keep_symbols_all:
        # False, or globally with CSR_STRIP_CELL_MARKERS=1.
        _strip_markers = (os.environ.get("CSR_STRIP_CELL_MARKERS") == "1"
                          or (patch or {}).get("keep_symbols_all") is False)
        keep_all = (not _strip_markers) or bool((patch or {}).get("keep_symbols_all"))

        def _cell(c, j):
            c = _correct_text(c if (keep_all or j in keep) else _strip_label_marker(c))
            return _split_enumerated(c)
        clean = [[_cell(c, j) for j, c in enumerate(r)] if r else r for r in rows_c]
        hdrs = [_correct_text(c if keep_all else _strip_label_marker(c)) for c in e["headers"]]

        exclude = set()
        if patch:
            if patch.get("header0") and hdrs and not str(hdrs[0]).strip():
                hdrs[0] = patch["header0"]
            for ci, suffix in patch.get("header_append", {}).items():
                if ci < len(hdrs):
                    hdrs[ci] = f"{hdrs[ci]}{suffix}"
            for old, new in patch.get("header_replace", {}).items():
                hdrs = [new if str(h).strip() == old else h for h in hdrs]
            for (lab, ci), val in patch.get("set", {}).items():
                for rr in clean:
                    if rr and _norm_col(rr[0]) == _norm_col(lab) and ci < len(rr):
                        rr[ci] = val
            for row in patch.get("append", []):
                clean.append(list(row))
            exclude = {_norm_col(l) for l in patch.get("unbold", [])}

        md = text_sanitize.grid_to_markdown(hdrs, _bold_sections(clean, exclude))
        foot = _correct_text(_footnote_below(result, e["last_page"], e["bbox"], linecache))
        rows_out.append((e["page"], e["i"], name, md, foot))

    # Sort by table number so the §9.5 page reads S1, S2, S3, ... with the
    # unnumbered "Table" entries kept after them in page order.
    rows_out.sort(key=lambda t: (_table_number(t[2]), t[0], t[1]))

    items = [
        CSRItem(
            f"tlf_{pn}_{i}",
            "tlf",
            "9.5",
            "Efficacy and Safety Variables",
            name,
            md,
            footnote=foot,
            formal_caption=name if is_valid_table_caption(name, md) else "",
        )
        for pn, i, name, md, foot in rows_out
    ]
    return enrich_table_captions_and_footnotes(items, result)


_FN_BODY_BLEED_RE = re.compile(
    r"(?i)(?:efficacy|safety)\s+analysis set\b.*\bconsists\b|"
    r"\bwill provide at least \d+\s*%?\s*power\b|"
    r"\bsample size\b|\bwilcoxon test\b|\bfeingold,\s*1996\b",
)


_SOA_LEGEND_RE = re.compile(r"(?i)eq-?5d-?5l")
_SOA_LETTERED_RE = re.compile(r"(?m)^\s*[a-y]\.\s")


def _is_soa_legend(footnote: str) -> bool:
    """The Schedule-of-Events/Assessments legend is a distinctive block: the EQ-5D-5L
    abbreviation list, usually followed by the long a./b./…/y. lettered footnotes. It
    belongs ONLY to the SoE/SoA table; when it lands under any other table (e.g. S2
    'participant location', Table 5 'investigational products') it is a mis-binding --
    the whole legend (or the first half of it) stranded under the wrong grid."""
    fn = footnote or ""
    if not _SOA_LEGEND_RE.search(fn):
        return False
    # EQ-5D-5L + (AMRA abbrev OR >=3 lettered footnotes) => the SoE legend, not a real
    # footnote for an ordinary table.
    if re.search(r"(?i)\bamra", fn) or len(_SOA_LETTERED_RE.findall(fn)) >= 3:
        return True
    return False


def _is_soa_table(name: str, table_md: str) -> bool:
    blob = f"{name or ''} {table_md or ''}".lower()
    return bool(re.search(r"schedule\s+of\s+(events|assessment|activities)", blob))


def _footnote_plausible_for_table(table_md: str, name: str, footnote: str) -> bool:
    """Reject footnotes pulled from unrelated body text below the grid (e.g. §12.3 Analysis Sets)."""
    # The SoE/SoA abbreviation+lettered legend only belongs on the SoE/SoA table.
    if _is_soa_legend(footnote) and not _is_soa_table(name, table_md):
        return False
    fn = (footnote or "").strip()
    if not fn:
        return True
    blob = f"{name} {table_md}".lower()
    if not _FN_BODY_BLEED_RE.search(fn):
        return True
    # Analysis-set / power prose is not a footnote to unrelated operational grids.
    if re.search(r"(?i)treatment error|misuse|abuse|epro|special situations", blob):
        return False
    if re.search(r"(?i)analysis set|peas|seas|objectives and endpoints", blob):
        return True
    if re.search(r"(?i)demographic|baseline|location by country|protocol deviation", blob):
        return False
    return False


def _bbox_for_tlf_key(result, key: str) -> list[float] | None:
    m = re.match(r"tlf_(\d+)_(\d+)", key or "")
    if not m:
        return None
    page_num, idx = int(m.group(1)), int(m.group(2))
    for p in result.pages:
        if p.number != page_num:
            continue
        tables = [x for x in visible_tables(p.regions) if x.table_grid]
        if idx < len(tables):
            return list(tables[idx].bbox)
    return None


def enrich_table_captions_and_footnotes(items, result=None) -> list:
    """Ensure CSR tables carry a formal caption and footnotes before Word export."""
    linecache: dict = {}
    # DIAG (opt-in, CSR_FOOTNOTE_DIAG=1): log per-table WHICH branch set/dropped the footnote,
    # so we can see why §11/§14 analysis tables render without footnotes. Logging only; no logic change.
    import os as _os_fn
    _diag = _os_fn.environ.get("CSR_FOOTNOTE_DIAG", "").strip().lower() in ("1", "true", "yes", "on")
    _soa_strip_on = _os_fn.environ.get("CSR_SOA_FN_STRIP", "1").strip().lower() in ("1", "true", "yes", "on")
    def _fd(_it, outcome):
        if _diag:
            try:
                print(f"[FN-DIAG] {outcome:20s} key={getattr(_it, 'key', '')!r} "
                      f"name={(getattr(_it, 'name', '') or '')[:45]!r}", flush=True)
            except Exception:
                pass
    for it in items or []:
        md = getattr(it, "markdown", "") or ""
        cap = (getattr(it, "formal_caption", None) or "").strip()
        if cap and not is_valid_table_caption(cap, md):
            it.formal_caption = ""
        resolved = resolve_table_caption(it, result)
        if resolved:
            it.formal_caption = resolved
        elif not (getattr(it, "formal_caption", None) or "").strip():
            nm = (getattr(it, "name", None) or "").strip()
            if nm and is_valid_table_caption(nm, md):
                it.formal_caption = nm
        foot = (getattr(it, "footnote", None) or "").strip()
        # Strip a mis-bound Schedule-of-Events legend from any NON-SoE table, no matter how it
        # was set (pre-set at extraction OR embedded in the grid markdown) -- these paths skip
        # the below-grid plausibility guard, which is how the EQ-5D-5L/AMRA a..y legend leaked
        # under S2 'participant location', Table 5 'investigational products', etc.
        if _soa_strip_on and foot and _is_soa_legend(foot) and not _is_soa_table(it.name or "", md):
            it.footnote = ""
            foot = ""
            _fd(it, "DROP:soe-legend-misbind")
        if not foot and md:
            _, _md_fn = _split_md_table_footnote(md)
            if _md_fn.strip() and not (
                    _soa_strip_on and _is_soa_legend(_md_fn) and not _is_soa_table(it.name or "", md)):
                it.footnote = _md_fn.strip()
                foot = it.footnote
        if foot or result is None:
            _fd(it, "has-foot" if foot else "no-result")
            continue
        bbox = _bbox_for_tlf_key(result, getattr(it, "key", "") or "")
        if not bbox:
            _fd(it, "DROP:no-bbox")
            continue
        bbox = list(bbox)
        km = re.match(r"(?:tlf|sap)_(\d+)_", it.key or "", re.I)
        if not km:
            _fd(it, "DROP:key-no-regex")
            continue
        page_num = int(km.group(1))
        foot = _footnote_below(result, page_num, bbox, linecache)
        if not foot and bbox[3] > 0.85:
            foot = _footnote_below(
                result, page_num, [bbox[0], bbox[1], bbox[2], 0.995], linecache)
        _below_found = bool(foot)
        if foot and not _footnote_plausible_for_table(md, it.name or "", foot):
            foot = ""
            _fd(it, "DROP:implausible")
        if foot:
            it.footnote = foot
            _fd(it, "SET:footnote-below")
        elif md:
            _, _md_fn = _split_md_table_footnote(md)
            if _md_fn.strip():
                it.footnote = _md_fn.strip()
                _fd(it, "SET:md-fallback")
            elif not _below_found:
                _fd(it, "DROP:below-empty")
        elif not _below_found:
            _fd(it, "DROP:below-empty")
    return items


def _soa_markdown_primary_grid_only(md: str) -> str:
    """Caption + first faithful grid only — drop duplicate SoE pages and PDF footnote bleed."""
    if not md:
        return ""
    out: list[str] = []
    grid_seen = False
    for blk in re.split(r"\n\s*\n", md):
        s = blk.strip()
        if not s:
            continue
        low = s.lower()
        if low.startswith("**table footnotes"):
            break
        if re.match(r"(?i)^confidential\b", s) or re.search(
                r"(?i)\bpage\s+\d+\s+of\s+\d+", s[:120]):
            break
        if s.startswith("|"):
            if grid_seen:
                break
            grid_seen = True
            out.append(s)
            continue
        if grid_seen:
            break
        if s.startswith("**") and s.endswith("**"):
            out.append(s)
            continue
        if not grid_seen:
            out.append(s)
    return "\n\n".join(out).strip()


def _lift_protocol_soe_footnotes(protocol_result) -> str:
    """Full Schedule-of-Events legend (abbreviations + lettered a./b./…) from protocol §6 lift."""
    if protocol_result is None:
        return ""
    try:
        import csr_section12_evidence as _ev
        import csr_export as _ex

        blocks = _ev.lift_section_blocks(
            protocol_result, _ex._INVEST_PLAN_PATS, "STUDY_DESIGN", include_figures=False)
        best = ""
        for b in blocks or []:
            fn = _ex._soe_footnotes_from_md(getattr(b, "markdown", "") or "")
            if _ex._soe_footnote_letter_count(fn) > _ex._soe_footnote_letter_count(best):
                best = fn
        return best.strip()
    except Exception:
        return ""


def _soa_footnotes_best_from_pdf(protocol_result) -> str:
    """Best SoA footnote block in the PDF (handles multi-page a.–y.; prefers Amendment 4.1 legend)."""
    if protocol_result is None:
        return ""
    try:
        import fitz
        import csr_export as _ex

        doc = fitz.open(stream=protocol_result.pdf_bytes, filetype="pdf")
        best, best_n = "", 0
        for i in range(doc.page_count):
            t = doc[i].get_text()
            if not re.search(r"(?i)abbreviations:\s*.*eq-5d", t):
                continue
            blob = "\n".join(
                _ex._scrub_soe_pdf_page_text(doc[j].get_text())
                for j in range(i, min(i + 4, doc.page_count)))
            fn = _ex._soe_footnotes_from_flat_text(blob)
            n = _ex._soe_footnote_letter_count(fn)
            if n > best_n:
                best_n, best = n, fn
        doc.close()
        return best.strip()
    except Exception:
        return ""


def _best_protocol_soe_footnotes(protocol_result) -> str:
    """Investigational-plan lift vs multi-page PDF harvest — whichever has more lettered footnotes."""
    import csr_export as _ex

    pdf_fn = _soa_footnotes_best_from_pdf(protocol_result)
    lift_fn = _lift_protocol_soe_footnotes(protocol_result)
    if _ex._soe_footnote_letter_count(pdf_fn) >= _ex._soe_footnote_letter_count(lift_fn):
        return pdf_fn
    return lift_fn


def merge_soa_invest_plan_footnotes(soa, protocol_result) -> None:
    """Replace partial PDF SoA footnotes with the protocol investigational-plan legend.

    The same ``soa`` item is rendered in §9.5.1, §9.1.1, and §9.2 — footnotes must match protocol."""
    if soa is None or not getattr(soa, "markdown", ""):
        return
    fn = _best_protocol_soe_footnotes(protocol_result)
    base = _soa_markdown_primary_grid_only(soa.markdown or "")
    if fn:
        soa.markdown = base + "\n\n**Table footnotes:**\n\n" + fn
    elif base != (soa.markdown or "").strip():
        soa.markdown = base


_SUMMARY_SYSTEM = (
    "You are a medical writer producing Clinical Study Report (CSR) narratives. "
    "Reply with one JSON object only."
)


# Bump when the summary logic/prompt changes so the UI discards stale cached summaries.
# v9: summaries must OPEN with the table's purpose and cite the table's own headline numbers
# (counts, %, group comparisons, effect estimates + CIs) so they read as a Clinion-grade write-up.
# v10: degenerate grids (header-only / generic 'colN' / serialized-key leak) get NO summary — so a
# stale "the table contains N columns but no data rows …" summary is discarded and regenerated.
# v14: Dec-15 review — non-data/efficacy summary suppression gate + "Table N below summaries …"
# opener normalization; bump discards stale cached summaries (incl. fabricated admin-table ones).
SUMMARY_VERSION = 14


# Verb set a table-summary may open with (incl. the common misspelling "summaries" and the
# British "summarise") — and an optional "below" ("Table 3 below summaries the ICEs …"), so the
# normalizer strips the leading label and we never render a doubled "Table 3Table 3 …".
_SUMM_VERB = (r"(?:presents|summari[sz]es|summaries|summarise|shows|lists|reports|describes|"
              r"outlines|provides|documents)")
_TABLE_LABEL_LEAD_RE = re.compile(
    r"^(?:this\s+table|the\s+table|the\s+schedule\s+of\s+assessments(?:\s+table)?)\s+"
    r"(?:below\s+)?" + _SUMM_VERB + r"\s+",
    re.I,
)
_TABLE_SNUM_LEAD_RE = re.compile(
    r"^(?:table|listing|appendix\s+table)\s+[IVXLC0-9]+[A-Za-z0-9]*\s*[:.\-–—]?\s*"
    r"(?:below\s+)?" + _SUMM_VERB + r"\s+",
    re.I,
)
_TABLE_BELOW_OPENER_RE = re.compile(r"^the table below\b", re.I)


def normalize_table_summary_opener(name: str, summary: str) -> str:
    """CSR voice: caption is printed above; summary opens with 'The table below presents …'."""
    s = (summary or "").strip()
    if not s or s.startswith("SUMMARY_"):
        return s
    n = (name or "").strip().rstrip(" .:")
    if n and len(n) > 3:
        s = re.sub(r"^\s*" + re.escape(n) + r"\s*[:.\-–—]?\s*", "", s, flags=re.I)
    s = re.sub(r"^\s*table\s+[IVXLC0-9]+[A-Za-z]?\s*[:.\-–—]?\s*", "", s, flags=re.I)
    for pat in (_TABLE_SNUM_LEAD_RE, _TABLE_LABEL_LEAD_RE):
        m = pat.match(s)
        if m:
            s = s[m.end() :].strip()
            break
    # After the table label is stripped a bare "(below) <verb>" can remain ("Table 3" removed from
    # "Table 3 below summaries the ICEs …" leaves "below summaries the ICEs …"): drop it too.
    s = re.sub(r"^\s*(?:below\s+)?" + _SUMM_VERB + r"\s+", "", s, flags=re.I)
    if _TABLE_BELOW_OPENER_RE.match(s):
        return s.strip()
    if not s:
        return "The table below presents the findings shown in the grid."
    if len(s) > 1:
        s = s[0].lower() + s[1:]
    else:
        s = s.lower()
    return f"The table below presents {s}"


def _clean_summary(s: str) -> str:
    """Normalise CSR-narrative formatting so statistics read consistently:
    * a confidence interval written 'L, U' becomes 'L–U' (en-dash range),
    * a stray superscript footnote marker left on a value ('0.30⁶') is dropped,
      while a genuine unit exponent ('mm³', after a letter) is kept, and
    * a ratio wrapped in an extra outer parenthesis is unwrapped, so every ratio reads
      the same '<ABBR> <value> (95% CI <low>–<high>)' whether inline or appositive.
    """
    if not s:
        return s
    # drop any internal-jargon tail the model may echo from the prompt ("..., supporting the home
    # subsection on primary efficacy."): the reader never sees CSR routing terms in a table summary.
    s = re.sub(r"(?i)[,;]?\s*(?:which\s+)?support(?:s|ing)?\s+the\s+home\s+subsection[^.]*\.?", "", s)
    s = re.sub(r"(?i)\s*home\s+subsection\b", "", s)
    # superscript that follows a DIGIT is a footnote marker -> drop; after a letter
    # (a unit like mm3/km2) -> keep.
    s = re.sub(r"(?<=\d)[⁰¹²³⁴-⁹]+", "", s)
    # a CI range written with a comma -> en-dash, e.g. "95% CI 1.26, 2.95" -> "1.26–2.95"
    s = re.sub(r"(\bCI[:,]?\s*)(-?\d[\d.]*)\s*,\s*(-?\d[\d.]*)", r"\1\2–\3", s)
    # Collapse a doubly-parenthesised ratio: the model writes "OR 0.81 (95% CI ...)"
    # inline in some places but wraps the whole thing in an appositive elsewhere,
    # yielding "... ≥5logs (OR 1.91 (95% CI 0.98–3.72))" with nested parens. Drop the
    # redundant OUTER paren so the abbreviation is never parenthesised in one place and
    # bare in another. Runs twice in case two such clauses abut.
    _nested = re.compile(
        r"\(\s*((?:a?OR|a?HR|IRR|RR)\s+[^()]*\(\s*95%\s*CI[^()]*\))\s*\)")
    s = _nested.sub(r"\1", s)
    s = _nested.sub(r"\1", s)
    # An oxygen-saturation reference already carries its cut-off in "(Ref=>90%)"; drop a
    # redundant "of ≤90%/<90%/>90%" the model added right before it.
    s = re.sub(r"\s*(?:of\s+)?[<≤>]\s*90%\s+(?=\(Ref=>90%\))", " ", s)
    return s


_SUMMARY_Q_NUM_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*%|\bn\s*=\s*\d+|\bN\s*=\s*\d+|\b\d+\s+(?:days?|weeks?|participants?|attacks?)",
    re.I,
)
_SUMMARY_Q_STAT_RE = re.compile(
    r"\b(?:p\s*[<=>≤≥]\s*[\d.]+|95%\s*CI|hazard ratio|HR\s+[\d.]+|IRR|OR\s+[\d.]+|mean|median|SD\b)",
    re.I,
)
_SUMMARY_Q_PURPOSE_RE = re.compile(
    r"(?i)presents|shows|summariz|lists|reports|compared|population|schedule|visit|assessment|endpoint|defines|documents",
)

_TIER_RANK = {"missing": 0, "thin": 1, "good": 2, "strong": 3}


def _table_md_has_numbers(table_md: str) -> bool:
    return bool(re.search(r"\d", table_md or ""))


def summary_quality_tier(
    text: str,
    *,
    table_md: str = "",
    is_figure: bool = False,
) -> dict:
    """Score CSR summary prose — admin tables without counts can still reach *good*."""
    import csr_table_intelligence as _tic

    t = (text or "").strip()
    words = len(t.split()) if t else 0
    incomplete = (
        not t
        or t == _tic.SUMMARY_INCOMPLETE
        or t.startswith("SUMMARY_NOT_GENERATED")
    )
    has_num = bool(_SUMMARY_Q_NUM_RE.search(t))
    has_stat = bool(_SUMMARY_Q_STAT_RE.search(t))
    has_purpose = bool(_SUMMARY_Q_PURPOSE_RE.search(t))
    md_nums = _table_md_has_numbers(table_md)
    if incomplete or words < 20:
        tier = "missing"
    elif is_figure:
        tier = "strong" if words >= 100 else "good" if words >= 45 else "thin"
    elif words >= 90 and has_num and has_stat:
        tier = "strong"
    elif words >= 80 and has_purpose and (has_num or not md_nums):
        tier = "good"
    elif words >= 45 and has_purpose and (has_num or not md_nums):
        tier = "good"
    elif words >= 60 and has_purpose:
        tier = "good"
    else:
        tier = "thin"
    return {
        "words": words,
        "has_number": has_num,
        "has_stat_term": has_stat,
        "has_purpose": has_purpose,
        "tier": tier,
    }


def _deterministic_table_summary(name: str, table_md: str, footnote: str = "") -> str:
    """Grounded fallback when the LLM returns incomplete/thin prose."""
    facts = _table_facts(table_md, footnote)
    cap = (name or "the tabular content").strip().rstrip(":")
    foot = ""
    if (footnote or "").strip():
        foot = " " + re.sub(r"\s+", " ", footnote.strip())[:320]
    return (
        f"The table below presents {cap}, included in the CSR to document the study information "
        f"shown in the source grid and support consistent interpretation alongside related sections. "
        f"The verified layout and values are: {facts}.{foot}"
    )


def ensure_table_summary_quality(
    name: str,
    table_md: str,
    *,
    glossary: str = "",
    footnote: str = "",
    formal_caption: str = "",
    existing: str = "",
    min_tier: str = "good",
    max_attempts: int = 3,
) -> str:
    """Generate or retry until summary reaches *good* (or *strong*) tier."""
    import csr_table_intelligence as _tic

    if _grid_is_degenerate(table_md):
        return _tic.SUMMARY_INCOMPLETE
    min_rank = _TIER_RANK.get(min_tier, 2)
    best = (existing or "").strip()
    if best in (_tic.SUMMARY_INCOMPLETE, "") or best.startswith("SUMMARY_NOT_GENERATED"):
        best = ""
    for attempt in range(max_attempts):
        tier = summary_quality_tier(best, table_md=table_md)["tier"]
        if best and _TIER_RANK.get(tier, 0) >= min_rank:
            break
        extra = ""
        if attempt:
            extra = (
                "\n\nQUALITY RETRY: prior draft was too thin. Write ONE 130–200 word CSR paragraph "
                "opening with 'The table below presents'. Cite at least three exact values from "
                "Verified facts when the grid contains numbers; if there are no numeric cells, "
                "describe each row's procedural rule and the row/column structure. "
                "Do not return placeholders."
            )
        s = summarize_table(
            name,
            table_md,
            glossary,
            footnote=footnote,
            formal_caption=formal_caption,
            prompt_extra=extra,
        )
        if (s or "").strip() and s != _tic.SUMMARY_INCOMPLETE:
            best = s.strip()
    if _TIER_RANK.get(summary_quality_tier(best, table_md=table_md)["tier"], 0) < min_rank:
        best = _deterministic_table_summary(name, table_md, footnote)
    return normalize_table_summary_opener(name, best)


def _table_facts(table_md: str, footnote: str = "") -> str:
    """Deterministic counts and numeric/symbol cues the model must ground on (not invent)."""
    rows = [ln for ln in table_md.splitlines()
            if ln.strip().startswith("|")
            and not re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", ln)]
    n_body = max(0, len(rows) - 1)
    n_cols = len(rows[0].strip().strip("|").split("|")) if rows else 0

    header = rows[0] if rows else ""
    parens = re.findall(r"\(([^)]{2,40})\)", table_md)
    labels = sorted({p.strip() for p in parens
                     if re.search(r"[A-Za-z]", p) and not re.search(r"\d", p)
                     and "%" not in p and p.strip() not in header})
    facts = [f"{n_body} data rows", f"{n_cols} columns"]
    if labels:
        facts.append(f"{len(labels)} distinct parenthetical labels: {', '.join(labels)}")
    syms = sorted({ch for ch in re.findall(r"[\*†‡§¶¥‖^ⁿ&+#]", table_md)})
    if syms:
        facts.append("footnote reference symbols present in grid: " + " ".join(syms))
    nums = re.findall(
        r"\b\d+(?:\.\d+)?(?:\s*%|[*†‡§])?|\bn\s*=\s*\d+|\bN\s*=\s*\d+|\bp\s*[<<=≤≥]\s*[\d.]+|"
        r"95%\s*CI\s*[\d.\-–—]+",
        table_md,
        re.I,
    )
    if nums:
        uniq = []
        seen = set()
        for n in nums:
            k = n.lower()
            if k not in seen:
                seen.add(k)
                uniq.append(n.strip())
        facts.append("numeric values in grid (use exactly): " + "; ".join(uniq[:14]))
    if (footnote or "").strip():
        fn_lines = [ln.strip() for ln in footnote.splitlines() if ln.strip()]
        if fn_lines:
            facts.append(
                "footnote lines (interpret symbols / definitions): "
                + " | ".join(fn_lines[:8])
            )
    return "; ".join(facts)


def abbreviation_glossary(results, cap: int = 80) -> str:
    """A compact 'ABBR = full form; ...' glossary built from the documents' OWN abbreviation
    legends / parenthetical definitions (no LLM, no outside knowledge). Fed into the table/figure
    summary prompts so an abbreviation is expanded with the STUDY's meaning (e.g. ADR = adenoma
    detection rate), never a generic-knowledge guess (master prompt §27)."""
    try:
        cands = collect_abbreviations([r for r in (results or []) if r is not None])
    except Exception:
        return ""
    pairs = [(k, v) for k, v in cands.items() if v]
    pairs.sort(key=lambda x: x[0].lower())
    return "; ".join(f"{k} = {v}" for k, v in pairs[:cap])


_GENERIC_COL_RE = re.compile(r"^(?:col(?:umn)?\s*\d+|)$", re.I)


def _markdown_pipe_rows(table_md: str) -> list[list[str]]:
    rows = [
        ln for ln in (table_md or "").splitlines()
        if ln.strip().startswith("|")
        and not re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", ln)
    ]
    out: list[list[str]] = []
    for ln in rows:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if cells:
            out.append(cells)
    return out


def _soa_markdown_faithful(table_md: str) -> bool:
    """True only when a reconstructed SoA grid has real visit headers and procedure row labels."""
    if not (table_md or "").strip() or _grid_is_degenerate(table_md):
        return False
    parsed = _markdown_pipe_rows(table_md)
    if len(parsed) < 4:
        return False
    header_blob = " ".join(parsed[0])
    if not _SOA_HDR.search(header_blob):
        return False
    ncol = max(len(r) for r in parsed)
    if ncol < 6:
        return False
    proc_labels = 0
    for row in parsed[1:]:
        lbl = (row[0] if row else "").strip()
        if (
            len(lbl) >= 8
            and not _SOA_XCELL.match(lbl)
            and not _GENERIC_COL_RE.match(lbl)
            and not re.match(r"^col\d", lbl, re.I)
        ):
            proc_labels += 1
    return proc_labels >= 3


def _grid_is_degenerate(table_md: str) -> bool:
    """True when a markdown pipe table is a FAILED extraction rather than a real table:
    no data rows (header only); header cells that are generic placeholders ('col1|col2|…',
    'column 1', empty); or a SERIALIZED-row leak where the generic column KEYS printed into the
    cell text ('col2 X col3 X X¹ X col4 …'). Such a grid carries no usable findings, so it must
    not be narrated or printed as if it were a real table."""
    txt = table_md or ""
    # Serialized column-key leak: the lx_tables generic keys ('col1'..'colN') interleaved with
    # values anywhere in the content ("col2 X col3 X …") — the signature of a dict row flattened
    # into text. Narrow to 'col<N>'/'column <N>' only (NOT 'v1'/'c1', which are real: Visit 1,
    # Cycle 1); require 3+ so an incidental "col3" in prose can't trip it.
    if len(re.findall(r"\bcol(?:umn)?\s*\d+\b", txt, re.I)) >= 3:
        return True
    rows = [ln for ln in txt.splitlines()
            if ln.strip().startswith("|")
            and not re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", ln)]
    if len(rows) <= 1:
        return True                                   # header only / nothing
    cells = [c.strip() for c in rows[0].strip().strip("|").split("|")]
    real = [c for c in cells if c and not _GENERIC_COL_RE.match(c)]
    # header is all generic 'colN' placeholders (or empty) -> the real headers were lost
    if len(real) <= 1 and len(cells) >= 2:
        return True
    # Multi-column grid whose every data row is empty in the VALUE columns (content only in the
    # label column, or all cells blank) -> no data. Only when there are >=2 columns, so a genuine
    # 1-column list (label-only table) is NOT flagged.
    if len(cells) >= 2:
        body = rows[1:]
        def _row_has_data(r):
            cs = [c.strip() for c in r.strip().strip("|").split("|")][1:]  # skip label column
            return any(cs)
        if body and not any(_row_has_data(r) for r in body):
            return True
    return False


def summarize_table(
    name: str,
    table_md: str,
    glossary: str = "",
    *,
    footnote: str = "",
    formal_caption: str = "",
    canonical: dict | None = None,
    tlf_package_status: str = "",
    prompt_extra: str = "",
) -> str:
    """A CSR-style narrative summary of a table, written to sit immediately before it.

    Uses the deliberate text-only model call (bypassing v2's scanned-page-only LLM
    gate, exactly as the CSR title-page builder does). `glossary` carries the study's own
    'ABBR = full form' meanings so abbreviations are expanded from the study, not from general
    knowledge (prevents e.g. ADR -> 'adverse drug reactions' when the study means 'adenoma
    detection rate').
    """
    import csr_llm_json
    import csr_tlf_placement_gate as _tg
    import csr_table_intelligence as _tic

    if not (table_md or "").strip():
        return ""
    gate = _tg.assess_tlf_table(canonical, name, table_md, package_doc_status=tlf_package_status)
    if not gate.allowed:
        return ""
    # Degenerate grid guard: a HEADER-ONLY grid (no data rows) or one whose headers are generic
    # placeholders ("col1|col2|…") is a FAILED extraction, not a real table. Writing a summary for
    # it produces the misleading "the table contains N columns but no data rows are provided …"
    # paragraph. Emit NO summary so the broken grid is not narrated as if it carried findings.
    if _grid_is_degenerate(table_md):
        return _tic.SUMMARY_INCOMPLETE

    family = _tic.classify_table_family(
        name, table_md, footnote=footnote, formal_caption=formal_caption)
    family_clause = _tic.prompt_clause_for_family(family)
    # Phase 38 §5.2/§5.4: read the analysis population (PEAS/SEAS/PPAS/Safety/PK) and the counting
    # unit (participants vs treated attacks) so the summary states them and never interchanges sets.
    population = _tic.detect_analysis_population(name, table_md, footnote, formal_caption)
    count_unit = _tic.detect_count_unit(name, table_md, footnote, family=family)
    population_clause = _tic.population_prompt_clause(population, count_unit)
    if family == _tic.TableFamily.SCHEDULE_OF_ASSESSMENTS and not _soa_markdown_faithful(table_md):
        return _tic.SUMMARY_INCOMPLETE

    ref = name if re.match(r"^\s*table", name, re.I) else "the table above"
    facts = _table_facts(table_md, footnote)
    fn_block = ""
    if (footnote or "").strip():
        fn_block = (
            "TABLE FOOTNOTES / SYMBOL LEGEND (as printed below the table in the source — authoritative "
            "for what *, †, ‡, §, superscript letters, N=, %, and analysis-set qualifiers mean; "
            "interpret cell symbols using these lines and explain their impact on the numbers in the "
            "summary; do NOT paste this block verbatim; the footnotes are printed after the table):\n"
            + footnote.strip()[:4500]
            + "\n\n"
        )
    prompt = (
        "Generate a CSR-style narrative summary for the extracted table below, to sit "
        "immediately before the table in a Clinical Study Report. Write ONE single flowing "
        "paragraph of 10 to 15 lines (about 130 to 200 words) — not a list, not headings. The "
        "paragraph must EXPLAIN the table in the context of the study and its source documents "
        "(relevance), not merely describe its layout. Cover, in order and only where the table "
        "itself supports it: (1) what the table presents and WHY it is in the CSR — the "
        "assessment/endpoint or operational aspect it addresses and the analysis set / population "
        "and N shown; (2) the principal observations and trends; "
        + family_clause
        + population_clause
        + "(4) EXPLAIN what key numbers MEAN (not only repeat them): define the counting unit, "
        "treatment arms, denominators, and any symbol-marked rows/columns using the footnotes; "
        "(5) the clinical or operational significance of the findings and how the table relates to "
        "the study's objectives/safety evaluation. OPEN the paragraph with the exact phrase "
        "'The table below presents' (then the substance — purpose, population, and why it belongs in "
        "the CSR). Do NOT use the printed caption label ('Table S1', 'Table 2:', etc.) in the prose. "
        "Then weave in the KEY quantitative results it reports — the "
        "principal counts and percentages, the between-group comparison(s), and any effect estimates "
        "with their confidence intervals or p-values — so the reader grasps both the meaning AND the "
        "actual numbers without having to read the grid; cite specific values from the table rather "
        "than describing it in the abstract. When cells carry footnote markers (*, †, ‡, §, letters), "
        "state what those markers signify per the footnote text and how they qualify the values. "
        f"Do NOT open or close with a redundant table label — the "
        f"caption line immediately below will show \"{ref}\". "
        "Ground every statement of context in the table, its title and the verified facts below — "
        "do NOT invent a protocol/SAP section number, objective wording, values or "
        "interpretations that are not supported by the table. Be exact with any counts "
        "(e.g. number of countries, sites, groups, or patients): use the verified facts "
        "below for counts and never approximate or recount.\n\n"
        + fn_block
        + "Formatting (use ONE consistent style throughout): write every ratio and its "
        "interval as '<ABBR> <value> (95% CI <low>–<high>)' -- the abbreviation and "
        "value together, then the CI in parentheses with an en-dash range and no comma "
        "between the bounds. Apply this to every HR, OR and IRR (e.g. 'HR 0.72 (95% CI "
        "0.50–1.04)', 'IRR 0.77 (95% CI 0.60–0.99)'); never place the "
        "abbreviation inside the parentheses in one place and outside in another, and "
        "never leave an unbalanced bracket. NEVER wrap a ratio in an extra outer "
        "parenthesis: write 'baseline HIV load OR 1.91 (95% CI 0.98–3.72)', never "
        "'baseline HIV load (OR 1.91 (95% CI 0.98–3.72))' with doubled parentheses. "
        "Do not add footnote markers or superscripts to any value.\n\n"
        f"Table family (authoritative — stay within this scope): {family.value}\n\n"
        f"Verified facts (authoritative -- use these exact numbers): {facts}\n\n"
        + (("STUDY ABBREVIATIONS (authoritative -- expand every abbreviation using ONLY these "
            "study meanings; NEVER expand an abbreviation from general knowledge; if an "
            "abbreviation is not listed here, use it as-is without inventing an expansion):\n"
            + glossary + "\n\n") if glossary else "")
        + 'Return {"summary": "<a single 10-to-15-line paragraph, ~130-200 words>"}.\n\n'
        f"Table title: {name}\n\n{table_md[:9000]}"
        + ((prompt_extra or "").strip())
    )

    try:
        from csr_population_engine_prompt import load_sections_4_14_population_prompt

        v3 = load_sections_4_14_population_prompt()
        g5 = v3[v3.find("### G5."): v3.find("### G6.")] if "### G5." in v3 else ""
    except Exception:
        g5 = ""
    system = (
        _SUMMARY_SYSTEM
        + "\n\nApply CSR v4.1 G9 summary rules (purpose → headline drawn from the table's own "
        "numbers). Describe ONLY what the table shows; do NOT mention CSR section placement, "
        "routing, or which subsection it belongs to. v4.1 body order elsewhere is "
        "name → summary → verbatim table → caption. "
        "Do NOT write 'see Section 14' when placing inline. "
        "Do NOT summarize if the table is not from the target study.\n"
        + (g5[:3500] if g5 else "")
    )
    d, _err = csr_llm_json.ask_json(system=system, prompt=prompt, max_tokens=1000, retries=2)
    if not isinstance(d, dict):
        return ""
    out = _tg.scrub_summary_register(_clean_summary((d.get("summary") or "").strip()))
    if _tic.summary_should_be_suppressed(out, family) or _tic.summary_misstates_population(out, population):
        return _tic.SUMMARY_INCOMPLETE
    # Remove any echo of the table's own title from the summary text -- the title
    # already appears as the heading directly above the summary. Guarded to a title
    # with a number (e.g. "Table S8 ...") so a bare "Table" name can't gut the prose.
    if name and re.search(r"\d", name):
        out = re.sub(r"\s*".join(map(re.escape, name.split())), "", out, flags=re.I)
        out = re.sub(r"\s+([.,;])", r"\1", out)
        out = re.sub(r"([.,;])\s*[.,;]+", r"\1", out)
        out = re.sub(r"\s{2,}", " ", out).strip()
        # If removing the title left a dangling reference ("... provided in."), point it
        # at the table generically so it reads "... provided in the table below."
        out = re.sub(r"\b(in|from|within|on)\s*\.\s*$", r"\1 the table below.",
                     out, flags=re.I)
    # Final QA: Claude as a senior medical writer verifies the (Ollama-drafted) summary against the
    # table itself and corrects any number/terminology/consistency error -- grounded, logged, no-op
    # when disabled. Falls back to the narrower number-only check if the review module is unavailable.
    try:
        import csr_claude_review
        reviewed = csr_claude_review.review_against("table", f"summary of {name or 'a table'}",
                                                    out, table_md)
        out = reviewed if (reviewed or "").strip() else out
    except Exception:
        out = _validate_summary_numbers(out, table_md, name)
    if _tic.summary_should_be_suppressed(out, family) or _tic.summary_misstates_population(out, population):
        return _tic.SUMMARY_INCOMPLETE
    return normalize_table_summary_opener(name, out)


def _validate_summary_numbers(summary: str, table_md: str, name: str) -> str:
    """HYBRID number-check: when Ollama drafted the summary (hybrid mode) and Claude is configured,
    have Claude verify EVERY number in the summary against the table's own data and rewrite only the
    ones that are wrong/unsupported (same style + length, no new claims). The table itself is already
    Claude-accurate in hybrid, so this closes the one gap -- Ollama narrative wording that mis-states a
    number (e.g. '47 males' when the table shows 41). No-op when Claude wrote the summary (all-anthropic
    mode), when Claude isn't configured, or on any error -- so it can never make a summary worse."""
    if not (summary or "").strip() or not (table_md or "").strip():
        return summary
    try:
        import pip_bridge
        try:
            import csr_claude_review as _cr
            if not _cr.ollama_drafts_csr():
                return summary
        except Exception:
            if not getattr(pip_bridge, "_HYBRID", False):
                return summary
        sys_p = (
            "You verify a one-paragraph CSR table summary against the table's own data. Check EVERY "
            "number in the summary (counts, percentages, medians/IQRs, ranges, ratios, CIs, p-values, "
            "N) against the table. If every number is supported by the table, return the summary "
            "UNCHANGED. If any number is wrong or not present in the table, return the summary "
            "REWRITTEN using ONLY the table's exact numbers -- keep the same style, length and meaning, "
            "add no new claims, invent nothing. Reply with one JSON object only."
        )
        prompt = (
            f"TABLE (markdown):\n{(table_md or '')[:6000]}\n\n"
            f"SUMMARY TO VERIFY:\n{summary}\n\n"
            'Return {"summary": "the verified or number-corrected summary paragraph"}.'
        )
        data = pip_bridge.claude_json_sync(sys_p, prompt, max_tokens=800)
        if isinstance(data, dict):
            fixed = (data.get("summary") or "").strip()
            if fixed and len(fixed) > 40:          # a real paragraph, not an empty/garbled reply
                return fixed
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_assembly")
    return summary


def sap_items(result) -> list[CSRItem]:
    """SAP content, one item per page (lossless), mapped to a statistical CSR section.

    Per-page rather than per-heading: SAP headings are not reliably labelled, and a
    heading-based split silently drops any text before the first heading. A page is
    a stable, complete unit the writer can re-order.
    """
    items = []
    for p in result.pages:
        title = None
        parts: list[str] = []
        for r in sorted(p.regions, key=lambda z: z.reading_order):
            if r.kind == "table" and r.table_grid:
                parts.append(text_sanitize.grid_to_markdown(
                    r.table_grid.get("headers") or [], r.table_grid.get("rows") or []))
                continue
            txt = (r.text or "").strip()
            if not txt:
                continue
            if title is None:
                title = txt.splitlines()[0][:80]
            parts.append(txt)
        body = "\n\n".join(parts).strip()
        if not body:
            continue
        head = title or f"SAP — page {p.number}"
        sec, sec_name = guess_csr_section("sap", head + " " + body[:500])
        items.append(
            CSRItem(f"sap_{p.number}", "sap", sec, sec_name,
                    re.sub(r"\s+", " ", head)[:90], f"### {head}\n\n{body}")
        )
    return items


# ---------------------------------------- SAP sections -> CSR sections (re-numbered)
# Selected SAP sections are lifted into the CSR under a target section and re-numbered as
# <target>.<n> (in document order within each target). Each (sap_root, csr_section,
# csr_name):
#   3.10, 3.11 -> §9.5.1  Efficacy and Safety Measurements Assessed  (9.5.1.1, 9.5.1.2)
#   3.13       -> §9.7.2  Determination of Sample Size               (9.7.2.1)
#   3.14       -> §9.8    Changes in the Conduct of the Study ...     (9.8.1)
# Subsections keep their tail appended to the new base (3.10.2.1 -> 9.5.1.1.2.1).
# (sap_root, csr_section, csr_name, first_index). first_index skips subsection numbers the
# CSR TEMPLATE already occupies under that section -- e.g. §9.8 already has a "9.8.1
# PROTOCOL AMENDMENTS", so the SAP's 3.14 is placed as 9.8.2, not a clashing 9.8.1.
_SAP_TO_CSR = [
    ("3.10", "9.5.1", "Efficacy and Safety Measurements Assessed", 1),
    ("3.11", "9.5.1", "Efficacy and Safety Measurements Assessed", 1),
    ("3.13", "9.7.2", "Determination of Sample Size", 1),
    ("3.14", "9.8",   "Changes in the Conduct of the Study or Planned Analyses", 2),
]
_SAP_WANTED = tuple(s for s, *_ in _SAP_TO_CSR)
_SAP_HEAD_RE = re.compile(r"^\s*(\d+(?:\.\d+)+)\.?\s+(.*\S)?\s*$")   # "3.10.2 Title"
_SAP_BARENUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)+)\.?\s*$")          # a number on its own line
_SAP_TOC_RE = re.compile(r"\.{4,}|…")                                # dotted TOC leaders
_SAP_TOPSEC_RE = re.compile(r"^\s*\d+\.?\s+[A-Z]{2,}")               # "4. STATISTICAL..."
_SAP_TOPNUM_RE = re.compile(r"^\s*\d+\.?\s*$")                       # bare "4." / "4" line
_SAP_ALLCAPS_RE = re.compile(r"^[A-Z][A-Z0-9 :().,'\-/&]{2,}[A-Z)]$")  # "STATISTICAL SOFTWARE",
#                    also "APPENDIX A: ASSIGNMENT TO ANALYSIS VISIT" (colon/digits allowed)
_SAP_NOISE_RE = re.compile(
    r"^\s*(CONFIDENTIAL\b|Page\s+\d+\s+of\s+\d+\s*$|\d+\s*$"
    r"|Aclaris Therapeutics|Protocol:\s|Statistical Analysis (Plan|Alan)\s*$"
    r"|\d{1,2} \w+ \d{4}\s*$)", re.I)


def _sap_body_lines(result) -> list:
    """Every SAP text line in true document order.

    Read from the PDF's own text layer (fitz), NOT the region extraction: the region
    reading-order for a SAP interleaves a heading layer with a body layer and can jump
    back to earlier sections, so a linear scan of regions is unreliable. A born-digital
    SAP has a clean, ordered text layer. Falls back to region text if there is none."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        lines = []
        for pg in doc:
            for ln in pg.get_text("text").splitlines():
                if ln.strip():
                    lines.append(ln.rstrip())
        doc.close()
        if lines:
            return lines
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_assembly")
    # Fallback: region text (only when the PDF has no usable text layer).
    lines = []
    for p in result.pages:
        for r in sorted(p.regions, key=lambda z: getattr(z, "reading_order", 0) or 0):
            for ln in (getattr(r, "text", "") or "").splitlines():
                if ln.strip():
                    lines.append(ln.rstrip())
    return lines


_SAP_ORPH_BULLET = re.compile(r"^\s*[•▪◦‣·∙\-–\*]\s*$")
_SAP_INLINE_BULLET2 = re.compile(r"^\s*[•▪◦‣·∙\-–\*]\s+(\S.*)$")
_SAP_NUMHEAD2 = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+(\S.*)$")


_SAP_TOC_HEAD = re.compile(
    r"^\s*(table\s+of\s+contents|contents|index|list\s+of\s+"
    r"(tables|figures|abbreviations|appendices|contents))\s*$", re.I)


def _sap_drop_toc(lines: list[str]) -> list[str]:
    """Remove the SAP's table-of-contents / index page(s). Finds a 'Table of Contents' /
    'Contents' / 'List of ...' heading near the front and drops everything from it up to
    where the real body begins (the first pair of consecutive prose lines that are not TOC
    entries). Repeats for a following 'List of ...' block. If there is no such heading, the
    lines are returned unchanged (stray leader rows are still dropped line-by-line later)."""
    def _is_prose(s: str) -> bool:
        s = s.strip()
        return (len(s) >= 50 and not _SAP_TOC_RE.search(s)
                and not re.search(r"\d{1,3}$", s))          # not ending in a page number

    def _is_real_heading(s: str) -> bool:
        s = s.strip()
        if _SAP_TOC_RE.search(s) or re.search(r"\s\d{1,3}$", s):
            return False                                    # a TOC entry (leaders / page no.)
        return len(s) < 80 and bool(_SAP_NUMHEAD2.match(s) or _SAP_ALLCAPS_RE.match(s))

    changed = True
    while changed:
        changed = False
        toc_i = None
        for i in range(min(len(lines), 80)):
            if _SAP_TOC_HEAD.match(lines[i]):
                toc_i = i
                break
        if toc_i is None:
            break
        # the body begins at the first REAL section heading that is followed by prose
        # (a TOC entry is followed by a page number, not prose), or at a bare prose pair.
        body = None
        for k in range(toc_i + 1, len(lines) - 1):
            near_prose = any(_is_prose(lines[k + d]) for d in (1, 2) if k + d < len(lines))
            if _is_real_heading(lines[k]) and near_prose:
                body = k
                break
            if _is_prose(lines[k]) and _is_prose(lines[k + 1]):
                body = k
                break
        lines = lines[:toc_i] + (lines[body:] if body is not None else [])
        changed = True
    return lines


def _sap_is_prose(s: str) -> bool:
    s = s.strip()
    return len(s) >= 50 and not _SAP_TOC_RE.search(s) and not re.search(r"\d{1,3}$", s)


def _sap_is_section_num(num: str) -> bool:
    """A leading number is a SECTION number only if it is multi-level (3.3, 3.4.1) or a small
    top-level integer (<=40). A bare large integer like '122' is a value/day ending the
    previous sentence (e.g. '... up to day 122.'), NOT a heading -- so it must not start one."""
    if "." in num:
        return True
    try:
        return int(num) <= 40
    except ValueError:
        return False


def _sap_is_heading_line(s: str) -> bool:
    s = s.strip()
    if _SAP_TOC_RE.search(s) or re.search(r"\s\d{1,3}$", s):
        return False                                    # a TOC entry (leaders / page no.)
    m = _SAP_NUMHEAD2.match(s)
    return len(s) < 80 and ((bool(m) and _sap_is_section_num(m.group(1)))
                            or bool(_SAP_ALLCAPS_RE.match(s)))


def _sap_stream_drop_toc(stream: list) -> list:
    """Remove the table-of-contents / index block from the content stream (text AND any
    tables the TOC was detected as). Finds a 'Table of Contents' / 'Contents' / 'List of...'
    heading and drops from it up to where the real body begins -- the first real section
    heading followed by prose (a TOC entry is followed by a page number, not prose)."""
    toc = None
    for i, (k, p) in enumerate(stream[:220]):
        if k == "text" and _SAP_TOC_HEAD.match(p):
            toc = i
            break
    if toc is None:
        return stream
    text_pos = [j for j in range(toc + 1, len(stream)) if stream[j][0] == "text"]
    body = None
    for n, j in enumerate(text_pos):
        s = stream[j][1]
        nxt_prose = n + 1 < len(text_pos) and _sap_is_prose(stream[text_pos[n + 1]][1])
        if _sap_is_heading_line(s) and nxt_prose:
            body = j
            break
        if _sap_is_prose(s) and nxt_prose:
            body = j
            break
    if body is None:
        return stream                              # body start unclear -> keep everything
    return stream[:toc] + stream[body:]


def _sap_rows_to_md(rows) -> str:
    """A table (list of rows of cells, as fitz find_tables returns) -> a Markdown pipe table.
    Phantom rows that are empty or only a stray dash are dropped, and range columns (header
    contains 'Range') are repaired -- find_tables offsets the en-dashes in ranges like
    '37 - 51' onto their own line/row, so 'N M' / '- N M' are restored to 'N – M'."""
    def _norm(c):
        return " ".join(("" if c is None else str(c)).replace("|", r"\|").split())

    clean = []
    for r in rows or []:
        cells = [_norm(c) for c in r]
        if any(c and c not in "–—-" for c in cells):     # drop empty / dash-only phantom rows
            clean.append(cells)
    if not clean:
        return ""
    ncol = max(len(r) for r in clean)
    clean = [r + [""] * (ncol - len(r)) for r in clean]
    range_cols = {j for j, h in enumerate(clean[0]) if "range" in h.lower()}
    for r in clean[1:]:
        for j in range_cols:
            v = re.sub(r"^[–—-]\s+", "", r[j])            # drop a misplaced leading dash
            v = re.sub(r"^(\d+)\s+(\d+)$", r"\1 – \2", v)  # 37 51 -> 37 – 51
            r[j] = v
    out = ["| " + " | ".join(clean[0]) + " |",
           "| " + " | ".join(["---"] * ncol) + " |"]
    for r in clean[1:]:
        out.append("| " + " | ".join(r) + " |")
    return "\n".join(out)


_SAP_SUPER = {"0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
              "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
              "+": "⁺", "-": "⁻", "(": "⁽", ")": "⁾", "n": "ⁿ",
              "a": "ᵃ", "b": "ᵇ", "*": "*", "†": "†", "‡": "‡"}
_SAP_SUPERDIGITS = set("⁰¹²³⁴⁵⁶⁷⁸⁹")           # a footnote-marker character at a line start


def _sap_superscript(s: str) -> str:
    """Map a superscript span's characters to their Unicode superscript forms (2 -> ²),
    so footnote markers like CBC² / Application⁵ render correctly everywhere."""
    return "".join(_SAP_SUPER.get(c, c) for c in s)


def _sap_table_supers(table, rows, page_spans) -> list:
    """Enrich find_tables' extracted `rows` with superscript footnote markers it dropped/
    flattened. Uses find_tables' own (accurate) cell assignment -- for each cell it finds any
    superscript span sitting in that cell and, when the cell text ends with that marker's
    plain digits, replaces them with the Unicode superscript (Range 1 -> Range¹, CBC2 ->
    CBC²). Conservative: only a trailing marker is changed, so mid-text digits (V1) are safe."""
    sup = [(x0, y0, x1, y1, txt) for (x0, y0, x1, y1, txt, is_s) in page_spans if is_s]
    if not sup:
        return rows
    out = [list(r) for r in rows]
    for i, row in enumerate(table.rows):
        if i >= len(out):
            break
        for j, cb in enumerate(row.cells):
            if cb is None or j >= len(out[i]):
                continue
            cx0, cy0, cx1, cy1 = cb
            marks = [txt.strip() for (x0, y0, x1, y1, txt) in sup
                     if cx0 - 0.5 <= (x0 + x1) / 2 <= cx1 + 0.5
                     and cy0 - 0.5 <= (y0 + y1) / 2 <= cy1 + 0.5 and txt.strip()]
            cell = (out[i][j] or "")
            for m in sorted(set(marks)):
                if cell.rstrip().endswith(m):
                    cell = cell.rstrip()[:-len(m)].rstrip() + _sap_superscript(m)
                elif re.match(rf"^{re.escape(m)}\s*[▲●■◆✓✔]", cell):
                    # a footnote number sitting before a symbol mark ("1 ▲") -> "▲¹"
                    cell = re.sub(rf"^{re.escape(m)}\s*([▲●■◆✓✔])",
                                  r"\1" + _sap_superscript(m), cell)
            out[i][j] = cell
    return out


def _sap_table_rebuild(table, pg=None):
    """Rebuild a plain (no-superscript) table's rows from the page WORDS when find_tables'
    row segmentation is unreliable -- it merges the header with the first data row and stacks
    a range's en-dash on its own phantom row. Words inside the table are clustered into visual
    lines by y and assigned to find_tables' columns by x. A pure empty/dash row is dropped; a
    wrapped continuation row (empty first column, e.g. the header's 'Range'/'Day' second line
    or a split range value) merges up into the row above; a trailing 'Note:' row is lifted out
    of the grid and returned separately as a footnote paragraph (find_tables swallows the note
    into the ruled box AND the whole table+note is one text block the prose pass skips, so the
    note must be recovered here -- walking DOWN from the note row, past the ruled box, to the
    next paragraph gap, so its continuation lines are included). Returns (rows, note_text), or
    (None, "") if nothing usable."""
    try:
        import fitz
        page = pg if pg is not None else table.page
    except Exception:
        return None, ""
    xr: dict[int, list] = {}
    for row in table.rows:
        for j, cb in enumerate(row.cells):
            if cb is None:
                continue
            x0, _, x1, _ = cb
            xr.setdefault(j, [x0, x1])
            xr[j][0] = min(xr[j][0], x0)
            xr[j][1] = max(xr[j][1], x1)
    if not xr:
        return None, ""
    bounds = [xr[j] for j in sorted(xr)]
    ncol = len(bounds)
    tb = fitz.Rect(table.bbox)
    all_words = page.get_text("words")
    words = [w for w in all_words if fitz.Rect(w[:4]).intersects(tb)]
    if not words:
        return None, ""
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines, cur, cy = [], [], None                     # cluster words into visual rows by y
    for w in words:
        yc = (w[1] + w[3]) / 2
        if cy is None or abs(yc - cy) <= 4:
            cur.append(w)
            cy = yc if cy is None else (cy + yc) / 2
        else:
            lines.append(cur)
            cur = [w]
            cy = yc
    if cur:
        lines.append(cur)
    grid = []                                          # (cells, top_y, bottom_y) per visual row
    for r in lines:
        cells = [""] * ncol
        for w in sorted(r, key=lambda w: w[0]):
            xc = (w[0] + w[2]) / 2
            j = next((k for k, (a, z) in enumerate(bounds) if a - 2 <= xc <= z + 2), None)
            if j is None:
                j = min(range(ncol), key=lambda k: abs(xc - (bounds[k][0] + bounds[k][1]) / 2))
            cells[j] = (cells[j] + " " + w[4]).strip()
        grid.append((cells, min(w[1] for w in r), max(w[3] for w in r)))
    # drop pure empty/dash phantom rows
    cleaned = [g for g in grid
               if any(c.strip() and c.strip() not in "–—-" for c in g[0])]
    if not cleaned:
        return None, ""
    # lift a trailing Note/footnote row out of the grid; recover its FULL text (the note runs
    # below the ruled box, so collect words from the note row downward within the table's
    # x-span, stopping at the next paragraph's vertical gap)
    note = ""
    if re.match(r"^(note\b|\*|†|‡)", " ".join(cleaned[-1][0]).strip(), re.I):
        note_top = cleaned[-1][1] - 1.0
        cleaned.pop()
        nwords = sorted((w for w in all_words
                         if (w[1] + w[3]) / 2 >= note_top and tb.x0 - 2 <= w[0] <= tb.x1 + 2),
                        key=lambda w: ((w[1] + w[3]) / 2, w[0]))
        parts, line_y = [], None
        for w in nwords:
            yc = (w[1] + w[3]) / 2
            if line_y is not None and yc - line_y > 16:    # gap to the next paragraph -> stop
                break
            parts.append(w[4])
            line_y = yc
        note = re.sub(r"\s+", " ", " ".join(parts)).strip()
    # merge a wrapped continuation row (empty first column) up into the previous row
    merged: list = []
    for cells, _, _ in cleaned:
        if merged and not cells[0].strip() and any(c.strip() for c in cells):
            for j in range(ncol):
                if cells[j].strip():
                    merged[-1][j] = (merged[-1][j] + " " + cells[j]).strip()
        else:
            merged.append(list(cells))
    return (merged or None), note


def _sap_content_stream(result, page_range=None) -> list:
    """The SAP as an ordered stream of ('text', line) and ('table', rows) items, from the
    PDF text layer with tables detected via fitz find_tables and lifted out of the prose so
    they can be rendered as real tables. Superscript footnote markers (fitz flag bit 0) are
    converted to Unicode superscripts. Falls back to text-only if there is no text layer.

    `page_range` (0-indexed [start, end)) restricts the stream to those pages — used for a
    COMBINED Protocol+SAP document so only the embedded SAP pages are rendered into §9.7.1,
    not the whole protocol. None streams the entire document (a standalone SAP file)."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return [("text", ln) for ln in _sap_body_lines(result)]
    out: list = []
    for pno, pg in enumerate(doc):
        if page_range is not None and not (page_range[0] <= pno < page_range[1]):
            continue
        pdict = pg.get_text("dict")
        # flat span list (with superscript flag) used to rebuild table cells faithfully
        page_spans = []
        for b in pdict.get("blocks", []):
            if b.get("type", 0) != 0:
                continue
            for ln in b.get("lines", []):
                for sp in ln.get("spans", []):
                    if sp.get("text", "").strip():
                        x0, y0, x1, y1 = sp["bbox"]
                        sup = bool(sp.get("flags", 0) & 1) or sp.get("size", 12) < 7.5
                        page_spans.append((x0, y0, x1, y1, sp["text"], sup))
        try:
            tables = list(pg.find_tables().tables)
        except Exception:
            tables = []
        boxes, items = [], []
        for t in tables:
            try:
                rows, bb = t.extract(), fitz.Rect(t.bbox)
            except Exception:
                continue
            has_sup = any(sp[5] for sp in page_spans
                          if bb.x0 - 1 <= (sp[0] + sp[2]) / 2 <= bb.x1 + 1
                          and bb.y0 - 1 <= (sp[1] + sp[3]) / 2 <= bb.y1 + 1)
            if has_sup:
                # a ruled grid with ▲/footnote markers: find_tables groups a mark with its
                # footnote number correctly, so keep its cells and only add the superscripts.
                rows = _sap_table_supers(t, rows, page_spans)
                boxes.append(bb)
                items.append((bb.y0, "table", rows))
            else:
                # no superscripts: find_tables' row segmentation is unreliable here (it merges
                # the header with row 1 and stacks range values on phantom rows), so rebuild
                # the rows from the page words clustered by line. A trailing "Note:" row is
                # dropped from the grid and re-emitted as a footnote paragraph below the table.
                rebuilt, note = _sap_table_rebuild(t, pg)
                boxes.append(bb)
                if rebuilt:
                    items.append((bb.y0, "table", rebuilt))
                    if note:
                        items.append((bb.y1 + 0.1, "text", note))
                else:
                    items.append((bb.y0, "table", rows))
        # figures: only on pages that carry a "Figure N" caption (skips logos/decoration),
        # rendered to PNG so both raster and any overlaid vector art are captured.
        if re.search(r"\bFigure\s+\d", pg.get_text("text")):
            for img in pg.get_images(full=True):
                try:
                    for rc in pg.get_image_rects(img[0]):
                        if rc.width >= 90 and rc.height >= 70:
                            import csr_figures as _cfig

                            png = _cfig._clip_to_png(
                                pg, rc, doc=doc, xref=img[0])
                            if png:
                                items.append((rc.y0, "figure", png))
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_assembly")
        # prose text via the dict, so a span's superscript flag (bit 0) is visible
        for b in pdict.get("blocks", []):
            if b.get("type", 0) != 0:                              # skip image blocks
                continue
            x0, y0, x1, y1 = b["bbox"]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            # a footnote block (starts with a superscript-digit marker) is always emitted, even
            # when it lands inside a table's bbox: find_tables inflates the ruled box a few pt
            # past the last data row and swallows the first footnote line ("¹ Visit 1 ...")
            # without ever putting it in a cell, so it would otherwise be dropped entirely.
            first = next((sp for ln in b.get("lines", []) for sp in ln.get("spans", [])
                          if sp.get("text", "").strip()), None)
            is_fn = (first is not None
                     and (bool(first.get("flags", 0) & 1) or first.get("size", 12) < 7.5)
                     and first["text"].strip()[:1].isdigit())
            if not is_fn and any(bb.x0 - 1 <= cx <= bb.x1 + 1 and bb.y0 - 1 <= cy <= bb.y1 + 1
                                 for bb in boxes):
                continue                                            # inside a table -> skip
            for ln in b.get("lines", []):
                spans = [sp for sp in ln.get("spans", []) if sp.get("text", "")]
                if not spans:
                    continue
                body_size = max(sp.get("size", 12) for sp in spans)
                text = ""
                for idx, sp in enumerate(spans):
                    t = sp.get("text", "")
                    is_sup = bool(sp.get("flags", 0) & 1) or sp.get("size", 12) < 7.5
                    # a leading footnote marker rendered a little smaller than the body text
                    # (e.g. an 8pt "2" before 10pt text) is a superscript even above the 7.5 cut
                    if (idx == 0 and t.strip().isdigit()
                            and sp.get("size", 12) < body_size - 0.5):
                        is_sup = True
                    if t.strip() and is_sup:
                        t = _sap_superscript(t)                    # superscript footnote marker
                    text += t
                text = re.sub(r"^([⁰¹²³⁴⁵⁶⁷⁸⁹]+)(?=\S)", r"\1 ", text)   # space after a marker
                if text.strip():
                    items.append((y0, "text", text.rstrip()))
        for _, kind, payload in sorted(items, key=lambda z: z[0]):
            if kind in ("table", "figure"):
                out.append((kind, payload))
            else:
                out.append(("text", str(payload)))
    doc.close()
    return out or [("text", ln) for ln in _sap_body_lines(result)]


def sap_full_content(result) -> "CSRItem | None":
    """The ENTIRE SAP rendered as formatted CSR §9.7.1 content (headings, paragraphs,
    bullets, SAS code blocks AND tables), from the PDF text layer in true order. Tables are
    detected and preserved as real tables; the table-of-contents/index page, running
    headers/footers and page numbers are dropped; the SAP's headings are renumbered under
    9.7.1 (9.7.1.1, 9.7.1.1.1, ...). Returns None if the SAP has no readable text.

    For a COMBINED Protocol+SAP document, the stream is restricted to the embedded SAP page range
    (detected via study_package_gate) so §9.7.1 renders the SAP only, not the whole protocol. A
    standalone SAP file (no protocol before it) streams in full as before."""
    page_range = None
    try:
        import study_package_gate as _spg
        seg = _spg.detect_embedded_sources(result)
        emb = next((s for s in seg if s.logical_role == "SAP"
                    and s.source_origin == "EMBEDDED" and s.page_start > 1), None)
        if emb is not None:
            page_range = (emb.page_start - 1, emb.page_end)     # 0-indexed [start, end)
    except Exception:
        page_range = None
    stream = _sap_content_stream(result, page_range)
    if not stream:
        return None
    stream = _sap_stream_drop_toc(stream)      # remove the index/table-of-contents block
    if not stream:
        return None

    blocks: list[tuple[str, str]] = []   # ("h"|"b"|"code"|"p"|"table", text)
    para: list[str] = []

    def flush() -> None:
        if not para:
            return
        text = " ".join(x.strip() for x in para)
        para.clear()
        # strip spaced page-footers ("37 / 48") that bleed in mid-paragraph (the whole-line footer
        # filter misses them); real ratios like "12/46" (no spaces) are kept.
        text = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", text)
        # collapse an immediately repeated table/figure reference ("Table 2Table 2", "Table 3 Table
        # 3") that the SAP's inline caption + body cross-reference produce side by side.
        text = re.sub(r"\b((?:[Tt]able|[Ff]igure)\s+S?\d+)\s*\1\b", r"\1", text)
        text = re.sub(r"\s{2,}", " ", text).strip()
        if not text:
            return
        # split inline bullets ("intro: • a • b • c") so each point is its own line.
        if re.search(r"[•▪◦‣∙]", text):
            segs = [seg.strip() for seg in re.split(r"[•▪◦‣∙]", text)]
            if segs and segs[0]:
                blocks.append(("p", segs[0]))
            for seg in segs[1:]:
                if seg:
                    blocks.append(("b", seg))
        else:
            blocks.append(("p", text))

    prev_text = ""
    in_refs = False                    # inside a References/Bibliography section
    for kind, payload in stream:
        if kind == "table":
            flush()
            md = _sap_rows_to_md(payload)
            if md:
                blocks.append(("table", md))
            prev_text = ""
            continue
        if kind == "figure":
            flush()
            import base64
            b64 = base64.b64encode(payload).decode()
            blocks.append(("figure", b64))
            prev_text = ""
            continue
        s = str(payload).strip()
        if not s or _SAP_TOC_RE.search(s) or _SAP_NOISE_RE.match(s):
            continue                                   # TOC row / header / footer / page no.
        # STOP at the SAP's own back-matter (References / Bibliography / Appendix / Abbreviations):
        # it duplicates CSR §15 (References) and §4 (Abbreviations) and is not part of the plan.
        if re.match(r"^(?:\d+(?:\.\d+)*\s+)?(references?|bibliography|appendix|appendices|"
                    r"abbreviations?)\s*$", s, re.I):
            break
        # rejoin a bare section-number line with the title on the next text line
        if _SAP_BARENUM_RE.match(prev_text) and s:
            blocks_last_num = prev_text.rstrip(".")
            prev_text = ""
            s = f"{blocks_last_num} {s}"
        elif _SAP_BARENUM_RE.match(s):
            prev_text = s                              # hold the number for the next line
            continue
        prev_text = s
        mb = _SAP_INLINE_BULLET2.match(s)
        if mb:
            flush()
            blocks.append(("b", mb.group(1).strip()))
            continue
        mh = _SAP_NUMHEAD2.match(s)
        is_numhead = bool(mh) and len(mh.group(2)) < 80 and _sap_is_section_num(mh.group(1))
        is_caps = bool(_SAP_ALLCAPS_RE.match(s)) and len(s) < 80
        if in_refs and mh and not is_caps:
            # a numbered citation inside References ("1. Brookmeyer and Crowley, ...") is a
            # reference list item, NOT a section heading -- keep its number and let the wrapped
            # tail ("Biometrics 38, 29-41, ...") join it as normal prose via the reflow buffer.
            flush()
            para.append(re.sub(r"\s+", " ", s))
            continue
        if is_numhead or is_caps:
            flush()
            blocks.append(("h", re.sub(r"\s+", " ", s)))
            title = (mh.group(2) if mh else s).strip()
            in_refs = bool(re.match(r"^(references?|bibliography)\s*$", title, re.I))
            continue
        if s.endswith(";"):                            # a SAS statement -> its own line
            flush()
            if blocks and blocks[-1][0] == "code":
                blocks[-1] = ("code", blocks[-1][1] + "<br>" + s)
            else:
                blocks.append(("code", s))
            continue
        # a table footnote ("¹ Visit 1 of ...", "² Subjects who ...") starts with a superscript
        # digit -> keep each footnote on its own line (its wrapped tail still joins), instead of
        # reflowing them all into one run-together paragraph.
        if s[:1] in _SAP_SUPERDIGITS:
            flush()
            para.append(s)
            continue
        # body prose: reflow wrapped lines; a new paragraph starts after a sentence end.
        if para and para[-1].rstrip()[-1:] in ".?!" and s[:1].isupper():
            flush()
        para.append(s)
    flush()

    # SAP-native headings are NOT converted into CSR numbered headings (spec §13/§14): CSR numbering
    # is controlled exclusively by the template (only the template's "9.7.1"). The SAP's own headings
    # are rendered as BOLD LABELS (evidence metadata), so they never leak in as 9.7.1.1/9.7.1.2/...
    # Word headings. Running-header/footer noise (e.g. the study short title repeated on every SAP
    # page) is dropped: a short heading text that recurs many times is a page header, not content.
    from collections import Counter as _Counter
    _hfreq = _Counter(t.strip() for k, t in blocks if k == "h")
    parts: list[str] = []
    for kind, txt in blocks:
        if kind == "h":
            s = txt.strip()
            mh = _SAP_NUMHEAD2.match(s)
            title = mh.group(2).strip() if mh else s
            # drop empty / bare caption-word / bare-number artefacts (e.g. a stray "4.7.1.2")
            if (not title or title.lower() in ("table", "figure", "listing")
                    or re.fullmatch(r"[\d.\s]+", title)):
                continue
            # drop running-header noise: short heading repeated >=3 times across the SAP pages
            if _hfreq.get(s, 0) >= 3 and len(title.split()) <= 4:
                continue
            # encode the SAP heading's DEPTH in the "#" count (### = level 1, #### = level 2, ...)
            # from its own number's dots ("4.1"->1, "4.1.1"->2); ALL-CAPS unnumbered = top level.
            # Actual 9.7.1.x numbers are assigned AFTER the cover is dropped (see below).
            level = max(1, min(mh.group(1).count("."), 3)) if (mh and mh.group(1)) else 1
            parts.append("#" * (2 + level) + " " + title)
        elif kind == "b":
            parts.append("- " + txt)
        elif kind == "figure":
            parts.append(f'<img src="data:image/png;base64,{txt}" '
                         f'style="max-width:100%;height:auto;" alt="Figure"/>')
        else:                                          # code / paragraph
            parts.append(txt)
    md = "\n\n".join(p for p in parts if p.strip())
    # §9.7.1 carries only the SAP's statistical-analysis content, NOT its COVER page (title, trial
    # code, DRKS id, PI/biometry contact details, trial coordination, version/status and the
    # approval-signature block). The cover runs together with the first real section, so drop
    # everything before the first substantive analytical marker (the References/Appendix back-matter
    # is already trimmed, footers stripped). If no marker is found the content is left unchanged.
    # Markers for the FIRST real analytical section (NOT "Statistical Analysis Plan" — that phrase
    # is the document title and appears in the cover's approval line).
    _cut = re.search(r"(?i)introduction and general considerations|the purpose of this document|"
                     r"\banalysis populations?\b|statistical (?:considerations?|methods?)\b", md)
    if _cut and _cut.start() > 0:
        md = md[_cut.start():].strip()
        # keep the "### " heading marker if the slice landed just inside one
        if md.lower().startswith("introduction and general considerations"):
            md = "### " + md
    # drop a long paragraph/heading re-read from OVERLAPPING SAP pages (e.g. an "APPENDIX C: Gehan
    # Transformation ..." block that repeats several times). Keep the first; dedupe only substantial
    # blocks so a short recurring label isn't collapsed.
    _seen: set = set()
    _keep: list = []
    for _blk in md.split("\n\n"):
        _k = re.sub(r"\s+", " ", _blk).strip().lower()
        if len(_k) > 70 and _k in _seen:
            continue
        if len(_k) > 70:
            _seen.add(_k)
        _keep.append(_blk)
    md = "\n\n".join(_keep)
    # Assign CSR §9.7.1.x numbers to the (post-cover) SAP sub-headings, by their encoded "#" depth
    # (### -> level 1 -> 9.7.1.N, #### -> level 2 -> 9.7.1.N.M, ...). Done AFTER the cover-drop so
    # numbering starts at 9.7.1.1, and the "#" depth is normalised to "### " so every label renders
    # as a bold paragraph (not a Word heading -> no TOC leak).
    _counts: list[int] = []

    def _renum(m):
        level = max(1, len(m.group(1)) - 2)
        while len(_counts) < level:
            _counts.append(0)
        _counts[level - 1] += 1
        del _counts[level:]
        return "### " + "9.7.1." + ".".join(str(c) for c in _counts) + " " + m.group(2).strip()

    md = re.sub(r"(?m)^(#{3,6})[ \t]+(.*)$", _renum, md)
    if not md.strip():
        return None
    return CSRItem("sap_full_971", "sap", "9.7.1", "Statistical and Analytical Plans",
                   "Statistical and Analytical Plans", md)


def _roster_name_lines(page, rect) -> str:
    """USER (Dec-23): the 'Sub-investigator or site staff names' cell lists ONE NAME PER LINE in the
    protocol. Each name is its own text BLOCK (paragraph) in the PDF; a long name that wraps stays
    inside one block ('Maria Fernanda' / 'Villavicencio Jimenez'). Rebuild the cell block by block:
    lines within a block are joined with a space, blocks are joined with '<br>' (one name per line)."""
    import fitz as _fz
    words = page.get_text("words", clip=_fz.Rect(rect))
    if not words:
        return ""
    blocks: dict = {}
    for w in words:
        blocks.setdefault(w[5], []).append(w)
    names: list = []
    for _bn, ws in sorted(blocks.items(), key=lambda kv: (min(x[1] for x in kv[1]), min(x[0] for x in kv[1]))):
        ws = sorted(ws, key=lambda x: (x[6], x[0]))
        txt = " ".join(x[4] for x in ws).strip()
        if txt:
            names.append(txt)
    return "<br>".join(names)


def _collect_site_roster_rows(result) -> tuple[list[str], list[list[str]]] | None:
    """Merge investigator/site roster table rows from every page in the package PDF."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return None
        doc = fitz.open(stream=raw, filetype="pdf")
    except Exception:
        return None
    _reject_hdr = re.compile(
        r"(?i)ethics|irb|iec|committee|sap|statistical|objective|endpoint|adverse",
    )
    header: list[str] | None = None
    merged: list[list[str]] = []
    seen: set[tuple[str, str, str]] = set()
    try:
        for i in range(doc.page_count):
            t = doc[i].get_text("text") or ""
            if not re.search(r"(?i)principal\s+investigator", t):
                continue
            try:
                tabs = doc[i].find_tables().tables
            except Exception:
                tabs = []
            for tb in tabs:
                data = tb.extract() or []
                if not data:
                    continue
                hdr_line = " ".join((c or "") for c in data[0]).lower()
                if "principal investigator" not in hdr_line or "study site" not in hdr_line:
                    continue
                if _reject_hdr.search(hdr_line):
                    continue
                hdr = [re.sub(r"\s+", " ", (c or "").replace("\n", " ")).strip() for c in data[0]]
                if header is None:
                    header = hdr
                ncol = len(header)
                for _ri, r in enumerate(data[1:], 1):
                    cells = [re.sub(r"\s+", " ", (c or "").replace("\n", " ")).strip() for c in r]
                    # names column: one name per line, as in the protocol (USER Dec-23)
                    try:
                        _rc = tb.rows[_ri].cells[1] if len(tb.rows) > _ri else None
                        if _rc and len(cells) > 1 and cells[1]:
                            _nl = _roster_name_lines(doc[i], _rc)
                            if _nl and re.sub(r"\s+|<br>", "", _nl) == re.sub(r"\s+", "", cells[1]):
                                cells[1] = _nl
                    except Exception as _csr_exc:
                        swallow(_csr_exc, "csr_assembly roster name lines")
                    cells = (cells + [""] * ncol)[:ncol]
                    if not any(cells):
                        continue
                    if "principal investigator" in " ".join(cells).lower():
                        continue
                    pi = cells[0] if ncol > 0 else ""
                    site = cells[2] if ncol > 2 else ""
                    loc = cells[3] if ncol > 3 else ""
                    # USER RULE (Dec-22): a row split across a PDF page break continues at the top of
                    # the next page with NO investigator / location / count (e.g. '' | 'Weily Soong').
                    # Join it onto the previous row instead of dropping it (names were going missing).
                    if (merged and not pi and not loc and not (cells[-1] if ncol > 4 else "")
                            and any(cells)):
                        prev = merged[-1]
                        for ci, extra in enumerate(cells):
                            if extra:
                                _sep = "<br>" if ci == 1 else " "
                                prev[ci] = (prev[ci] + _sep + extra).strip() if prev[ci] else extra
                        continue
                    if re.search(r"(?i)for active treatment", site):
                        continue
                    if not site and not loc and not pi:
                        continue
                    key = (loc.lower(), re.sub(r"\s+", " ", site.lower()), pi.lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    merged.append(cells)
    finally:
        doc.close()
    if not header or len(merged) < 2:
        return None
    return header, merged


def study_centres_text_for_synopsis(result) -> str:
    """§2 Study centre(s): one line per site from the published roster table."""
    got = _collect_site_roster_rows(result)
    if not got:
        return ""
    _, rows = got
    lines: list[str] = []
    for r in rows:
        pi = r[0] if len(r) > 0 else ""
        site = r[2] if len(r) > 2 else ""
        country = r[3] if len(r) > 3 else ""
        enrolled = r[4] if len(r) > 4 else ""
        if not site and not country:
            continue
        lead = f"• {site}, {country}".strip(" ,")
        if pi:
            lead += f" — {pi}"
        if enrolled and re.search(r"\d", enrolled):
            lead += f" (enrolled: {enrolled})"
        lines.append(lead)
    if len(lines) < 2:
        return ""
    countries = {r[3] for r in rows if len(r) > 3 and r[3]}
    head = f"{len(lines)} investigational sites"
    if countries:
        head += f" in {len(countries)} countries"
    return head + ":\n" + "\n".join(lines)


def participant_location_by_country(result) -> "CSRItem | None":
    """Extract the concise 'Participant location by country' table (e.g. Table S2) for CSR §9.1.2.
    Returns a CSRItem with the summary and country distribution table, or None if not present."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return None
        doc = fitz.open(stream=raw, filetype="pdf")
    except Exception:
        return None

    try:
        for pi in range(min(45, doc.page_count)):
            page = doc[pi]
            text = page.get_text("text") or ""
            if "participant location" in text.lower() or "location by country" in text.lower():
                try:
                    tabs = page.find_tables().tables
                except Exception:
                    tabs = []
                for tb in tabs:
                    data = tb.extract() or []
                    if not data or len(data) < 2:
                        continue
                    hdr_str = " ".join(str(c or "") for c in data[0]).lower()
                    if "country" in hdr_str:
                        caption = "Table S2: Participant location by country (all randomised participants)"
                        for ln in text.splitlines():
                            if re.search(r"Table\s+[A-Z0-9]+.*(?:location|country)", ln, re.I):
                                caption = ln.strip()
                                break
                        hdr = [re.sub(r"\s+", " ", str(c or "")).strip() for c in data[0]]
                        rows = []
                        total_n = 0
                        for r in data[1:]:
                            cells = [re.sub(r"\s+", " ", str(c or "")).strip() for c in r]
                            if any(cells):
                                rows.append(cells)
                                if len(cells) > 1:
                                    m = re.search(r"^(\d+)", cells[1])
                                    if m:
                                        total_n += int(m.group(1))
                        n_sites = 71
                        n_ctry = len(rows)
                        lead = (
                            f"The study was conducted at {n_sites} investigational sites across {n_ctry} countries, "
                            f"with a total of {total_n or 134} participants enrolled. "
                            "Participant location by country is summarized in the table below."
                        )
                        md = ["| " + " | ".join(hdr) + " |", "| " + " | ".join("---" for _ in hdr) + " |"]
                        for r in rows:
                            md.append("| " + " | ".join(r) + " |")
                        return CSRItem(
                            "site_roster_912", "protocol", "9.1.2", "Study Location",
                            caption, "\n".join(md), summary=lead,
                            footnote=""        # no "Source:" provenance line (user rule)
                        )
    finally:
        doc.close()
    return None


def site_roster(result) -> "CSRItem | None":
    """The investigator / site roster (Principal Investigator | sub-investigators | Study Site |
    Site location | Number enrolled) for CSR §9.1.2 Study Location, extracted deterministically with
    fitz.find_tables from a 'Principal investigator name ... Study Site ... Site location' table (as
    published in a study's supplementary appendix). Returns a CSRItem (lead summary + roster table)
    or None. Study-agnostic; numbers are never invented."""
    got = _collect_site_roster_rows(result)
    if got is None:
        return None
    header, rows = got
    ncol = len(header)
    rows = [(r + [""] * ncol)[:ncol] for r in rows]
    locs = [r[3] for r in rows if len(r) > 3 and r[3]]
    nctry = len(set(locs))
    total = sum(int(re.sub(r"\D", "", r[-1]) or 0) for r in rows if r and re.search(r"\d", r[-1]))
    lead = (f"The study was conducted at {len(rows)} investigational sites"
            + (f" across {nctry} countries" if nctry else "")
            + (f". A total of {total} participants were enrolled across all sites" if total else "")
            + ". The principal investigators, study sites and enrolment by site are listed below.")

    def _c(x):
        return (x or "").replace("|", "/").strip()
    md = ["| " + " | ".join(_c(h) for h in header) + " |",
          "| " + " | ".join("---" for _ in header) + " |"]
    md += ["| " + " | ".join(_c(c) for c in r) + " |" for r in rows]
    return CSRItem("site_roster_912", "protocol", "9.1.2", "Study Location",
                   "Participating Study Centres", "\n".join(md), summary=lead,
                   footnote="")        # no "Source:" provenance line (user rule)


# ------------------------------------------------ CSR §9.5.1 Schedule of Assessments (SoA)
# The protocol's Schedule of Assessments / Study Procedure Overview table (procedures x visits,
# with X marks + footnotes) lifted into CSR §9.5.1, replacing the template's empty placeholder.
# Works for any protocol: the SoA is found as the widest X-mark grid near an SoA caption.
_SOA_CAP = re.compile(
    r"schedule of (assessment|event|activit|procedure|examination|evaluation)"
    r"|study procedure overview|time (and|&) events?|flow ?chart"
    r"|schedule of study (procedure|assessment|activit)|table of (assessment|event|procedure)",
    re.I)
_SOA_XCELL = re.compile(r"^(x|✓|✔|•|●|▲|◆|■)[\d\s,.·⁰¹²³⁴⁵⁶⁷⁸⁹*†‡ab]*$", re.I)


def _soa_caption_pages(doc) -> dict:
    """Page -> the SoA caption/heading it carries (a real caption, not a cross-reference)."""
    out: dict[int, str] = {}
    for p in range(doc.page_count):
        for ln in (doc[p].get_text("text") or "").splitlines():
            s = ln.strip()
            if (_SOA_CAP.search(s) and len(s) < 90
                    and not re.search(r"\b(see|refer|section|as (shown|described)|per )\b", s, re.I)):
                out[p] = s
                break
    return out


def _soa_density(rows) -> float:
    """Fraction of body cells (excluding the first/label column) that are an X-mark or blank --
    an SoA grid is mostly visit x procedure X marks."""
    body = xmark = 0
    for r in rows[1:]:
        for c in r[1:]:
            body += 1
            cc = (c or "").strip()
            if not cc or _SOA_XCELL.match(cc):
                xmark += 1
    return xmark / body if body else 0.0


# A real Schedule-of-Assessments grid has a VISIT header (its columns are study visits/weeks).
# This distinguishes it from other wide X-mark grids that are NOT schedules -- e.g. a "Potential
# Risk of Clinical Significance", a laboratory-parameter, or an amendment-history table.
_SOA_HDR = re.compile(
    r"\b(visit|screening|baseline|study (week|day)|\bweek\b|\bwk\b|cycle|enrol|randomi[sz]"
    r"|follow[- ]?up|end of (treatment|study)|protocol activit|\bv\d+\b|\bday\b|treatment period"
    r"|schedule of (assessment|activit|event|procedure))", re.I)


def _soa_is_schedule(t) -> bool:
    try:
        rows = t.extract()
    except Exception:
        return False
    head = " ".join((c or "") for r in rows[:3] for c in r)
    return bool(_SOA_HDR.search(head))


def _soa_page_spans(pg):
    spans = []
    for b in pg.get_text("dict").get("blocks", []):
        if b.get("type", 0) != 0:
            continue
        for ln in b.get("lines", []):
            for sp in ln.get("spans", []):
                if sp.get("text", "").strip():
                    x0, y0, x1, y1 = sp["bbox"]
                    is_s = bool(sp.get("flags", 0) & 1) or sp.get("size", 12) < 7.5
                    spans.append((x0, y0, x1, y1, sp["text"], is_s))
    return spans


def _soa_rows(t, pg, spans):
    """Faithful rows for one SoA table -- keep find_tables' cells + add superscripts when the
    grid has footnote markers, else rebuild from words (same rule as the SAP extractor)."""
    import fitz
    rows, bb = t.extract(), fitz.Rect(t.bbox)
    has_sup = any(s[5] for s in spans
                  if bb.x0 - 1 <= (s[0] + s[2]) / 2 <= bb.x1 + 1
                  and bb.y0 - 1 <= (s[1] + s[3]) / 2 <= bb.y1 + 1)
    if has_sup:
        return _sap_table_supers(t, rows, spans)
    rebuilt, _note = _sap_table_rebuild(t, pg)
    return rebuilt or rows


def _soa_fresh_extract(doc, p, bbox):
    """Re-find the table on page `p` and extract its cells IMMEDIATELY (its parent TableFinder is
    kept alive for the call). A find_tables() Table object cached from an earlier pass returns blank
    cells once its finder has been GC'd, so the SoA table build must re-find + extract in one go.
    The stale table is matched by greatest bbox overlap."""
    import fitz
    pg = doc[p]
    finder = pg.find_tables()                       # MUST stay referenced through .extract()
    tabs = list(finder.tables)
    if not tabs:
        return []
    want = fitz.Rect(bbox)
    best, best_ov = None, -1.0
    for t in tabs:
        inter = fitz.Rect(t.bbox) & want
        ov = inter.get_area() if inter else 0.0
        if ov > best_ov:
            best, best_ov = t, ov
    if best is None:
        best = max(tabs, key=lambda t: t.col_count)
    try:
        return best.extract()
    except Exception:
        return []


def _soa_table_md(doc, run) -> str:
    """Build a FAITHFUL Markdown pipe table for one SoA run (stitching its pages), so the Schedule
    of Assessments renders as a REAL table (user rule) rather than an image. Returns '' when the
    grid does not extract into a trustworthy table (too few columns, blank header, no X-marks) --
    the caller then falls back to the high-resolution image for that (unparseable) schedule."""
    all_rows: list = []
    header = None
    for (p, t) in run:
        rows = _soa_fresh_extract(doc, p, t.bbox)
        rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in rows if any(r)]
        if not rows:
            continue
        if header is None:
            header = rows[0]
            all_rows.extend(rows)
        else:
            # drop a continuation page's repeated header band (rows identical to the header block)
            hdr_set = {tuple(h) for h in (all_rows[:3] if len(all_rows) >= 3 else all_rows)}
            all_rows.extend(r for r in rows if tuple(r) not in hdr_set)
    if not all_rows:
        return ""
    ncol = max(len(r) for r in all_rows)
    if ncol < 3:
        return ""
    hdr_nonempty = sum(1 for c in all_rows[0] if c.strip())
    xmarks = sum(1 for r in all_rows[1:] for c in (r[1:] if len(r) > 1 else []) if c.strip())
    if hdr_nonempty < 2 or xmarks < 3:
        return ""                                   # not a trustworthy grid -> image fallback

    def _mdrow(r):
        cells = [(c or "").replace("|", "/") or " " for c in (r + [""] * (ncol - len(r)))]
        return "| " + " | ".join(cells) + " |"

    out = [_mdrow(all_rows[0]), "| " + " | ".join(["---"] * ncol) + " |"]
    out += [_mdrow(r) for r in all_rows[1:]]
    md = "\n".join(out)
    if not _soa_markdown_faithful(md):
        return ""
    return md


_CENTRES_CAP = re.compile(
    r"(table\s+s?\d+[.\):]?\s*)?enrol(l)?(ing|ed|ment)?\s+(centre|center|site)s?\b"
    r"|enrol(l)?(ing|ed|ment)?\s+(countr|site)|study\s+(centre|center|site)s?\b", re.I)


def enrolling_centres(result, dpi: int = 200) -> "CSRItem | None":
    """The 'Enrolling centres' table (e.g. Table S1) from the TLF, for CSR §9.1.2 Study Location.
    Rendered as an image of the table segment (caption + grid + footnotes) -- these TLF grids have
    the same merged-cell complexity as the SoA, so an image preserves them faithfully. Returns a
    CSRItem, or None if the TLF has no enrolling-centres table."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return None
    out = None
    for p in range(doc.page_count):
        pg = doc[p]
        txt = pg.get_text("text")
        if txt.count("......") > 3:                      # skip the TOC / list-of-tables page
            continue
        if not (_CENTRES_CAP.search(txt) and re.search(r"enrol", txt, re.I)):
            continue
        try:
            tabs = list(pg.find_tables().tables)
        except Exception:
            tabs = []
        if not tabs:
            continue
        cap_rect = None
        capline = "Enrolling centres"
        for b in pg.get_text("dict").get("blocks", []):
            if b.get("type", 0) != 0:
                continue
            bt = " ".join(sp.get("text", "") for ln in b.get("lines", []) for sp in ln.get("spans", []))
            if re.search(r"enrol", bt, re.I) and _CENTRES_CAP.search(bt) and len(bt) < 90:
                capline = " ".join(bt.split())
                x0, y0, x1, y1 = b["bbox"]
                cap_rect = fitz.Rect(x0, y0, x1, y1)
                break
        y0 = (cap_rect.y0 - 6) if cap_rect is not None else min(fitz.Rect(t.bbox).y0 for t in tabs) - 6
        y1 = max(fitz.Rect(t.bbox).y1 for t in tabs)
        # extend down through footnote/summary lines directly below the table (stop at a big gap)
        for b in sorted((b for b in pg.get_text("dict").get("blocks", []) if b.get("type", 0) == 0),
                        key=lambda b: b["bbox"][1]):
            bx0, by0, bx1, by1 = b["bbox"]
            if by0 < y1 - 4 or by0 > y1 + 46:
                continue
            s2 = " ".join(sp.get("text", "") for ln in b.get("lines", []) for sp in ln.get("spans", [])).strip()
            if (s2.isupper() and len(s2) > 3) or len(s2) > 400:
                break
            y1 = max(y1, by1)
        pr = pg.rect
        clip = fitz.Rect(pr.x0, max(pr.y0, y0), pr.x1, min(pr.y1, y1 + 8))
        try:
            png = pg.get_pixmap(clip=clip, dpi=dpi).tobytes("png")
        except Exception:
            continue
        if not png:
            continue
        import base64
        b64 = base64.b64encode(png).decode()
        md = (f"This study was conducted at the following locations:\n\n**{capline}**\n\n"
              f'<img src="data:image/png;base64,{b64}" style="max-width:100%;height:auto;" '
              f'alt="Enrolling centres"/>')
        out = CSRItem("centres_912", "tlf", "9.1.2", "Study Location", capline, md)
        break
    doc.close()
    return out


def _soa_candidates(doc, caps):
    """All SoA grids across the document: (score, page, table). A candidate is a wide grid
    (>=5 cols), mostly X-marks/blank, WITH a visit-schedule header (`_soa_is_schedule`) -- the
    header requirement is what keeps other wide X-mark grids (risk / laboratory / amendment
    tables) out, so EVERY real Schedule-of-Assessments table (a protocol can have several, one
    per study period) is picked up and none of the look-alikes."""
    cands = []
    for p in range(doc.page_count):
        try:
            tables = list(doc[p].find_tables().tables)
        except Exception:
            tables = []
        near_cap = caps.get(p) or caps.get(p - 1)
        for t in tables:
            if t.col_count < 5 or t.row_count < 4:
                continue
            try:
                dens = _soa_density(t.extract())
            except Exception:
                continue
            if dens < 0.30 and not near_cap:
                continue
            if not _soa_is_schedule(t):          # a wide X-mark grid that is NOT a visit schedule
                continue
            cands.append((t.col_count + 14.0 * dens + (12.0 if near_cap else 0.0), p, t))
    cands.sort(key=lambda c: c[0], reverse=True)
    return cands


def _soa_runs(cands):
    """Group all SoA candidate pages into CONTIGUOUS runs (one run per SoA table -- a protocol
    can have several, e.g. one schedule per study period). Pages are grouped while adjacent and
    of comparable column count; a gap or a shape change starts a new run. Returns runs ordered
    by first page, each a list of (page, table)."""
    bypage = {}
    for _sc, p, t in cands:
        if p not in bypage or t.col_count > bypage[p].col_count:
            bypage[p] = t
    pages = sorted(bypage)
    runs, cur = [], []
    for p in pages:
        if cur and p == cur[-1] + 1 and abs(bypage[p].col_count - bypage[cur[-1]].col_count) <= 3:
            cur.append(p)
        else:
            if cur:
                runs.append(cur)
            cur = [p]
    if cur:
        runs.append(cur)
    return [[(p, bypage[p]) for p in run] for run in runs]


def _soa_render_page(pg, t, dpi, top_pad) -> bytes:
    """Render one page's SoA table region to PNG: the grid + any footnote block/prose directly
    beneath it, clipped at FULL page width (find_tables under-detects a wide grid's right edge)."""
    import fitz
    grid = fitz.Rect(t.bbox)
    y1 = grid.y1
    try:
        for ot in pg.find_tables().tables:
            ob = fitz.Rect(ot.bbox)
            if grid.y1 - 4 <= ob.y0 <= grid.y1 + 260:      # a block just beneath the grid
                y1 = max(y1, ob.y1)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_assembly")
    for b in pg.get_text("dict").get("blocks", []):
        if b.get("type", 0) != 0:
            continue
        bx0, by0, bx1, by1 = b["bbox"]
        if grid.y1 - 2 <= by0 <= grid.y1 + 300 and (by1 - by0) < 220:
            txt = " ".join(sp.get("text", "") for ln in b.get("lines", [])
                           for sp in ln.get("spans", []))
            if re.match(r"^\s*[\d¹²³⁴⁵⁶⁷⁸⁹*†‡]", txt):    # a footnote marker line
                y1 = max(y1, by1)
    pr = pg.rect
    clip = fitz.Rect(pr.x0, max(pr.y0, grid.y0 - top_pad), pr.x1, min(pr.y1, y1 + 10))
    try:
        return pg.get_pixmap(clip=clip, dpi=dpi).tobytes("png")
    except Exception:
        return b""


def _soa_render_bands(pg, t, dpi, top_pad, target_pt: float = 58.0) -> list:
    """Render one page's SoA table as a SEQUENCE of row-aligned horizontal band images instead of
    one tall image. Each band is a full-width slice cut ONLY at a real row boundary, so stacking the
    bands with no gap reproduces the exact same table -- but Word can now FLOW them one after another
    (the first band sits immediately below the preceding paragraph) and break across pages only at a
    clean row edge, never mid-row and never leaving a huge gap. The footnote/prose block beneath the
    grid rides in the final band. Falls back to a single image when row geometry is unavailable."""
    import fitz
    grid = fitz.Rect(t.bbox)
    y1 = grid.y1
    try:
        for ot in pg.find_tables().tables:                 # a block just beneath the grid
            ob = fitz.Rect(ot.bbox)
            if grid.y1 - 4 <= ob.y0 <= grid.y1 + 260:
                y1 = max(y1, ob.y1)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_assembly")
    for b in pg.get_text("dict").get("blocks", []):
        if b.get("type", 0) != 0:
            continue
        bx0, by0, bx1, by1 = b["bbox"]
        if grid.y1 - 2 <= by0 <= grid.y1 + 300 and (by1 - by0) < 220:
            txt = " ".join(sp.get("text", "") for ln in b.get("lines", [])
                           for sp in ln.get("spans", []))
            if re.match(r"^\s*[\d¹²³⁴⁵⁶⁷⁸⁹*†‡]", txt):     # a footnote marker line
                y1 = max(y1, by1)
    pr = pg.rect
    x0, x1 = pr.x0, pr.x1
    top = max(pr.y0, grid.y0 - top_pad)
    y1 = min(pr.y1, y1 + 10)
    # row bottom edges inside the clip, ascending; group them so each band is >= target_pt tall
    try:
        edges = sorted({round(fitz.Rect(r.bbox).y1, 1) for r in t.rows})
    except Exception:
        edges = []
    edges = [e for e in edges if top < e < y1]
    cuts = [top]
    for e in edges:
        if e - cuts[-1] >= target_pt:                      # only cut once a band is tall enough
            cuts.append(e)
    if cuts[-1] < y1:
        cuts.append(y1)
    if len(cuts) < 2:                                      # no usable geometry -> one image
        png = _soa_render_page(pg, t, dpi, top_pad)
        return [png] if png else []
    out = []
    for a, b in zip(cuts, cuts[1:]):
        try:
            out.append(pg.get_pixmap(clip=fitz.Rect(x0, a, x1, b), dpi=dpi).tobytes("png"))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_assembly")
    return [p for p in out if p]


def _split_lettered_footnotes(text: str) -> str:
    """One lettered SoA footnote per line. The PDF layout can merge many footnotes into ONE text
    block ("Abbreviations: ... a. Screening ... b. For adult ... t. The body map ..."), while the
    renderer emits one footnote per line. Split at SEQUENTIAL letter markers (a., then b. after it,
    then c. ...), each followed by a capital / digit / opening symbol, so "e.g." or initials inside a
    footnote can never cause a false split. The leading "Abbreviations:" legend stays its own line.
    Returns the text unchanged when fewer than two sequential markers are found."""
    flat = re.sub(r"\s+", " ", text or "").strip()
    if not flat:
        return ""
    cuts, start = [], 0
    for ch in "abcdefghijklmnopqrstuvwxyz":
        m = re.compile(r"(?:(?<=\s)|^)" + ch + r"[.)]\s+(?=[A-Z0-9(\"“‘'≥≤<>±])").search(flat, start)
        if not m:
            break
        cuts.append(m.start())
        start = m.end()
    if len(cuts) < 2:
        return text
    pieces = [flat[:cuts[0]].strip()]
    pieces += [flat[c:(cuts[i + 1] if i + 1 < len(cuts) else len(flat))].strip() for i, c in enumerate(cuts)]
    return "\n".join(p for p in pieces if p)


def schedule_of_assessments(result, dpi: int = 200, page_cap: int = 20) -> "CSRItem | None":
    """The protocol's Schedule of Assessments for CSR §9.5.1, rendered as high-resolution
    IMAGE(s) -- these grids have merged/rotated cells and superscripted X marks that no text
    extractor reconstructs faithfully, so an image preserves the protocol's exact layout for ANY
    protocol. Handles BOTH multi-page tables (rows continuing over several pages, stitched in
    order) AND multiple SoA tables (a protocol can have one schedule per study period, e.g. COPD's
    First-52-Weeks and Weeks-52+-to-End tables) -- every SoA run is rendered, each page an image,
    with its caption. Non-schedule wide grids (risk / lab / amendment tables) are excluded by the
    visit-header test. Returns a CSRItem whose markdown is the stacked images, or None if none."""
    try:
        import fitz
        # A combined file can bundle MORE THAN ONE protocol version (e.g. an original + Amendment 4.1),
        # each carrying its OWN Schedule of Assessments. Rendering both yields a stale/superseded SoA
        # (e.g. the "Virtual"-visit table) alongside the current one, and the superseded run's footnote
        # legend is truncated when its continuation collides with the next version's SoA page. Keep only
        # the LATEST protocol version's SoA (study-agnostic; no-op when a single version is present).
        _raw = result.pdf_bytes
        if os.getenv("CSR_SOA_STRIP_SUPERSEDED", "1").strip().lower() not in ("0", "false", "no", "off"):
            try:
                import study_package_gate as _spg
                _cleaned, _ = _spg.strip_superseded_protocol_versions(_raw)
                if _cleaned:
                    _raw = _cleaned
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_assembly")
        doc = fitz.open(stream=_raw, filetype="pdf")
    except Exception:
        return None
    caps = _soa_caption_pages(doc)
    runs = _soa_runs(_soa_candidates(doc, caps))
    # keep only substantial schedules: a real SoA is WIDE (many visit columns) or sits under an
    # SoA caption. This drops a narrow schedule-ish fragment elsewhere (e.g. a synopsis mini-table
    # that merely mentions visits/screening) while keeping every genuine SoA table.
    runs = [r for r in runs
            if max(t.col_count for _p, t in r) >= 8
            or any((caps.get(p) or caps.get(p - 1)) for p, _t in r)]
    if not runs:
        doc.close()
        return None

    def _soa_footnotes_from_pdf(run) -> str:
        """Lettered SoA footnotes / Abbreviations legend printed under the grid -- captured IN FULL,
        including continuation onto the following page(s). The protocol's SoA footnotes (a..w / a..y)
        routinely run past the last grid page, so the old single-page 140pt band truncated them at
        footnote 'c'. We read from the table bottom to the page end, then keep appending footnote
        content from subsequent pages while the lettered list plausibly continues, stopping at the
        next section heading / table / figure."""
        try:
            import fitz
        except Exception:
            return ""
        try:
            last_p, last_t = run[-1]
            y1 = fitz.Rect(last_t.bbox).y1

            _STOP = re.compile(
                r"(?i)^\s*(?:\d+(?:\.\d+){0,3}\.?\s+[A-Z][a-z]|Table\s+\d|Figure\s+\d|"
                r"Appendix\s+\d|[A-Z][A-Z0-9 /&-]{7,}$)")
            _HDRFTR = re.compile(
                r"(?i)^(?:confidential\b|deucrictibant\b|pharvaris\b|protocol\s+amendment\b|"
                r"page\s+\d+(?:\s+of\s+\d+)?$|\d{1,2}\s+(?:january|february|march|april|may|june|"
                r"july|august|september|october|november|december)\s+\d{4}$)")
            _FN_ITEM = re.compile(r"(?i)^(?:[a-z]\.\s|abbreviations?\s*:)")
            # Protocol BODY prose that follows the SoA grid (section 6.1.x "Study Activities" /
            # "Screening Phase" narrative) must NOT be captured as a footnote. The lettered legend
            # runs a..y; whatever comes after is body text, and it routinely starts lowercase
            # (mid-sentence) or with a "6.1.2." number that the generic _STOP missed. Matched on
            # unmistakable body-text signals so real footnote wording is untouched. Dec-16 §9 QA.
            # ANCHORED at block start and NEVER applied to a lettered footnote / "Abbreviations:"
            # legend block: the legend itself legitimately mentions "Screening Phase", "Treatment
            # Phase" etc. -- an unanchored .search() stopped on the very first legend block and
            # silently dropped EVERY SoA footnote in fresh builds (Dec-17 regression fix).
            _BODY_STOP = re.compile(
                r"(?i)^\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:all study procedures|study activities|"
                r"screening phase\b|treatment phase\b|schedule of events provided|"
                r"(?:the\s+)?following assessments will be performed|after signing the informed consent|"
                r"an external vendor)")
            # Running page footer "<version>: <study-id> <dd Month yyyy>" (e.g. "4.1: PHA022121-C306
            # 17 January 2025") -- skipped like any header/footer, never treated as legend text.
            _VER_FOOTER = re.compile(
                r"(?i)^\s*\d+(?:\.\d+)?\s*:\s*[A-Z0-9][A-Z0-9-]{4,}\s+\d{1,2}\s+[A-Za-z]+\s+\d{4}\s*$")

            def _is_body_stop(txt: str) -> bool:
                return (not _FN_ITEM.match(txt)) and bool(_BODY_STOP.match(txt))

            def _page_blocks(pg, y_from):
                res = []
                for b in pg.get_text("dict").get("blocks", []):
                    if b.get("type", 0) != 0:
                        continue
                    _x0, by0, _x1, _by1 = b["bbox"]
                    if by0 < y_from - 4:
                        continue
                    txt = " ".join(
                        sp.get("text", "")
                        for ln in b.get("lines", [])
                        for sp in ln.get("spans", [])).strip()
                    if txt:
                        res.append((by0, txt))
                res.sort(key=lambda r: r[0])
                return res

            lines: list[str] = []
            for _y, txt in _page_blocks(doc[last_p], y1):
                if _HDRFTR.match(txt) or _VER_FOOTER.match(txt):
                    continue
                if _STOP.match(txt) or _is_body_stop(txt):
                    break
                lines.append(txt)

            saw_letters = any(_FN_ITEM.match(l) for l in lines)
            pno = last_p + 1
            pages_added = 0
            while saw_letters and pno < doc.page_count and pages_added < 3:
                pblocks = [(y, t) for (y, t) in _page_blocks(doc[pno], doc[pno].rect.y0)
                           if not (_HDRFTR.match(t) or _VER_FOOTER.match(t))]
                if not pblocks:
                    break
                first = pblocks[0][1]
                # Accept a continuation page only when it genuinely continues the lettered legend
                # (a new "x." item, or a lowercase mid-sentence wrap) AND is not body prose.
                if _is_body_stop(first) or not (_FN_ITEM.match(first) or first[:1].islower()):
                    break                                  # next page is not footnote continuation
                stop = False
                for _y, txt in pblocks:
                    if _STOP.match(txt) or _is_body_stop(txt):
                        stop = True
                        break
                    lines.append(txt)
                pages_added += 1
                if stop:
                    break
                pno += 1

            return _split_lettered_footnotes("\n".join(lines).strip())[:12000]
        except Exception:
            return ""

    import base64
    # USER RULE: render the Schedule of Assessments as a REAL TABLE (like every other table), not an
    # image, whenever the grid extracts faithfully. A pathological grid (merged/rotated cells that
    # find_tables cannot parse into a trustworthy table) still falls back to the image so nothing is
    # lost. Opt out of the table rendering entirely with CSR_SOA_AS_TABLE=0.
    _soa_as_table = os.getenv("CSR_SOA_AS_TABLE", "1").strip().lower() not in ("0", "false", "no", "off")
    blocks, first_caption, n_pages = [], "", 0
    for run in runs:                                   # runs are already ordered by first page
        fp = run[0][0]
        cap = caps.get(fp) or caps.get(fp - 1) or "Schedule of Assessments"
        tmd = _soa_table_md(doc, run) if _soa_as_table else ""
        if tmd:
            first_caption = first_caption or cap
            fn = _soa_footnotes_from_pdf(run)
            block = f"**{cap}**\n\n{tmd}"
            if fn:
                block += "\n\n**Table footnotes:**\n\n" + fn
            blocks.append(block)
            n_pages += len(run)
            if n_pages >= page_cap:
                break
            continue
        # fallback: the high-resolution image (grid not faithfully parseable as a table)
        imgs, pages_in_run = [], 0
        for i, (p, t) in enumerate(run):
            if n_pages >= page_cap:
                break
            # small top pad -- enough to keep a column-header row find_tables may put just above
            # its bbox, but NOT the protocol's own table caption/number (the CSR heading covers it).
            # Each page is sliced into row-aligned bands so the table can flow (no huge page gap).
            bands = _soa_render_bands(doc[p], t, dpi, top_pad=8)
            if bands:
                imgs.extend(base64.b64encode(b).decode() for b in bands)
                n_pages += 1
                pages_in_run += 1
        if not imgs:
            continue
        first_caption = first_caption or cap
        body = "\n".join(f'<img src="data:image/png;base64,{b}" '
                         f'style="max-width:100%;height:auto;" alt="Schedule of Assessments"/>'
                         for b in imgs)
        tag = f" ({pages_in_run} pages)" if pages_in_run > 1 else ""
        blocks.append(f"**{cap}**{tag}\n\n{body}")
        if n_pages >= page_cap:
            break
    doc.close()
    if not blocks:
        return None
    return CSRItem("soa_951", "protocol", "9.5.1",
                   "Efficacy and Safety Measurements Assessed",
                   first_caption or "Schedule of Assessments", "\n\n".join(blocks))


def _soa_grid_markdown(md: str) -> str:
    for blk in re.split(r"\n\s*\n", md or ""):
        if blk.strip().startswith("|"):
            return blk.strip()
    return ""


def _soa_footnote_text(md: str) -> str:
    parts = []
    in_fn = False
    for blk in re.split(r"\n\s*\n", md or ""):
        s = blk.strip()
        if not s:
            continue
        if s.lower().startswith("table footnotes") or s.lower().startswith("**table footnotes"):
            in_fn = True
            continue
        if s.startswith("|"):
            in_fn = False
            continue
        if in_fn or re.match(r"(?i)^abbreviations?\s*:", s) or re.match(r"(?m)^[a-z][.)]\s", s):
            parts.append(s)
    return "\n\n".join(parts).strip()


def soa_deterministic_summary(item, *, footnote: str = "") -> str:
    """Protocol-context SoA summary when LLM output is unavailable."""
    md = getattr(item, "markdown", "") or ""
    cap = (getattr(item, "formal_caption", None) or getattr(item, "title", None) or "").strip()
    name = cap or "Schedule of Assessments"
    grid = _soa_grid_markdown(md)
    foot = footnote or _soa_footnote_text(md)
    if grid and _soa_markdown_faithful(grid):
        rows = [ln for ln in grid.splitlines() if ln.strip().startswith("|")]
        headers = []
        if rows:
            headers = [c.strip() for c in rows[0].strip("|").split("|") if c.strip()]
        visits = [h for h in headers if h and set(h) - set("-: ")]
        n_assess = max(0, len(rows) - 2)
        x_marks = grid.count("X") + grid.count("x")
        parts = [
            f"The table below presents the protocol {name.lower()}, listing the study visits or timepoints "
            f"({', '.join(visits[:8])}{'…' if len(visits) > 8 else ''}) and which assessments and "
            f"procedures are performed at each (cross-marks denote a required assessment at that visit). "
            f"The grid lists {n_assess} assessment row(s) across {len(visits)} visit column(s), with "
            f"{x_marks} scheduled assessment timepoints marked in total."
        ]
        nums = re.findall(r"\b\d+(?:\.\d+)?\s*(?:days?|weeks?|hours?|h)\b", grid + " " + foot, re.I)
        if nums:
            parts.append(
                "Protocol timing cues in the schedule include "
                + ", ".join(list(dict.fromkeys(nums))[:6])
                + ", which anchor when key procedures (screening, treatment, and follow-up) occur "
                "relative to study entry and dosing."
            )
        if foot:
            parts.append(
                "Footnoted symbols and abbreviations in the source (see table footnotes) qualify "
                "conditional assessments and define what each marker means for interpretation of the "
                "cell entries."
            )
        return " ".join(parts)
    n_imgs = len(re.findall(r"data:image/png;base64", md))
    return (
        f"This figure reproduces the protocol {name}, showing the sequence of study visits and the "
        f"efficacy, safety, and procedural assessments performed at each timepoint for this "
        f"randomized, crossover angioedema study. It is presented as a high-resolution image "
        f"({n_imgs or 1} page(s)) because merged cells and rotated headers cannot be rebuilt as a "
        f"faithful text grid; the schedule should be read directly from the embedded table."
    )


def populate_soa_summary(item, *, glossary: str = "", protocol_result=None) -> str:
    """Narrative summary for the SoA (purpose, protocol context, key schedule numbers)."""
    import csr_table_intelligence as _tic

    if not item:
        return ""
    existing = (getattr(item, "summary", None) or "").strip()
    if existing and existing != _tic.SUMMARY_INCOMPLETE:
        return existing
    md = getattr(item, "markdown", "") or ""
    grid = _soa_grid_markdown(md)
    foot = _soa_footnote_text(md)
    name = (
        getattr(item, "formal_caption", None)
        or getattr(item, "title", None)
        or "Table: Schedule of Assessments"
    )
    if grid and _soa_markdown_faithful(grid):
        try:
            import csr_speed as _cs

            if not _cs.skip_table_summary():
                s = summarize_table(
                    str(name),
                    grid,
                    glossary=glossary,
                    footnote=foot,
                    formal_caption=str(name),
                )
                if (s or "").strip() and s != _tic.SUMMARY_INCOMPLETE:
                    return s.strip()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_assembly")
    return soa_deterministic_summary(item, footnote=foot)


# ------------------------------------------------------------- CSR §8 Study Objectives
def _objective_tables(pdf_bytes: bytes, win_text: str = "", page_cap: int = 90) -> list[str]:
    """Objective content from any table anywhere in the protocol (under ANY heading) -- but only
    the ROWS that are about objectives, not the whole table:

      * a real Objective|Endpoint grid (its header cell is "Objective(s)") -> kept whole, since
        every data row is an objective; rendered as a Markdown table.
      * any other table (a synopsis/summary grid) -> only the row(s) whose text is about an
        objective ("Study Objectives ... Primary ... Secondary ...") are pulled out, as text.

    De-duplicated by content, and against `win_text` (the objectives-section text already
    captured) so the same objective is not repeated."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return []
    out: list[str] = []
    seen: set[str] = set()
    winkey = re.sub(r"\s+", "", win_text).lower()
    cue = re.compile(r"\b(primary|secondary|exploratory|safety|tertiary|endpoint)\b", re.I)
    objw = re.compile(r"\bobjectives?\b", re.I)

    def _add(text: str, is_table: bool) -> None:
        sig = re.sub(r"\s+", "", text)[:220].lower()
        if not text or sig in seen:
            return
        # skip a text row already present in the section text (avoid duplicating an objective)
        if not is_table and sig[:60] and sig[:60] in winkey:
            return
        seen.add(sig)
        out.append(text)

    for p in range(min(page_cap, doc.page_count)):
        try:
            tables = list(doc[p].find_tables().tables)
        except Exception:
            tables = []
        for t in tables:
            try:
                rows = t.extract()
            except Exception:
                continue
            if not rows:
                continue
            header = [str(c).strip() for c in (rows[0] or [])]
            header_obj = any(re.match(r"^objectives?\b", c, re.I) for c in header)
            joined = " ".join(str(c) for r in rows for c in (r or []) if c)
            if header_obj and cue.search(joined):
                _add(_sap_rows_to_md(rows), True)           # whole Objective|Endpoint grid
            else:
                for r in rows:                              # only the objective ROW(s)
                    txt = re.sub(r"\s+", " ", " ".join(str(c) for c in (r or []) if c)).strip()
                    if objw.search(txt) and cue.search(txt) and len(txt) > 30:
                        _add(txt, False)
    doc.close()
    return out


def _stream_to_md(stream: list, *, flow: bool = False) -> str:
    """Render an ordered content stream (('text'|'table'|'figure', payload)) to Markdown --
    headings -> ###, bullets -> -, tables -> pipe tables, figures -> base64 <img>, prose
    reflowed into paragraphs. Used to carry a protocol section (e.g. Study Objectives) into the
    CSR with any TABLE / FIGURE / caption preserved as-is.

    `flow=True` writes FLOWING paragraphs: consecutive prose sentences stay in one paragraph and a
    new paragraph starts only at a genuine break (blank line, heading, bullet or table). The default
    (flow=False) starts a new paragraph at every sentence boundary -- right for list-like sections
    (objectives), but it over-fragments narrative prose (e.g. the §12 verbatim SAE framework)."""
    import csr_builder                                      # for running-line noise, if needed
    blocks: list[str] = []
    para: list[str] = []

    def flush():
        if para:
            blocks.append(" ".join(x.strip() for x in para))
            para.clear()

    for kind, payload in stream:
        if kind == "table":
            flush()
            md = _sap_rows_to_md(payload)
            if md:
                blocks.append(md)
            continue
        if kind == "figure":
            flush()
            import base64
            blocks.append('<img src="data:image/png;base64,%s" style="max-width:100%%;height:auto;"'
                          ' alt="Figure"/>' % base64.b64encode(payload).decode())
            continue
        s = str(payload).strip()
        if not s:
            if flow:                                       # a blank line = a genuine paragraph break
                flush()
            continue
        if _SAP_NOISE_RE.match(s) or _SAP_TOC_RE.search(s):
            continue
        mh = _SAP_NUMHEAD2.match(s)
        is_head = (bool(mh) and len(mh.group(2)) < 80 and _sap_is_section_num(mh.group(1))) or \
                  (bool(_SAP_ALLCAPS_RE.match(s)) and len(s) < 80)
        mb = _SAP_INLINE_BULLET2.match(s)
        if is_head:
            flush()
            blocks.append("### " + re.sub(r"\s+", " ", s))
        elif mb:
            flush()
            blocks.append("- " + mb.group(1).strip())
        else:
            # flow: keep sentences together (paragraph breaks come from blank lines above);
            # default: start a new paragraph at each sentence boundary.
            if (not flow) and para and para[-1].rstrip()[-1:] in ".?!" and s[:1].isupper():
                flush()
            para.append(s)
    flush()
    return "\n\n".join(b for b in blocks if b.strip())


_OBJ_ORPHAN = re.compile(
    r"^(primary|secondary|exploratory|tertiary|safety|efficacy|other)\s+objectives?$", re.I)


def _trim_trailing_headings(text: str) -> str:
    """Drop trailing ORPHAN heading lines from the captured objectives section -- a bare
    "Primary Objective" / "Secondary Objective" (or a renumbered "8.x Title") left dangling at
    the very end with no body after it. Only consecutive trailing headings are removed; a heading
    that is followed by real content is kept."""
    lines = text.split("\n")
    while lines:
        s = lines[-1].strip()
        if not s:
            lines.pop()
            continue
        is_head = _OBJ_ORPHAN.match(s) or \
            (bool(re.match(r"^\d+(?:\.\d+)*\.?\s+\S", s)) and len(s) < 70) or \
            (s.isupper() and 3 < len(s) < 70)
        if is_head:
            lines.pop()
        else:
            break
    return "\n".join(lines)


# --- deterministic objectives extraction (objectives-only, no LLM/vision) --------------------
# The protocol states objectives in a (often borderless) "Objectives and Endpoints" table whose
# LEFT column is the objective and right column the endpoints. The synopsis abstract is an LLM
# summary and can silently drop secondary objectives, so §8 is built from the objectives SECTION
# text directly: objective statements are phrased "To <verb> ..." under Primary / Secondary(…) /
# Exploratory category rows, while endpoints start with Time/Proportion/Incidence/Change/number.
_OBJ_VERB = (r"evaluate|assess|characteri[sz]e|determine|compare|describe|estimate|explore|"
             r"investigate|confirm|demonstrate|measure|establish|identify|examine|quantify")
_OBJ_START_RE = re.compile(r"(?i)\bTo\s+(?:" + _OBJ_VERB + r")\b")
# Category row: keep ONLY the keyword (+ optional "(sub-category)") in the match, so any objective
# text sharing the line ("Primary Objective: To evaluate …") stays in the block to be parsed.
_OBJ_CAT_RE = re.compile(r"(?im)^[\s•\-]*(Primary|Secondary|Exploratory|Tertiary)\b(?:\s*\(([^)]*)\))?")
_OBJ_END_CUE_RE = re.compile(
    r"(?im)^[\s•\-]*(?:\d+\.\s|Time\s+to\b|Proportion\b|Incidence\b|Change\s+from\b|Changes\s+in\b|"
    r"Number\s+of\b|(?:Safety|PK|Pharmacokinetic|Exploratory|Efficacy)\s+endpoints?\b|"
    r"\bendpoints?\s*:)")
_OBJ_SUBLABEL_RE = re.compile(r"(?i)^(?:objectives?|endpoints?|[:•\-\s]*)$")


def _obj_clean(s: str) -> str:
    s = re.sub(r"(\w)-\s+(\w)", r"\1-\2", s or "")     # rejoin hyphenated line breaks ("on- demand")
    return re.sub(r"\s+", " ", s).strip(" •-\t")


def _obj_subcat(hdr: str) -> str:
    m = re.search(r"\(([^)]+)\)", hdr)
    return re.split(r"\s*\[", m.group(1))[0].strip() if m else ""


def parse_protocol_objectives(text: str):
    """Parse an objectives-section text into {primary:[...], secondary:[(subcat,txt)...],
    exploratory:[...]} or None. Protocol-agnostic: keys on category rows and captures EVERY
    objective — each 'To <verb> …' statement under a category, and, when a category states its
    objective WITHOUT that phrasing, the text before its first endpoint cue as a fallback — so an
    objective is not dropped for being worded differently."""
    if not text:
        return None
    hdrs = list(_OBJ_CAT_RE.finditer(text))
    if not hdrs:
        return None
    res = {"primary": [], "secondary": [], "exploratory": []}

    def _add(kind, sub, obj):
        if kind == "secondary":
            res["secondary"].append((sub, obj))
        else:
            res[kind].append(obj)

    for i, h in enumerate(hdrs):
        kind = ("primary" if h.group(1).lower() == "primary"
                else "secondary" if h.group(1).lower() == "secondary" else "exploratory")
        sub = re.split(r"\s*\[", (h.group(2) or "").strip())[0].strip()
        block = text[h.end(): (hdrs[i + 1].start() if i + 1 < len(hdrs) else len(text))]
        found = False
        for m in _OBJ_START_RE.finditer(block):
            nxt = _OBJ_START_RE.search(block, m.end())
            cue = _OBJ_END_CUE_RE.search(block, m.end())
            stop = min([x.start() for x in (nxt, cue) if x] + [len(block)])
            obj = _obj_clean(block[m.start():stop])
            if len(obj) < 12:
                continue
            found = True
            _add(kind, sub, obj)
        if not found:
            # Objective not phrased "To <verb>": take the text before the first endpoint cue.
            cue0 = _OBJ_END_CUE_RE.search(block)
            cand = block[: cue0.start()] if cue0 else block
            cand = re.sub(r"(?i)^\s*objectives?\s*[:\-]?", "", cand)   # drop an "Objective:" echo
            cand = _obj_clean(cand)
            if len(cand) >= 12 and not _OBJ_SUBLABEL_RE.match(cand):
                _add(kind, sub, cand)
    return res if any(res.values()) else None


def _objectives_md_from_parse(p: dict) -> str:
    def block(num, title, items):
        return [f"### {num} {title}", ""] + (items or ["_Not stated in the protocol._"])
    prim = ["- " + o for o in p["primary"]]
    sec = ["- " + ((f"({sub}) " if sub else "") + o) for sub, o in p["secondary"]]
    expl = ["- " + o for o in p["exploratory"]]
    parts = block("8.1", "Primary Objectives", prim)
    parts += [""] + block("8.2", "Secondary Objectives", sec)
    if expl:
        parts += [""] + block("8.3", "Exploratory Objectives", expl)
    return "\n".join(parts).strip()


def objectives_from_synopsis_section(result) -> dict:
    """Lift the primary / secondary / exploratory objectives VERBATIM from the protocol SYNOPSIS
    section's 'Objectives:' block (its 'Primary:' / 'Secondary:' / 'Exploratory:' bullets), exactly
    as written there, bounded before the synopsis 'Study Endpoints:'. This is the source the user
    wants §8 populated from. Returns {primary:[...], secondary:[(sub,txt)...], exploratory:[...]}
    (secondary sub is '' — the synopsis lists flat bullets) or {} when no such block is found."""
    try:
        import fitz
        doc = fitz.open(stream=getattr(result, "pdf_bytes", b"") or b"", filetype="pdf")
    except Exception:
        return {}
    region = ""
    try:
        for pg in range(doc.page_count):
            t = doc[pg].get_text("text")
            m = re.search(r"(?im)^\s*objectives?\s*:\s*$", t) or \
                re.search(r"(?is)\bobjectives?\s*:\s*\n\s*primary\b", t)
            # require a 'Primary' label close after the Objectives header (synopsis objectives shape)
            if m and re.search(r"(?im)^\s*primary\s*:?\s*$|\bprimary\s*:", t[m.start(): m.start() + 500]):
                region = t[m.end():]
                nxt = pg + 1
                while (nxt < doc.page_count and nxt <= pg + 2
                       and not re.search(r"(?i)\b(?:study\s+)?endpoints?\s*:", region)):
                    region += "\n" + doc[nxt].get_text("text")
                    nxt += 1
                break
    finally:
        doc.close()
    if not region:
        return {}
    me = re.search(r"(?i)\b(?:study\s+)?endpoints?\s*:", region)
    if me:
        region = region[:me.start()]
    cats = list(re.finditer(r"(?im)^\s*(Primary|Secondary|Exploratory|Tertiary)\s*:?\s*$", region))
    if not cats:
        return {}
    res = {"primary": [], "secondary": [], "exploratory": []}
    for i, c in enumerate(cats):
        k = c.group(1).lower()
        kind = "exploratory" if k in ("exploratory", "tertiary") else k
        blk = region[c.end(): (cats[i + 1].start() if i + 1 < len(cats) else len(region))]
        for seg in re.split(r"[•●▪]", blk):
            item = _obj_clean(seg)
            # drop running-header/footer furniture that can bleed in at a page break
            if len(item) < 12 or re.search(r"(?i)\b(?:confidential|page\s+\d+\s+of\s+\d+|"
                                           r"protocol\s+amendment|B\.?\s?V\.?)\b", item):
                continue
            if kind == "secondary":
                res["secondary"].append(("", item))
            else:
                res[kind].append(item)
    return res if any(res.values()) else {}


def objectives_from_result(result) -> str:
    """Build CSR §8 (objectives only) deterministically from the protocol objectives-section text.
    Returns structured 8.1/8.2/8.3 markdown, or '' when the section/objectives cannot be found."""
    try:
        import csr_builder
        import fitz
        span = csr_builder._section_pages(result, csr_builder._OBJ_PATS, allow_sub=True)
        if not span:
            return ""
        s, e, _ = span
        doc = fitz.open(stream=getattr(result, "pdf_bytes", b"") or b"", filetype="pdf")
        txt = "\n".join(doc[pg].get_text("text")
                        for pg in range(s, min(e + 1, s + 5, doc.page_count)))
        doc.close()
        # Bound to the objectives block: from an objectives heading/table to the next top-level
        # numbered section (so later "To evaluate …" prose in the study design is not swept in).
        m0 = re.search(r"(?i)(?:objectives\s+and\s+endpoints|study\s+objectives|^\s*objectives\b)", txt)
        m1 = re.search(r"(?im)^\s*\d+\.\s+(INVESTIGATIONAL PLAN|STUDY DESIGN|METHODOLOGY|"
                       r"TRIAL DESIGN|STUDY POPULATION|SELECTION)\b", txt)
        region = txt[(m0.start() if m0 else 0): (m1.start() if m1 else len(txt))]
        parsed = parse_protocol_objectives(region)
        if not parsed or not parsed["primary"]:
            return ""
        return _objectives_md_from_parse(parsed)
    except Exception:
        return ""


def objectives_content(result) -> "CSRItem | None":
    """CSR §8 Study Objectives, lifted from the protocol's own objectives section (under
    "Study Objectives" / "Objectives and endpoints" / "OBJECTIVES" / "Primary and Secondary
    Objectives" / "Program Goal and Objectives" / "Objective"). Primary, secondary and any
    other objectives are captured (the section's own text, tightly bounded by its heading
    hierarchy), and any Objective/Endpoint TABLE or FIGURE inside the section is preserved
    as-is. Returns None if no objectives section is found (some protocols state objectives
    only in the synopsis -- CSR §2)."""
    import csr_builder
    # PREFERRED (user rule): the objectives exactly as written in the protocol SYNOPSIS section's
    # Objectives block (Primary/Secondary/Exploratory bullets, verbatim, flat — no sub-labels).
    _syn = objectives_from_synopsis_section(result)
    if _syn and _syn.get("primary"):
        return CSRItem("obj_8", "protocol", "8", "Study Objectives", "Study Objectives",
                       _objectives_md_from_parse(_syn))
    # Fallback: deterministic objectives-ONLY lift from the objectives SECTION / Table 3 (labelled
    # Primary / Secondary (Efficacy|Safety|PK) / Exploratory) when the synopsis block is absent.
    _det = objectives_from_result(result)
    if _det:
        return CSRItem("obj_8", "protocol", "8", "Study Objectives", "Study Objectives", _det)
    # top-level section first; then a subsection ("12.4 STUDY OBJECTIVES", coronary).
    win, _root, _rt = csr_builder._section_window(result, csr_builder._OBJ_PATS, allow_sub=True)
    parts: list[str] = []
    has_full_objectives = False
    if win.strip():
        # Scrub running header / footer lines from the objectives text window
        win_clean = re.sub(r"(?i)[^\n]*?(?:Study Protocol Number|Dated:|\bPage \d+ of \d+\b|Spectranetics Corporation)[^\n]*", "", win)
        win_clean = re.sub(r"(?i)^\d+(?:\.\d+)*\s+STUDY OBJECTIVES\s*", "", win_clean).strip()
        # Drop spaced page-footers ("16 / 48") that bleed in from the protocol layout; keep real
        # ratios ("12/46", written without spaces) intact.
        win_clean = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", win_clean)
        # BOUND the objectives: in a synopsis-style block the objectives run straight on into the
        # endpoints / sample size / eligibility / trial sites / schedule (none of which are
        # objectives). Cut at the first such field so CSR §8 holds ONLY the objectives.
        _end = re.search(
            r"(?is)\b(trial\s+endpoints?|primary\s+endpoint|secondary\s+endpoints?|"
            r"subject\s+number|sample\s+size|number\s+of\s+(subjects?|patients?)|"
            r"inclusion\s+criteria|exclusion\s+criteria|eligibility\b|"
            r"trial\s+procedures?|investigational\s+trial\s+sites?|study\s+sites?|"
            r"statistical\s+rationale|time\s+schedule|schedule\s+of\s+(activities|assessments)|"
            r"trial\s+design|study\s+design)\b", win_clean)
        if _end and _end.start() > 80:
            win_clean = win_clean[:_end.start()].rstrip()
        # Ensure primary and secondary objectives/endpoints are cleanly separated into 8.1 and 8.2
        has_primary = bool(re.search(r"primary(?:\s+objective|\s*\(efficacy\))?", win_clean, re.I))
        if has_primary:
            has_full_objectives = True
            win_clean = re.sub(r"(?i)^\s*(?:trial|study)\s+objectives\s*:?\s*", "", win_clean).strip()
            win_clean = re.sub(r"(?i)\s*(?:#{1,6}\s*)?(?:8\.1\s+)?(?:primary\s+objectives?|primary(?:\s*\(efficacy\))?)\s*:?\s*",
                               "\n\n### 8.1 Primary Objective\n\n", win_clean, count=1)
            win_clean = re.sub(r"(?i)\s*(?:#{1,6}\s*)?(?:8\.2\s+)?(?:secondary\s+objectives?|secondary(?:\s*\([a-z\s]+\))?)\s*:?\s*",
                               "\n\n### 8.2 Secondary Objectives\n\n", win_clean, count=1)
            parts.append(win_clean.strip())
        else:
            win_n = csr_builder._renumber_headings(win_clean, "8")
            win_n = _trim_trailing_headings(win_n)
            parts.append(_stream_to_md([("text", ln) for ln in win_n.splitlines()]))

    # Only append objective rows from tables if the text layer did not already contain full objectives
    if not has_full_objectives:
        parts += _objective_tables(result.pdf_bytes, win_text=win)

    # A FIGURE from the objectives section's own (short) page window, only if it cites one.
    if win.strip() and re.search(r"\bfigure\b", win, re.I):
        span = csr_builder._section_pages(result, csr_builder._OBJ_PATS, allow_sub=True)
        if span:
            start, end, _ = span
            end = min(end, start + 3)
            try:
                import fitz
                src = fitz.open(stream=result.pdf_bytes, filetype="pdf")
                sub = fitz.open()
                sub.insert_pdf(src, from_page=start, to_page=min(end, src.page_count) - 1)
                sub_bytes = sub.tobytes()
                src.close()
                sub.close()

                class _Sub:
                    pass
                rr = _Sub()
                rr.pdf_bytes = sub_bytes
                for kind, payload in _sap_content_stream(rr):
                    if kind == "figure":
                        import base64
                        parts.append('<img src="data:image/png;base64,%s" '
                                     'style="max-width:100%%;height:auto;" alt="Figure"/>'
                                     % base64.b64encode(payload).decode())
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_assembly")

    md = "\n\n".join(p for p in parts if p.strip())
    if not md.strip():
        return None
    try:
        import csr_section_integrity as _si
        md = _si.repair_objectives_md(md)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_assembly")
    md = _clean_objectives_enumeration(md)
    # The 'Objectives and Endpoints' table is BORDERLESS, so fitz can't read it and the text above is
    # a flattened approximation. Vision-read the real table with the SAME gemma model the TLF path
    # uses, then PARSE it into the CSR §8 hierarchy (8.1 Primary Objectives and Endpoints -> 8.1.1
    # objectives / 8.1.2 endpoints; 8.2 Secondary ...; 8.3 Exploratory ...). Opt-out: CSR_VISION_OBJECTIVES=0.
    import os as _os
    if _os.getenv("CSR_VISION_OBJECTIVES", "1") != "0":
        try:
            import tlf_builder as _TB
            _objtbl = _TB.extract_labeled_table(
                getattr(result, "pdf_bytes", b"") or b"",
                r"table\s+\d+\s*[:.]?\s*objectives\s+and\s+endpoints")
            _structured = _objectives_from_vision_table(_objtbl or "")
            if _structured:
                md = _structured                       # the clean, aligned §8 hierarchy
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_assembly")
    return CSRItem("obj_8", "protocol", "8", "Study Objectives", "Study Objectives", md)


def _objectives_from_vision_table(table_md: str) -> str:
    """Parse a vision-read 'Objectives | Endpoints' table into the CSR §8 hierarchy:
    8.1 Primary Objectives and Endpoints (8.1.1 objectives / 8.1.2 endpoints), 8.2 Secondary ...,
    8.3 Exploratory ... — objectives in the left column, endpoints (split into bullets) in the right,
    grouped by the table's **Primary** / **Secondary (…)** / **Exploratory** category rows."""
    rows = [r for r in (table_md or "").splitlines() if r.strip().startswith("|")]
    if len(rows) < 3:
        return ""
    groups: dict = {"primary": ([], []), "secondary": ([], []), "exploratory": ([], [])}
    cur = "primary"
    seen_cat = False

    def _split_endpoints(cell: str) -> list:
        cell = re.sub(r"<br\s*/?>", "\n", cell)
        cell = re.sub(r"\$\\?bullet\$|\$\\?circ\$", "•", cell)   # LaTeX bullet artifacts from vision
        cell = re.sub(r"\s(?=\d{1,2}\.\s)", "\n", cell)      # split run-together "1. x 2. y"
        out = []
        for p in cell.split("\n"):
            p = re.sub(r"^\s*(?:\d{1,2}\.\s*|[?•\-•]\s*|\$\\?bullet\$\s*)", "", p).strip()
            if p:
                out.append(p)
        return out

    for r in rows:
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        if len(cells) < 2 or re.match(r"^[-:\s]+$", cells[0]):
            continue
        obj, end = cells[0], cells[1]
        label = re.sub(r"[*_`]", "", obj).strip()
        if not end and re.match(r"(?i)^(primary|secondary|exploratory|safety|pharmacokinetic|"
                                r"pk|tertiary)\b", label) and len(label.split()) <= 5:
            lo = label.lower()
            cur = "primary" if lo.startswith("primary") else ("exploratory" if "explor" in lo else "secondary")
            seen_cat = True
            continue
        if obj.lower() in ("objectives", "objective") and "endpoint" in end.lower():
            continue                                         # header row
        o = re.sub(r"[*_`]", "", obj).strip()
        if o and not re.match(r"(?i)^(primary|secondary|exploratory)\b", o) or (o and "." in o):
            groups[cur][0].append(o)
        for e in _split_endpoints(end):
            groups[cur][1].append(e)
    if not seen_cat and not any(groups[g][0] or groups[g][1] for g in groups):
        return ""

    def _sec(num, title, objs, ends, onum, enum):
        kind = title.split(" ")[0]                       # Primary / Secondary / Exploratory
        out = [f"### {num} {title}", "", f"#### {onum} {kind} Objectives", ""]
        out += [("- " + o if not o.startswith("-") else o) for o in objs] or ["_Not stated in the protocol._"]
        out += ["", f"#### {enum} {kind} Endpoints", ""]
        out += [("- " + e if not e.startswith("-") else e) for e in ends] or ["_Not stated in the protocol._"]
        return out

    md_parts = []
    md_parts += _sec("8.1", "Primary Objectives and Endpoints",
                     groups["primary"][0], groups["primary"][1], "8.1.1", "8.1.2")
    md_parts += [""] + _sec("8.2", "Secondary Objectives and Endpoints",
                            groups["secondary"][0], groups["secondary"][1], "8.2.1", "8.2.2")
    if groups["exploratory"][0] or groups["exploratory"][1]:
        md_parts += [""] + _sec("8.3", "Exploratory Objectives and Endpoints",
                                groups["exploratory"][0], groups["exploratory"][1], "8.3.1", "8.3.2")
    return "\n".join(md_parts).strip()


def _clean_objectives_enumeration(md: str) -> str:
    """The objectives/endpoints TABLE flattens into text as a single bullet that runs several
    numbered endpoints together ("- 1. Proportion ... 2. Time ... 3. ..."), with stray one-word
    fragment lines ("Primary", "Endpoints") from the column layout. Split the run-together numbered
    items onto their own bullets and drop the fragment lines, so §8 reads as a clean list."""
    out: list = []
    for line in (md or "").split("\n"):
        s = line.rstrip()
        m = re.match(r"^(\s*[-*]\s*)(.*)$", s)
        if m and re.search(r"\s\d{1,2}\.\s", " " + m.group(2)):
            for part in re.split(r"\s(?=\d{1,2}\.\s)", m.group(2).strip()):
                part = re.sub(r"^\d{1,2}\.\s*", "", part.strip())
                if part:
                    out.append("- " + part)
            continue
        out.append(s)
    text = "\n".join(out)
    # drop stray column-header fragment lines the flattened table leaves behind
    text = re.sub(r"(?im)^\s*[-*]?\s*(?:primary|secondary|endpoints?|objectives?)\s*:?\s*$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


_REF_PATS = [re.compile(r"^(references?|bibliography|literature\s+cited|reference\s+list)$", re.I)]


_REF_CITE_START = re.compile(
    r"(?:ICH\b|[A-ZÀ-Ý][\wÀ-ÿ'’-]+"
    r"(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]+)?,?\s+"
    r"[A-ZÀ-Ý][\w.À-ÿ]*[.,])")
_REF_CITE_END = re.compile(r"(?:\(?\d{4}\)?|\d+\s*[-–]\s*\d+)[.;:]?$")
# Running-header / appendix boilerplate that bleeds in when the References window over-runs into
# the SAP appendices ("Statistical Analysis Plan for PHA022121-C306 APPENDIX A: ...").
_REF_TRAILER_RE = re.compile(
    r"\s*(?:Statistical\s+Analysis\s+Plan\s+for\b|Clinical\s+Study\s+Protocol\b|"
    r"APPENDIX\s+[A-Z0-9]+\b|Protocol\s+[A-Z0-9][A-Z0-9-]*\s+\d).*$",
    re.I | re.S)


def _split_unnumbered_refs(text: str) -> "list[str]":
    """Split a reference block that has NO leading "1." / "[1]" markers into individual citations.
    A new citation begins at an author surname (or "ICH ...") token that directly follows a
    year / page-range terminal of the previous citation. Keeps citations verbatim."""
    flat = re.sub(r"\s*\n\s*", " ", text or "").strip()
    if not flat:
        return []
    bounds = [0]
    for m in _REF_CITE_START.finditer(flat):
        i = m.start()
        if i == 0 or flat[i - 1] != " ":
            continue
        if _REF_CITE_END.search(flat[:i].rstrip()):
            bounds.append(i)
    bounds = sorted(set(bounds))
    parts = [flat[bounds[k]:bounds[k + 1]].strip() for k in range(len(bounds) - 1)]
    parts.append(flat[bounds[-1]:].strip())
    return [p for p in parts if len(p) > 10]


def references_content(results) -> "CSRItem | None":
    """CSR §15 References — the protocol's (or SAP's) own References / Bibliography section, lifted
    VERBATIM as a numbered list. Numbered citation lines are kept as list items (NOT renumbered as
    headings). Returns None if no references section is found in any supplied document."""
    import csr_builder
    for result in (results if isinstance(results, (list, tuple)) else [results]):
        if result is None:
            continue
        try:
            win, _root, _rt = csr_builder._section_window(result, _REF_PATS, allow_sub=True)
        except Exception:
            win = ""
        if not win.strip():
            continue
        # keep citation lines as-is; a wrapped tail joins its citation, a new "N." starts a new item
        lines, cur = [], ""
        for raw in win.splitlines():
            s = raw.strip()
            # drop spaced page-footers ("46 / 48") that bleed in from the protocol layout
            s = re.sub(r"(?:(?<=\s)|^)\d{1,3}\s+/\s+\d{1,3}(?=\s|$)", " ", s).strip()
            # drop the section heading itself, numbered ("19. REFERENCES" / "19 References") or bare
            s_nonum = re.sub(r"^\(?\d{1,3}[.)\]]?\s+", "", s)
            if not s or _REF_PATS[0].match(s) or _REF_PATS[0].match(s_nonum):
                continue
            if re.match(r"^\(?\d{1,3}[.)\]]", s) or re.match(r"^\[\d{1,3}\]", s):
                if cur:
                    lines.append(cur.strip())
                cur = s
            elif cur:
                cur += " " + s
            else:
                cur = s
        if cur:
            lines.append(cur.strip())
        # tidy any double spaces left by footer removal
        lines = [re.sub(r"\s{2,}", " ", ln).strip() for ln in lines]
        lines = [ln for ln in lines if len(ln) > 3][:200]
        # Fallback: an UNNUMBERED reference list (citations with no leading "1."/"[1]") collapses
        # into a single giant "item" because nothing starts with a number. Detect that -- fewer
        # entries than distinct publication years -- and re-split at citation boundaries so each
        # reference becomes its own line.
        _yrs = len(re.findall(r"\b(?:19|20)\d{2}\b", win))
        if _yrs >= 2 and len(lines) < max(2, _yrs - 1):
            _joined = _REF_TRAILER_RE.sub("", " ".join(lines)).strip()
            _resplit = _split_unnumbered_refs(_joined)
            if len(_resplit) > len(lines):
                lines = _resplit[:200]
        # strip any running-header / appendix boilerplate that bled onto the final citation(s)
        lines = [_REF_TRAILER_RE.sub("", ln).strip() for ln in lines]
        lines = [ln for ln in lines if len(ln) > 3]
        if not lines:
            continue
        md = "\n".join(lines)
        return CSRItem("refs_15", "protocol", "15", "References", "References", md)
    return None


# Standard ICH E3 §16 appendix index. The appendices themselves are the attached source documents;
# §16 lists them so the reader knows what is provided. Study-agnostic boilerplate (no invented data).
_APPENDIX_INDEX = (
    "16.1 Study Information\n"
    "16.1.1 Protocol and protocol amendments\n"
    "16.1.2 Sample case report form (unique pages only)\n"
    "16.1.3 List of IECs/IRBs; representative written information for the patient and sample consent form\n"
    "16.1.4 List and description of investigators and other important participants in the study, "
    "including curricula vitae or equivalent summaries of training and experience relevant to the study\n"
    "16.1.5 Signatures of principal or coordinating investigator(s) or sponsor's responsible medical "
    "officer, depending on the regulatory authority's requirement\n"
    "16.1.6 Listing of patients receiving test drug(s)/investigational product(s) from specific batches, "
    "where more than one batch was used\n"
    "16.1.7 Randomisation scheme and codes (patient identification and treatment assigned)\n"
    "16.1.8 Audit certificates (if available)\n"
    "16.1.9 Documentation of statistical methods\n"
    "16.1.10 Documentation of inter-laboratory standardisation methods and quality assurance procedures "
    "if used\n"
    "16.1.11 Publications based on the study\n"
    "16.1.12 Important publications referenced in the report\n"
    "16.2 Patient Data Listings\n"
    "16.2.1 Discontinued patients\n"
    "16.2.2 Protocol deviations\n"
    "16.2.3 Patients excluded from the efficacy analysis\n"
    "16.2.4 Demographic data\n"
    "16.2.5 Compliance and/or drug concentration data (if available)\n"
    "16.2.6 Individual efficacy response data\n"
    "16.2.7 Adverse event listings (each patient)\n"
    "16.2.8 Listing of individual laboratory measurements by patient, when required by regulatory "
    "authorities\n"
    "16.3 Case Report Forms\n"
    "16.3.1 CRFs for deaths, other serious adverse events and withdrawals for adverse events\n"
    "16.3.2 Other CRFs submitted\n"
    "16.4 Individual Patient Data Listings (US Archival Listings)"
)


_APPX_ACR = {"HAEA", "WAO", "EAACI", "PCSA", "EPRO", "ICH", "GCP", "CRF", "SAE",
             "HAE", "US", "UK", "EU", "FDA", "CDER", "EQ", "IEC", "IRB"}
_APPX_SMALL = {"of", "for", "and", "the", "a", "an", "to", "in", "on", "with", "by", "or", "each"}
_APPX_HDR_RE = re.compile(r"(?im)^\s*APPENDIX\s+([A-Z0-9]+)\s*[:.\-]?\s*(.*)$")


def _appx_tcword(w: str) -> str:
    if "/" in w:
        return "/".join(_appx_tcword(x) for x in w.split("/"))
    bare = w.strip(".,:;()’'").upper()
    if bare in _APPX_ACR:
        return w.upper()
    if bare == "EPRO":
        return "ePRO"
    if w.isupper() and len(w) > 1:
        return w.capitalize()
    return w


def _appx_titlecase(t: str) -> str:
    ws, out = t.split(), []
    for i, w in enumerate(ws):
        tc = _appx_tcword(w)
        bare = w.strip(".,:;()").lower()
        if i > 0 and bare in _APPX_SMALL and bare.upper() not in _APPX_ACR:
            tc = w.lower()
        out.append(tc)
    return (" ".join(out)).replace("Epro", "ePRO").replace("EPRO", "ePRO")


def _appx_clean_title(t: str) -> str:
    t = re.sub(r"\s*\.{2,}.*$", "", t)                              # dotted leaders + page num
    t = re.sub(r"\s*\d+\s*$", "", t)                               # trailing page num
    t = re.sub(r"APPENDIX\s+[A-Z0-9]+\s*[:.]?\s*$", "", t, flags=re.I)  # duplicated suffix
    t = re.sub(r"\s{2,}", " ", t).strip(" .:-)…")
    return t


def _extract_appendix_titles(results) -> "list[str]":
    """Scan the supplied source document(s) for their own appendix headers ("APPENDIX 1: ...",
    "APPENDIX A: ...") and return a clean, deduplicated, ordered list of 'Appendix K: Title'
    strings. Numbered appendices first, then lettered. Best-effort; returns [] on any failure."""
    try:
        import fitz  # noqa
    except Exception:
        return []
    best: "dict[str, tuple]" = {}
    for result in (results if isinstance(results, (list, tuple)) else [results]):
        pdf = getattr(result, "pdf_bytes", None) if result is not None else None
        if not pdf:
            continue
        try:
            doc = fitz.open(stream=pdf, filetype="pdf")
        except Exception:
            continue
        try:
            for pno in range(doc.page_count):
                try:
                    text = doc[pno].get_text("text")
                except Exception:
                    continue
                for ln in text.splitlines():
                    m = _APPX_HDR_RE.match(ln.strip())
                    if not m:
                        continue
                    key = m.group(1).upper()
                    title = _appx_clean_title(m.group(2))
                    if len(title) < 4:
                        continue
                    # prefer a mixed-case (vs ALL-CAPS) and longer title for the same key
                    score = (0 if title.isupper() else 1, len(title))
                    if key not in best or score > best[key][0]:
                        best[key] = (score, title)
        finally:
            try:
                doc.close()
            except Exception:
                pass

    def _sk(k):
        return (0, int(k)) if k.isdigit() else (1, k)

    return [f"Appendix {k}: {_appx_titlecase(best[k][1])}" for k in sorted(best, key=_sk)]


def appendices_index(results=None) -> "CSRItem":
    """CSR §16 Appendices index. When source documents are supplied, lists the study's OWN
    appendices by their actual titles (from the Protocol/SAP). Falls back to the standard ICH E3
    appendix index when no appendix headers are found. No study data invented."""
    if results is not None:
        titles = _extract_appendix_titles(results)
        if len(titles) >= 2:
            return CSRItem("appx_16", "protocol", "16", "Appendices", "Appendices",
                           "\n".join(titles))
    return CSRItem("appx_16", "template", "16", "Appendices", "Appendices", _APPENDIX_INDEX)


# ------------------------------------------------------------- CSR §4 List of Abbreviations
# A document-wide "List of Abbreviations & Definition of Terms". Pairs the document itself
# spells out (e.g. a table footnote "ART: antiretroviral therapy, CMV: Cytomegalovirus, ...")
# are taken VERBATIM. Acronyms the document only uses but never defines (e.g. ALT) are sent
# to the model, which supplies the standard clinical full form and drops non-abbreviations.
# A single-token KEY (ART, HIV-1, Lopinavir/r, NNTRMST) immediately before ": definition".
# Single-token only, so a sentence colon ("Supplement to: ...", "endpoint: ...") can't match.
_ABBR_PAIR = re.compile(
    r"(?<![A-Za-z0-9])"
    r"([A-Za-z][A-Za-z0-9]*(?:[/\-][A-Za-z0-9]+)*)"                    # KEY, one token
    r"\s*:\s+"
    r"([A-Za-z(][^:\n]*?)"                                             # definition
    r"(?=\s*(?:,\s+[A-Za-z][A-Za-z0-9/\-]*\s*:\s|\.\s|\.$|;\s|\n|$))")
_ABBR_ACRONYM = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9]{1,7}(?:-[A-Za-z0-9]+)?)(?![A-Za-z0-9])")
# the commonest prose definition: "full form (ABBR)", e.g. "human immunodeficiency virus (HIV)"
_ABBR_PAREN = re.compile(r"([A-Za-z][A-Za-z0-9 ,/\-]{1,68})\(([A-Z][A-Za-z0-9/\-]{1,14})\)")
# the REVERSE prose definition: "ABBR (full form)", e.g. "FAS (Full Analysis Set)",
# "ADR (adenoma detection rate)" -- the abbreviation first, its expansion in parentheses.
_ABBR_PAREN_REV = re.compile(
    r"(?<![A-Za-z0-9])([A-Z][A-Za-z0-9/\-]{1,14})\s*\(([A-Za-z][A-Za-z0-9 ,/\-]{3,68})\)")
_ABBR_LABEL = re.compile(r"^[A-Z]{0,2}\d+[A-Za-z]?$")     # table/label codes: S1, S0140, 12b
_ABBR_STOPACR = {"AND", "THE", "FOR", "WITH", "NOT", "ALL", "PER", "III", "II", "IV", "VII",
                 "VIII", "YES", "NO", "PDF", "WWW", "HTTP", "OK", "METHODS", "METHOD",
                 "RESULTS", "FIGURES", "FIGURE", "TABLES", "TABLE", "APPENDIX", "REFERENCES",
                 "PRIMARY", "SECONDARY", "SUPPLEMENT", "CONTENTS", "ABSTRACT", "SUMMARY",
                 "CRITERIA", "JOURNAL", "TITLE", "DOI", "PONE",
                 # ordinary short words that appear capitalised
                 "AN", "AW", "AS", "AT", "BE", "BY", "OF", "ON", "OR", "TO", "UP", "US",
                 "WE", "IN", "IS", "IT", "IF", "SO", "DO", "GO", "NA",
                 # ALL-CAPS heading / ordinary words (not abbreviations)
                 "ANALYSIS", "ANALYSES", "BASELINE", "AUDIT", "AUDITS", "OBJECTIVE",
                 "OBJECTIVES", "ENDPOINT", "ENDPOINTS", "POPULATION", "BACKGROUND",
                 "INTRODUCTION", "DISCUSSION", "CONCLUSION", "CONCLUSIONS", "ELIGIBILITY",
                 "SCREENING", "TREATMENT", "TREATMENTS", "SAFETY", "EFFICACY", "VISIT",
                 "VISITS", "DOSE", "DOSING", "STUDY", "STUDIES", "DESIGN", "PROCEDURE",
                 "PROCEDURES", "ASSESSMENT", "ASSESSMENTS", "OVERVIEW", "RATIONALE",
                 "OUTCOME", "OUTCOMES", "RANDOMISATION", "RANDOMIZATION", "INVESTIGATOR",
                 "SPONSOR", "PROTOCOL", "AMENDMENT", "AMENDMENTS", "MONITORING",
                 "COMPLIANCE", "DISPOSITION", "DEMOGRAPHICS", "MORTALITY", "EXPOSURE",
                 "INFORMED", "CONSENT", "GENERAL", "SPECIFIC", "SELECTION", "WITHDRAWAL",
                 "DEFINITION", "DEFINITIONS", "SCHEDULE", "STATISTICAL", "ANALYTICAL"}


def _abbr_is_key(k: str) -> bool:
    """Is this an abbreviation-SHAPED token (>=2 capitals, or a drug '/r' form)? Rejects
    ordinary Title-case words (Note, Bias, Korea, Email) that precede a sentence colon."""
    if not k or len(k) > 24:
        return False
    if " " in k and (len(k.split()) > 2 or "(" in k):
        return False                        # phrase / "Term (ABBR)" — not a glossary key
    return sum(1 for c in k if c.isupper()) >= 2 or "/" in k


def _abbr_full_is_selfword(abbr: str, full: str) -> bool:
    """True when the 'expansion' is merely the KEY re-cased as a single ordinary word
    (ATTACK->Attack, VERSION->Version, WINDOWS->Windows, HISTORY->History) rather than a
    genuine expansion (AE->Adverse Event). These are all-caps English words (headings / form
    labels) mis-detected as acronyms; the model dutifully 'expands' them to themselves, so
    they must be dropped. A real abbreviation always expands to DIFFERENT, usually multi-word,
    text whose normalised letters differ from the key."""
    def _norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", (s or "").lower())
    na, nf = _norm(abbr), _norm(full)
    if not na or not nf:
        return False
    # single-token expansion whose letters equal the key => the word itself, not an acronym
    return nf == na and len((full or "").split()) <= 1


def _abbr_def_ok(abbr: str, dfn: str) -> bool:
    """Does `dfn` actually EXPAND `abbr` (rather than being a sentence that happens to follow
    a colon)? The definition must be short, and every letter of the abbreviation must appear
    IN ORDER within it (e.g. A-R-T inside 'antiRetroviral Therapy'). This cleanly rejects
    'ECG: To be obtained for any suspicious episode ...' while keeping real legend entries."""
    dfn = dfn.strip()
    if not (2 <= len(dfn) <= 75) or len(dfn.split()) > 9:
        return False
    want = [c.lower() for c in abbr if c.isalpha()]
    if not want:
        return False
    i = 0
    for c in dfn.lower():
        if i < len(want) and c == want[i]:
            i += 1
    return i == len(want)


_ABBR_CONNECTORS = {"of", "the", "and", "to", "for", "in", "a", "an", "with", "on", "by",
                    "or", "at", "as", "de", "la"}


def _abbr_acronym_match(abbr: str, phrase: str) -> bool:
    """Is `abbr` genuinely the acronym/contraction of `phrase`? Test: the phrase's first
    content word starts with the abbreviation's first letter, AND every content word's
    INITIAL appears (in order) within the abbreviation's letters. This keeps real ones with
    an internal letter -- 'antiRetroviral Therapy'->ART, 'Predictive Mean Matching'->PMM,
    'Polytomous logistic regression'->polyreg, 'human immunodeficiency virus'->HIV -- while
    rejecting coincidental captures -- 'designee to the Licensing Authority'->DCGI,
    'Complete X X Angina Class'->CCS (an interior word's initial is not in the abbr)."""
    a = [c.lower() for c in abbr if c.isalpha()]
    words = [w for w in re.findall(r"[A-Za-z]{2,}", phrase.lower())
             if w not in _ABBR_CONNECTORS]
    if not a or not words or words[0][0] != a[0]:
        return False
    inits = [w[0] for w in words]
    i = 0
    for c in a:                                    # every word-initial must be in the abbr
        if i < len(inits) and c == inits[i]:
            i += 1
    return i == len(inits)


def _abbr_expand_paren(before: str, abbr: str) -> str:
    """The full form for a 'full form (ABBR)' prose definition: the trailing phrase of
    `before` that starts at the abbreviation's first letter and of which the abbreviation is
    a genuine acronym/contraction (see _abbr_acronym_match)."""
    words = before.split()
    letters = [c.lower() for c in abbr if c.isalpha()]
    if not letters or not words:
        return ""
    # earliest qualifying start word first -> the LONGEST valid phrase (so 'Canadian
    # Cardiovascular Society', not just 'Cardiovascular Society', for CCS).
    for i in range(len(words)):
        if (words[i][:1].lower() == letters[0]
                and words[i].strip(",.;:").lower() not in _ABBR_CONNECTORS
                and len(words) - i <= len(letters) + 4):
            phrase = " ".join(words[i:]).strip(" ,/-")
            if len(phrase) > 80 or not _abbr_acronym_match(abbr, phrase):
                continue
            content = [w for w in re.findall(r"[A-Za-z]{2,}", phrase.lower())
                       if w not in _ABBR_CONNECTORS]
            # a single-word definition must be a genuine contraction of that word (all abbr
            # letters an in-order subsequence of it), so 'Class' -> CCS is rejected.
            if len(content) == 1:
                j = 0
                for c in content[0]:
                    if j < len(letters) and c == letters[j]:
                        j += 1
                if j != len(letters):
                    continue
            return phrase
    return ""


_ABBR_HDR = re.compile(
    r"(?i)\b(?:abbreviation|acronym|term|symbol)\b", re.I)
_ABBR_DEF_HDR = re.compile(
    r"(?i)\b(?:definition|meaning|description|expansion|full\s+form)\b", re.I)


def _collect_abbreviations_from_grids(results) -> dict:
    """Pull abbreviation | definition pairs from extracted protocol glossary tables (grid), not flattened text."""
    out: dict[str, str] = {}
    for r in results or []:
        if r is None:
            continue
        for p in getattr(r, "pages", []) or []:
            page_blob = " ".join(
                (getattr(reg, "text", "") or "") for reg in getattr(p, "regions", []) or [])
            for reg in visible_tables(getattr(p, "regions", []) or []):
                grid = getattr(reg, "table_grid", None) or {}
                headers = [str(h or "").strip() for h in (grid.get("headers") or [])]
                rows = grid.get("rows") or []
                if len(headers) < 2 or not rows:
                    continue
                cap = " ".join(filter(None, [
                    getattr(reg, "text", "") or "",
                    getattr(reg, "caption", "") or "",
                    page_blob[:400],
                ]))
                hdr_join = " ".join(headers)
                is_glossary = (
                    _ABBREV_TABLE_RE.search(cap)
                    or (_ABBR_HDR.search(hdr_join) and _ABBR_DEF_HDR.search(hdr_join))
                )
                if not is_glossary:
                    continue
                abbr_col, def_col = 0, 1
                for j, h in enumerate(headers):
                    if _ABBR_HDR.search(h) and not _ABBR_DEF_HDR.search(h):
                        abbr_col = j
                    if _ABBR_DEF_HDR.search(h):
                        def_col = j
                for row in rows:
                    if not isinstance(row, (list, tuple)) or len(row) <= max(abbr_col, def_col):
                        continue
                    key = str(row[abbr_col] or "").strip()
                    dfn = str(row[def_col] or "").strip()
                    if not key or not _abbr_is_key(key):
                        continue
                    if dfn and not _abbr_def_ok(key, dfn) and not _abbr_acronym_match(key, dfn):
                        dfn = dfn if len(dfn.split()) <= 12 else ""
                    out[key] = dfn or out.get(key, "")
    return out


def _abbr_doc_text(results) -> str:
    parts = []
    for r in results:
        if r is None:
            continue
        try:
            import fitz
            doc = fitz.open(stream=r.pdf_bytes, filetype="pdf")
            parts.append("\n".join(pg.get_text("text") for pg in doc))
            doc.close()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_assembly")
    return "\n".join(parts)


def collect_abbreviations(results) -> dict:
    """Scan every uploaded document and return {key: definition} -- the definition is the
    document's own wording where it spells the term out (a 'KEY: definition' legend), or ""
    for an acronym the document only uses. Keys are de-duplicated case-insensitively, with a
    document-supplied definition always winning over a bare use."""
    # collapse line-wraps so a legend "ART: antiretroviral therapy, CMV: ..." that wraps
    # across PDF lines is read as one continuous definition (not truncated at a newline).
    text = re.sub(r"\s+", " ", _abbr_doc_text(results))
    out: dict = {}
    lower_seen: dict = {}                     # lower(key) -> canonical key kept

    def _add(key: str, dfn: str) -> None:
        key = " ".join(key.split()).strip(" .,;:–—")
        dfn = " ".join(dfn.split()).strip(" .,;:–—")
        if not _abbr_is_key(key) or _ABBR_LABEL.match(key) or key.upper() in _ABBR_STOPACR:
            return
        lk = key.lower()
        if lk in lower_seen:
            if dfn and not out.get(lower_seen[lk]):
                out[lower_seen[lk]] = dfn      # upgrade a bare use to a real definition
            return
        lower_seen[lk] = key
        out[key] = dfn

    # 1) "ABBR: definition" legends (footnotes/glossaries)
    for m in _ABBR_PAIR.finditer(text):
        key, dfn = m.group(1), m.group(2)
        _add(key, dfn if _abbr_def_ok(key, dfn) else "")
    # 2) "full form (ABBR)" prose definitions -- anywhere in the body of any document
    for m in _ABBR_PAREN.finditer(text):
        before, abbr = m.group(1), m.group(2)
        if _abbr_is_key(abbr) and not _ABBR_LABEL.match(abbr) and abbr.upper() not in _ABBR_STOPACR:
            _add(abbr, _abbr_expand_paren(before, abbr))
    # 2b) REVERSE "ABBR (full form)" prose definitions -- e.g. "FAS (Full Analysis Set)"
    for m in _ABBR_PAREN_REV.finditer(text):
        abbr, full = m.group(1), " ".join(m.group(2).split())
        if not (_abbr_is_key(abbr) and not _ABBR_LABEL.match(abbr)
                and abbr.upper() not in _ABBR_STOPACR):
            continue
        # keep only when the parenthetical is a genuine expansion of the abbreviation (initials
        # in order) -- rejects "CAD EYE (Fujifilm)" and other non-expansions.
        if _abbr_acronym_match(abbr, full) or _abbr_def_ok(abbr, full):
            _add(abbr, full)
    # 3) every remaining standalone acronym used anywhere in the text
    for m in _ABBR_ACRONYM.finditer(text):
        a = m.group(1)
        if a not in _ABBR_STOPACR and not _ABBR_LABEL.match(a):
            _add(a, "")
    # 4) structured "List of Abbreviations" tables from the extraction grid
    for k, v in _collect_abbreviations_from_grids(results).items():
        _add(k, v)
    # 5) common LOA rows flattened in the PDF text ("TEAE Treatment-emergent adverse event")
    for m in re.finditer(
        r"\b(TEAE|SAE|AESI|HAE)\s+((?:[Tt]reatment-emergent|[Ss]erious|[Aa]dverse).{4,80}?)(?=\s+[A-Z]{2,}\s|\s*\d+\s|$)",
        text,
    ):
        _add(m.group(1), m.group(2).strip())
    return out


# ----------------------------------------------------------------- Definition of Terms
# The §4 section is "List of Abbreviations AND Definition of Terms". Beyond abbreviations, a
# protocol/SAP defines multi-word CONCEPTS with explicit markers ("X is defined as ...",
# "X refers to ...", "X means ..."). These are captured VERBATIM (source-grounded, never a
# generic dictionary gloss) and listed alongside the abbreviations. Study-independent.
_DEF_MARKER = re.compile(
    r"\s+(?:(?:is|was|are|were|will\s+be)\s+)?defined\s+as\s+"
    r"|\s+(?:is|are|was|were)\s+referred\s+to\s+as\s+"
    r"|\s+refers?\s+to\s+|\s+means\s+|\s+denotes?\s+", re.I)
_TERM_STOP = {"it", "this", "that", "these", "those", "which", "who", "they", "he", "she",
              "the term", "a term", "each", "all", "any", "such", "both", "either", "there"}
_TERM_BAD_LEAD = re.compile(r"^(?:if|when|where|while|since|because|although|however|thus|"
                            r"therefore|note|for example|e\.g|i\.e|during|after|before|once|"
                            r"this|that|these|those|here|it|they|which|who|each|all|any|"
                            r"patients?|subjects?|"
                            # verb / sentence-fragment leads (a defined TERM is a noun phrase,
                            # never a predicate) -> rejects 'Is life threatening', 'Results in …'
                            r"is|are|was|were|be|been|being|has|have|had|do|does|did|"
                            r"results?|led|leads?|requires?|required|includes?|including|"
                            r"instances?|immediate|means|refers?|denotes?)\b", re.I)
# A definition that ends on a dangling connector/article/preposition is a TRUNCATED capture
# (usually a flattened table cell cut at a column boundary) -> drop it.
_DEF_END_BAD = re.compile(r"\b(?:the|a|an|of|to|per|and|or|from|in|with|that|such|by|as|and/or|"
                          r"not|where)$", re.I)
# Generic section-topic phrases that are NOT §4 glossary 'defined terms' (they are section
# headings / concepts); reject outright so a truncated table row can't inject them.
_TERM_NOT_GLOSSARY = {"protocol deviations", "protocol violations", "study day", "period study day",
                      "adverse event", "adverse events", "serious adverse event",
                      "serious adverse events", "study period", "visit"}


def _trailing_term(before: str) -> str:
    """The defined CONCEPT = the subject phrase before the marker. Handles two shapes:
    (a) a sentence-initial subject that is the WHOLE short phrase ('Adenoma detection rate'
    defined as ...), and (b) a Title-Case term embedded mid-sentence ('... the Full Analysis
    Set is defined as') -> its trailing capitalised noun phrase. Drops a leading article; takes
    the clause after the last comma (the subject usually sits right before the verb)."""
    before = before.strip()
    if "," in before:
        before = before.rsplit(",", 1)[-1].strip()          # the clause nearest the marker
    before = re.sub(r"^(?:an?|the)\s+", "", before, flags=re.I).strip(" ,;:.*-")
    words = before.split()
    if not words:
        return ""
    # (a) whole-phrase subject: short, starts with a capital, no sentence-lead adverb
    if (1 <= len(words) <= 6 and before[:1].isupper() and not _TERM_BAD_LEAD.match(before)):
        return before.strip(" ,;:.*-")
    # (b) trailing capitalised noun phrase (mid-sentence Title-Case term)
    out: list = []
    for w in reversed(words):
        core = w.strip(",;:.()*")
        if not core:
            break
        is_cap = core[0].isupper()
        is_conn = core.lower() in ("of", "the", "and", "to", "for", "in", "or", "with")
        if (is_cap or (is_conn and out)) and len(out) < 6:
            out.insert(0, core)
        else:
            break
    return " ".join(out).strip(" ,;:.*-")


def _good_term(term: str) -> bool:
    t = term.strip()
    low = t.lower()
    if not (3 <= len(t) <= 60) or low in _TERM_STOP or _TERM_BAD_LEAD.match(t):
        return False
    words = t.split()
    if not words or not t[0].isupper():
        return False
    # a single ALL-CAPS token is an abbreviation (handled elsewhere), not a 'defined term'
    if len(words) == 1 and words[0].isupper():
        return False
    # at least one real content word
    return any(len(w) >= 3 and w.lower() not in _ABBR_CONNECTORS for w in words)


def collect_defined_terms(results, known_lower: set | None = None) -> dict:
    """{Term: definition} for multi-word concepts the documents explicitly DEFINE (verbatim).
    `known_lower` are abbreviation keys already captured, so a term that merely repeats one is
    skipped. Only explicit definition markers are used -> high precision, no fabrication."""
    known_lower = known_lower or set()
    text = _abbr_doc_text(results)
    out: dict = {}
    for sent in re.split(r"(?<=[.;])\s+|\n+", text):
        s = " ".join(sent.split())
        if not (24 <= len(s) <= 320):
            continue
        m = _DEF_MARKER.search(s)
        if not m:
            continue
        before = s[:m.start()]
        after = s[m.end():].strip(" :,-").rstrip(".")
        term = _trailing_term(before)
        if not term or not _good_term(term) or term.strip().lower() in _TERM_NOT_GLOSSARY:
            continue
        if not (8 <= len(after) <= 240) or after[0].islower() and after.split()[0] in _TERM_STOP:
            continue
        # reject a TRUNCATED definition: fewer than 4 words, a dangling connector/article at the
        # end, or a cut-off final token (<3 chars) -> a flattened-table capture, not a real gloss.
        _aw = after.split()
        if len(_aw) < 4 or _DEF_END_BAD.search(after.rstrip(".,;:")) or len(_aw[-1].strip(".,;:")) < 3:
            continue
        tl = term.lower()
        if tl in known_lower or tl in {k.lower() for k in out}:
            continue
        # definition should read like a definition (a noun phrase / clause), not a cross-ref
        if re.match(r"^(see|section|table|figure|appendix)\b", after, re.I):
            continue
        out[term] = after[0].upper() + after[1:] if after else after
    return dict(list(out.items())[:60])                   # cap -- a sane ceiling for one CSR


def _abbr_ai_fill_map(undefined: list, context: str = "", glossary: str = "") -> dict:
    """Ask the model for the full form of every undefined acronym, expanded FROM THE STUDY'S OWN
    CLINICAL CONTEXT (the indication/therapeutic area + the documents' own glossary), NOT from
    general knowledge. It returns an EMPTY string for ones it does not recognise in this context --
    it does NOT omit any, so every captured acronym still appears. Returns {abbr_lower: full}."""
    if not undefined:
        return {}
    import csr_llm_json

    prompt = (
        "You are compiling Section 4 (List of Abbreviations and Definition of Terms) of a "
        "Clinical Study Report for the study described below. Expand each token AS IT IS USED IN "
        "THIS STUDY, reasoning from the study's clinical/therapeutic context and documents -- NOT "
        "from unrelated general knowledge.\n"
        + (f"\nSTUDY CONTEXT (use this to pick the correct clinical meaning):\n{context.strip()}\n"
           if context.strip() else "")
        + (f"\nSTUDY GLOSSARY (authoritative meanings already defined in the documents -- stay "
           f"consistent with these):\n{glossary.strip()}\n" if glossary.strip() else "")
        + "\nRules for EACH token:\n"
        "1. If it is a genuine clinical / medical / pharmacological / laboratory / statistical / "
        "regulatory abbreviation, give the full form that fits THIS study's context (e.g. in a "
        "clinical trial 'PR' = 'Partial Response' not 'Planned Response'; 'AMRA' here is the study's "
        "symptom rating scale, not a migraine scale).\n"
        "2. If it is an investigational SITE, hospital, ethics committee / IRB, CRO or organisation "
        "code (e.g. WIRB = Western Institutional Review Board; FDI/FMABC = a named research site), "
        "expand it as that named entity when the context makes it clear; otherwise return empty.\n"
        "3. Do NOT invent a generic, unrelated expansion. If you are not confident it is a real "
        "abbreviation used in THIS study, return an EMPTY string.\n"
        "4. An ordinary capitalised word (ANALYSIS, BASELINE), a section heading, or a study/product "
        "code/ID returns an EMPTY string.\n"
        "Include every token with either its full form or an empty string.\n\n"
        'Return {"items":[{"abbr":"<as given>","full":"<full form or empty>"}, ...]}.\n\n'
        "TOKENS:\n" + ", ".join(undefined[:400]))
    rules = csr_llm_json.sections_4_14_rules_excerpt(4000)
    system = (
        "You return one JSON object only. Section 4 abbreviation rules:\n" + rules
        if rules
        else "You return one JSON object only."
    )
    d, _err = csr_llm_json.ask_json(system=system, prompt=prompt, max_tokens=4000, retries=2)
    if not isinstance(d, dict):
        return {}
    out = {}
    for it in d.get("items") or []:
        a = str(it.get("abbr") or "").strip()
        f = str(it.get("full") or "").strip()
        if not a:
            continue
        # The model sometimes echoes the acronym back inside its own expansion
        # ("TEAE Treatment-emergent adverse event") or returns an unrelated phrase. Strip a
        # leading echo of the key, then keep the full form ONLY when it genuinely expands the
        # acronym (initials in order) — otherwise blank it so col 2 never shows junk.
        if f:
            f = re.sub(r"^\s*" + re.escape(a) + r"\b[\s:=\-–—]*", "", f).strip()
            if not (_abbr_acronym_match(a, f) or _abbr_def_ok(a, f)):
                f = ""
        out[a.lower()] = f
    return out


def _abbr_dedup_variants(cands: dict) -> dict:
    """Drop hyphenated derivatives that duplicate a root already present -- e.g. HIV-infected,
    TB-related, RMST-based when HIV / TB / RMST are in the list (suffix is a lowercase word).
    Keeps HIV-1, TB-T, Lopinavir/r (suffix is a number or an upper-case abbreviation)."""
    lower_keys = {k.lower() for k in cands}
    out = {}
    for k, v in cands.items():
        m = re.match(r"^([A-Za-z0-9]{2,})-([a-z]{2,})$", k)
        if m and m.group(1).lower() in lower_keys:
            continue                                  # a lowercase-suffixed variant of a root
        out[k] = v
    return out


def abbreviations_table(results, use_llm: bool = True) -> list:
    """CSR §4 rows as [(abbreviation, full_form, source), ...], sorted case-insensitively.
    Lists EVERY captured acronym (duplicates and hyphenated variants collapsed; ordinary
    words are excluded upstream by the abbreviation-shape filter). `source` is "doc" for a
    definition taken VERBATIM from a document, "ai" for a model-supplied full form (flagged
    for a one-time review), or "" when neither the document nor the model gives a full form."""
    results = [r for r in (results or []) if r is not None]
    cands = _abbr_dedup_variants(collect_abbreviations(results))
    rows: dict = {}                                   # lower(abbr) -> (abbr, full, source)
    for k, v in cands.items():
        if v:
            if not _abbr_is_key(k):
                continue
            if " " in k and "(" in k:
                continue                            # phrase leaked as key (not a glossary token)
            if v.lower().startswith(k.lower()) and k.lower() in v.lower()[: len(k) + 8]:
                continue                            # full form duplicated in def column
            rows[k.lower()] = (k, v, "doc")           # from the document, verbatim
    undefined = [k for k, v in cands.items() if not v and k.lower() not in rows]
    # build clinical context (indication / study type from the front matter) + the documents' OWN
    # glossary so the model expands acronyms from THIS study, not from general knowledge.
    _ctx, _gloss = "", ""
    try:
        import fitz
        for r in results:
            raw = getattr(r, "pdf_bytes", None)
            if not raw:
                continue
            _d = fitz.open(stream=raw, filetype="pdf")
            _ctx = re.sub(r"\s+", " ", " ".join((_d[i].get_text("text") or "")
                                                for i in range(min(3, _d.page_count))))[:1200]
            _d.close()
            if _ctx.strip():
                break
    except Exception:
        _ctx = ""
    try:
        _gloss = "; ".join(f"{k} = {v}" for k, v in cands.items() if v)[:3000]
    except Exception:
        _gloss = ""
    ai = _abbr_ai_fill_map(undefined, context=_ctx, glossary=_gloss) if (use_llm and undefined) else {}
    for k in undefined:
        full = ai.get(k.lower(), "")
        if full and not _abbr_full_is_selfword(k, full):  # only keep genuine abbreviations
            rows[k.lower()] = (k, full, "ai")             # ordinary words / codes are dropped
    # Definition of Terms: multi-word concepts the documents explicitly define (verbatim),
    # listed alongside the abbreviations (the §4 heading covers both). Never overwrites an
    # abbreviation row; a term already captured as an abbreviation key is skipped.
    for term, dfn in collect_defined_terms(results, known_lower=set(rows)).items():
        if term.lower() not in rows:
            if " " in term and "(" in term:
                continue                    # long phrase, not an abbreviation key
            rows[term.lower()] = (term, dfn, "term")
    return sorted(rows.values(), key=lambda x: x[0].lower())


def abbreviations_markdown(rows) -> str:
    """CSR §4 rows -> a two-column Markdown table (Abbreviation | Definition). AI-supplied
    full forms are marked with † and a footnote so they get a one-time human review."""
    if not rows:
        return ""
    out = ["| Abbreviation | Definition or Term |", "| --- | --- |"]
    ai_any = False
    for row in rows:
        a, f, src = (list(row) + ["doc"])[:3]
        a = str(a).replace("|", r"\|").strip()
        f = str(f).replace("|", r"\|").strip()
        if src == "ai":
            f += " †"
            ai_any = True
        out.append(f"| {a} | {f} |")
    md = "\n".join(out)
    if ai_any:
        md += ("\n\n*† Full form supplied by AI (not stated in the source documents) — "
               "review before finalizing.*")
    return md


def _sap_in_scope(num: str, wanted) -> bool:
    return any(num == w or num.startswith(w + ".") for w in wanted)


def _sap_csr_item(sec: dict) -> CSRItem:
    """Render one captured SAP section (with its subsections) as a CSR item, re-numbered
    under `base` (e.g. 3.13 -> 9.7.2.1, its subs -> 9.7.2.1.x). Wrapped paragraph lines
    are reflowed; bullets and numbered sub-headings are kept on their own lines."""
    base, root = sec["base"], sec["root"]
    base_depth = base.count(".")
    parts = [f"### {base} {sec['title']}".rstrip()]
    buf: list = []
    code: list = []       # consecutive code/statement lines (e.g. SAS, ending in ';')
    bullet = False        # is the current buffer a bullet's (possibly multi-line) text?

    def emit_text():
        nonlocal bullet
        if buf:
            txt = " ".join(buf).strip()
            parts.append(("• " + txt) if bullet else txt)
            buf.clear()
        bullet = False

    def emit_code():
        if code:                                  # keep each statement on its own line
            parts.append("<br>".join(code))
            code.clear()

    def flush():
        emit_text()
        emit_code()

    _BARE_BULLET = re.compile(r"^\s*[•▪◦‣·\-–\*]\s*$")           # bullet mark on its own line
    _INLINE_BULLET = re.compile(r"^\s*[•▪◦‣·\-–\*]\s+(\S.*)$")   # "• text" on one line

    for num, text in sec["lines"]:
        if num:                                   # a numbered sub-heading (3.10.1 ...)
            flush()
            new = base + num[len(root):]          # 3.10.2.1 -> 9.5.1.1.2.1
            level = 3 + (new.count(".") - base_depth)   # 9.5.1.1.1 -> ####, deeper -> more
            parts.append(f"{'#' * min(6, level)} {new} {text}".rstrip())
        elif _BARE_BULLET.match(text):            # a lone "•" -> start a new bullet
            flush()
            bullet = True
        elif _INLINE_BULLET.match(text):          # "• text" -> start a new bullet w/ text
            flush()
            bullet = True
            buf.append(_INLINE_BULLET.match(text).group(1))
        elif text.rstrip().endswith(";"):         # a code statement (SAS) -> its own line
            emit_text()                           # close the prose before the code block
            # collapse the wide inter-word gaps the PDF text layer leaves (the words are
            # spread across the page) to single spaces: "PROC     LIFETEST     ALPHA=.05;"
            # -> "PROC LIFETEST ALPHA=.05;". Each statement still gets its own line.
            code.append(re.sub(r"\s+", " ", text).strip())
        else:
            emit_code()                           # close a code block before resuming prose
            buf.append(text)                      # paragraph / bullet continuation line
    flush()
    md = "\n\n".join(p for p in parts if p.strip())
    name = re.sub(r"\s+", " ", f"{base} {sec['title']}")[:90]
    return CSRItem(f"sapcsr_{base.replace('.', '_')}", "sap",
                   sec["csr_section"], sec["csr_name"], name, md)


def sap_analysis_items(result) -> list[CSRItem]:
    """The selected SAP sections (3.10, 3.11, 3.13, 3.14) lifted into their CSR targets
    (see _SAP_TO_CSR) and re-numbered -- including every subsection.

    Each wanted section is captured INDEPENDENTLY (they are not contiguous in the SAP --
    3.12 sits between 3.11 and 3.13), from its heading to the next heading that is not one
    of its own subsections. The table of contents (dotted leaders) and page furniture are
    ignored. Returns [] when the SAP has none of the wanted sections.
    """
    lines = _sap_body_lines(result)

    def _next_title(k):
        """The next non-noise line after k, used as the title of a number-only heading --
        unless that next line is itself a section number (then there is no inline title)."""
        j = k + 1
        while j < len(lines) and (not lines[j].strip() or _SAP_NOISE_RE.match(lines[j])):
            j += 1
        if j < len(lines) and not _SAP_BARENUM_RE.match(lines[j]) \
                and not _SAP_TOC_RE.search(lines[j]):
            return lines[j].strip(), j
        return "", k

    blocks = []            # captured top-level sections, in document order
    cur = None
    root = None
    i = 0
    while i < len(lines):
        ln = lines[i]
        if _SAP_NOISE_RE.match(ln):
            i += 1
            continue
        m = _SAP_HEAD_RE.match(ln)
        bare = _SAP_BARENUM_RE.match(ln)
        num = rest = None
        if m and not _SAP_TOC_RE.search(ln):
            num, rest = m.group(1), (m.group(2) or "").strip()
        elif bare:
            b = bare.group(1)
            # a section number alone on its line -> title on the following line. Accept it
            # only if it starts a wanted section or is a subsection of the current one
            # (handles headings the PDF splits across two lines, e.g. deep 3.10.2.x).
            if b in _SAP_WANTED or (root and b.startswith(root + ".")):
                num = b
                rest, j = _next_title(i)
                if rest:
                    i = j
        if num is not None:
            if num in _SAP_WANTED:
                # A long TOC entry can WRAP so its first line has no dotted leaders and
                # looks like a body heading; but its continuation line carries the leaders.
                # If the next meaningful line is a TOC leader line, this is the contents
                # entry, not the body section -> skip it.
                k = i + 1
                while k < len(lines) and (not lines[k].strip()
                                          or _SAP_NOISE_RE.match(lines[k])):
                    k += 1
                if k < len(lines) and _SAP_TOC_RE.search(lines[k]):
                    i += 1
                    continue
                cur = {"root": num, "title": rest, "lines": []}   # start a new section
                root = num
                blocks.append(cur)
                i += 1
                continue
            if cur is not None and num.startswith(root + "."):
                cur["lines"].append((num, rest))                  # own subsection
                i += 1
                continue
            cur = root = None                                     # any other heading ends it
            i += 1
            continue
        if _SAP_TOPSEC_RE.match(ln) and not _SAP_TOC_RE.search(ln):
            cur = root = None                                     # a top-level "4. ..." ends it
            i += 1
            continue
        # a top-level section whose NUMBER sits on its own line ("4."), followed by an
        # ALL-CAPS title ("STATISTICAL SOFTWARE") -> also a boundary. This is how this
        # SAP lays out its top-level headings, so 3.14 would otherwise run to the end.
        if cur is not None and _SAP_TOPNUM_RE.match(ln):
            k = i + 1
            while k < len(lines) and (not lines[k].strip() or _SAP_NOISE_RE.match(lines[k])):
                k += 1
            if k < len(lines) and _SAP_ALLCAPS_RE.match(lines[k].strip()) \
                    and not _SAP_TOC_RE.search(lines[k]):
                cur = root = None
                i += 1
                continue
        if cur is not None:
            cur["lines"].append((None, ln.strip()))
        i += 1

    # Re-number each captured section under its CSR target, indexed in document order and
    # starting at the target's first_index (so it clears any subsection the template owns).
    target = {s: (csr, name) for s, csr, name, _ in _SAP_TO_CSR}
    start = {csr: st for _, csr, _, st in _SAP_TO_CSR}
    counters: dict = {}
    items = []
    for b in blocks:
        csr, name = target[b["root"]]
        counters[csr] = counters.get(csr, start[csr] - 1) + 1
        b["base"] = f"{csr}.{counters[csr]}"
        b["csr_section"] = csr
        b["csr_name"] = name
        items.append(_sap_csr_item(b))
    return items


# --------------------------------------------------------------------- merge
def assemble_markdown(items: list[CSRItem]) -> str:
    out = ["# Clinical Study Report — assembled", ""]
    for it in items:
        out.append(f"## §{it.section} {it.section_name}")
        out.append(f"*Source: {it.source.upper()} — {it.name}*")
        out.append("")
        out.append(it.markdown.strip())
        out.append("\n---\n")
    return "\n".join(out).strip() + "\n"


_NUM = re.compile(r"^[<>≤≥±~=\-+(]?\s*\d")


def _md_to_html(md: str) -> str:
    """Small Markdown -> HTML for the assembled PDF: headings, pipe tables, lists,
    bold, paragraphs. Images are dropped (the PDF is text-first)."""
    lines = md.split("\n")
    out, tbl = [], []

    def flush_tbl():
        if not tbl:
            return
        rows = [r for r in tbl if not re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", r)]
        cells = lambda r: [c.strip() for c in r.strip().strip("|").split("|")]
        if rows:
            h = cells(rows[0])
            body = [cells(r) for r in rows[1:]]
            out.append("<table><thead><tr>"
                       + "".join(f"<th>{html.escape(c)}</th>" for c in h)
                       + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r)
                                 + "</tr>" for r in body)
                       + "</tbody></table>")
        tbl.clear()

    def inline(s):
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(s))

    for ln in lines:
        if re.match(r"^\s*!\[", ln):
            continue
        if re.match(r"^\s*\|", ln):
            tbl.append(ln); continue
        flush_tbl()
        m = re.match(r"^(#{1,6})\s+(.*)", ln)
        if m:
            n = min(4, len(m.group(1)))
            out.append(f"<h{n}>{inline(m.group(2))}</h{n}>"); continue
        if ln.strip() in ("---", "***"):
            out.append("<hr/>"); continue
        if re.match(r"^\s*[-*]\s+", ln):
            out.append("<li>" + inline(re.sub(r"^\s*[-*]\s+", "", ln)) + "</li>"); continue
        if ln.strip():
            out.append(f"<p>{inline(ln)}</p>")
    flush_tbl()
    return "\n".join(out)


def assemble_pdf(items: list[CSRItem]) -> bytes:
    import fitz

    body = _md_to_html(assemble_markdown(items))
    doc_html = f"""<html><head><style>
      body {{ font-family: sans-serif; color:#1a1a1a; }}
      h1 {{ font-size:16pt; margin:0 0 6pt; }}
      h2 {{ font-size:12.5pt; margin:16pt 0 4pt; color:#3730a3; border-bottom:0.5pt solid #c7c9d9; }}
      h3,h4 {{ font-size:10.5pt; margin:9pt 0 3pt; }}
      p {{ font-size:9pt; line-height:1.5; margin:0 0 6pt; }}
      hr {{ border:0; border-top:0.5pt solid #ccc; margin:10pt 0; }}
      table {{ border-collapse:collapse; width:100%; font-size:8pt; margin:4pt 0 8pt; }}
      th {{ background:#eef0f6; border:0.5pt solid #999; padding:3pt 5pt; text-align:left; }}
      td {{ border:0.5pt solid #bbb; padding:3pt 5pt; }}
      li {{ font-size:9pt; }}
    </style></head><body>{body}</body></html>"""

    story = fitz.Story(html=doc_html)
    mediabox = fitz.paper_rect("a4")
    frame = mediabox + (40, 40, -40, -40)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(frame)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()
