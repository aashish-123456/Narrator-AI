"""Phase 38 — Table Intelligence Contract (association + family-aware summaries).

Additive module: classifies tables for summary prompting and post-validates LLM output
so ethics/site/objectives tables are not narrated as laboratory results tables.

Phase 38 extension (§5.2/§5.4 of the spec): every table also carries an ANALYSIS
POPULATION (PEAS/SEAS/PPAS/Safety/PK/…) and a COUNT UNIT (participants vs treated
attacks). For the RAPIDe-3 crossover study these must never be silently interchanged —
one participant may contribute several treated attacks, and a PEAS denominator is not
an "all randomized" denominator. The detectors are deterministic (no LLM) so they are
testable and cannot fabricate; the summary path states the population/unit and the
post-check rejects a summary that names a DIFFERENT analysis set than its own table.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum
from csr_exc import swallow

SUMMARY_INCOMPLETE = "SUMMARY_NOT_GENERATED_EXTRACTION_INCOMPLETE"


class TableFamily(str, Enum):
    OBJECTIVES_ENDPOINTS = "OBJECTIVES_ENDPOINTS"
    SCHEDULE_OF_ASSESSMENTS = "SCHEDULE_OF_ASSESSMENTS"
    EFFICACY_RESULTS = "EFFICACY_RESULTS"
    SAFETY_RESULTS = "SAFETY_RESULTS"
    LABORATORY = "LABORATORY"
    DEMOGRAPHICS = "DEMOGRAPHICS"
    DISPOSITION = "DISPOSITION"
    ETHICS_APPROVAL = "ETHICS_APPROVAL"
    INVESTIGATOR_SITE = "INVESTIGATOR_SITE"
    ADMINISTRATIVE = "ADMINISTRATIVE"
    REFERENCES = "REFERENCES"
    ABBREVIATIONS = "ABBREVIATIONS"
    OTHER = "OTHER"


# Families that are NOT study-result tables: they carry governance, operational, bibliographic
# or glossary content and must never be routed into a §11/§12 RESULTS subsection or the §14 TLF
# dump, nor narrated with clinical result numbers. (Dec-15-2026 review: the ethics-approval id
# `2023-507268-37` was hallucinated into "PEAS population (N=507,268) ... 2023 ... ABC arm".)
NONDATA_FAMILIES = frozenset({
    TableFamily.ETHICS_APPROVAL,
    TableFamily.INVESTIGATOR_SITE,
    TableFamily.ADMINISTRATIVE,
    TableFamily.REFERENCES,
    TableFamily.ABBREVIATIONS,
})


def is_nondata_family(family: "TableFamily") -> bool:
    """True when a table is governance/operational/bibliographic/glossary furniture — not a
    study result. Such a table does not belong in §11/§12 results or §14, and a summary of it
    must not assert clinical numbers."""
    return family in NONDATA_FAMILIES


_DEGENERATE_GRID_SUMMARY = re.compile(
    r"(?i)\b(?:four rows and five columns|marks entries using X|parenthetical footnote references|"
    r"structured pattern across|between-group comparison of reported measures)\b|"
    r"\bcol(?:umn)?\s*\d+\b.*\bX\b",
)


_LAB_TERMS = re.compile(
    r"(?i)\b(?:haemoglobin|hemoglobin|white\s+blood|neutrophil|platelet|creatinine|alt\b|glucose|"
    r"laboratory\s+parameter|analyte)\b",
)
_ETHICS_TERMS = re.compile(
    r"(?i)\b(?:ethics|irb|iec|institutional\s+review|independent\s+ethics|approval\s+number|"
    r"regulatory\s+authority|governance)\b",
)
_SITE_TERMS = re.compile(
    r"(?i)\b(?:investigator|principal\s+investigator|site\s+name|study\s+centre|study\s+center|"
    r"enrol\w+|participating\s+centre)\b",
)


def classify_table_family(
    name: str,
    table_md: str = "",
    footnote: str = "",
    formal_caption: str = "",
) -> TableFamily:
    blob = " ".join(filter(None, [name, formal_caption, footnote, (table_md or "")[:2500]]))
    low = blob.lower()

    if re.search(r"schedule of (activities|assessments)|\bsoa\b", low):
        return TableFamily.SCHEDULE_OF_ASSESSMENTS
    # OBJECTIVES/ENDPOINTS = a DEFINITIONS table (objective <-> endpoint). A table that also carries
    # an analysis SET (PEAS/PPAS/…) or result markers (hazard ratio, 95% CI, p-value, placebo arm) is
    # an efficacy RESULTS table and must fall through to EFFICACY_RESULTS so it routes to §11.4/§11.5.
    if (
        re.search(r"objective|endpoint|efficacy\s+endpoint|safety\s+endpoint", low)
        and not re.search(r"adverse event|teae|\bsae\b", low)
        and not re.search(
            r"analysis set\b|\bpeas\b|\bseas\b|\bppas\b|hazard ratio|odds ratio|95%\s*ci|"
            r"p-?value|\bplacebo\b", low)
    ):
        return TableFamily.OBJECTIVES_ENDPOINTS
    # Site/center listings before ethics heuristics — captions may say "ethics" while the grid is PIs/sites.
    if re.search(r"(?i)\b(?:hospital|clinic|nhs\s+trust|university|medic\w+\s+associados)\b", blob) and re.search(
        r"(?i)\b(?:country|spain|france|brazil|singapore|macedonia|kingdom)\b", blob
    ):
        return TableFamily.INVESTIGATOR_SITE
    if _ETHICS_TERMS.search(low) and re.search(r"(?i)approval|irb|iec|committee", low):
        return TableFamily.ETHICS_APPROVAL
    if _SITE_TERMS.search(low) and re.search(r"\bsite\b|centre|center|country", low):
        return TableFamily.INVESTIGATOR_SITE
    if re.search(r"administrative\s+structure|study\s+administrative", low):
        return TableFamily.ADMINISTRATIVE
    # Synopsis / title-page fragment (ICH-E3 §1 labels) — not a result table.
    if re.search(
        r"name of sponsor|name of (?:the )?(?:finished|investigational|active)\s|"
        r"title of (?:the )?study|\bprotocol number\b|name of active ingredient",
        low,
    ):
        return TableFamily.ADMINISTRATIVE
    # Abbreviation glossary: title says abbreviations, or the grid is an Abbreviation|Definition list.
    _title = f"{name} {formal_caption}".lower()
    if re.search(r"\babbreviations?\b|\bacronyms?\b|\bglossary\b", _title) or re.search(
        r"(?mi)^\s*\|?\s*abbreviations?\s*\|\s*(?:definition|meaning|term|expansion|full)", table_md or ""
    ):
        return TableFamily.ABBREVIATIONS
    # Reference / bibliography list (title token, or a Reference|Citation grid). Guarded to the
    # standalone word so "reference range"/"reference treatment" never match.
    if re.search(r"\breferences?\b|\bbibliography\b|\bcitations?\b", _title) or re.search(
        r"(?mi)^\s*\|?\s*(?:reference|citation)s?\s*\|", table_md or ""
    ):
        return TableFamily.REFERENCES
    if re.search(r"demographic|baseline\s+characteristic", low):
        return TableFamily.DEMOGRAPHICS
    if re.search(r"disposition|withdrawn|completed\s+treatment", low):
        return TableFamily.DISPOSITION
    if re.search(r"\blaboratory\b|\bclinical\s+chemistry\b|\bhaematology\b|\bhematology\b", low):
        return TableFamily.LABORATORY
    if re.search(r"adverse event|\bsae\b|teae|serious adverse", low):
        return TableFamily.SAFETY_RESULTS
    if re.search(r"efficacy|hazard ratio|odds ratio|primary\s+endpoint|pgi-c", low):
        return TableFamily.EFFICACY_RESULTS
    return TableFamily.OTHER


def prompt_clause_for_family(family: TableFamily) -> str:
    """Extra constraints injected into summarize_table — never ask for lab analytes on non-lab tables."""
    if family == TableFamily.LABORATORY:
        return (
            "(3) For laboratory tables: name each analyte/parameter explicitly present in the grid "
            "(e.g. haemoglobin, WBC, neutrophils, platelets, creatinine, ALT, glucose) and report "
            "only values shown; do not mention parameters absent from the table.\n"
        )
    if family in (
        TableFamily.ETHICS_APPROVAL,
        TableFamily.INVESTIGATOR_SITE,
        TableFamily.ADMINISTRATIVE,
    ):
        return (
            "(3) This is an ethics, governance, site, or administrative table — describe committees, "
            "approvals, investigators, centres, countries, and operational roles ONLY. "
            "Do NOT mention laboratory parameters, haemoglobin, creatinine, ALT, glucose, or "
            "clinical chemistry; do NOT describe this as a laboratory assessment table.\n"
        )
    if family == TableFamily.SCHEDULE_OF_ASSESSMENTS:
        return (
            "(3) Describe the assessment SCHEDULE (visits, procedures, X markers, footnote letters). "
            "Explain what each footnote symbol/letter means for procedures marked X, using the "
            "footnote legend. Do NOT invent laboratory result values or treatment comparisons.\n"
        )
    if family == TableFamily.OBJECTIVES_ENDPOINTS:
        return (
            "(3) Describe objectives and endpoints listed in the table. Do NOT discuss laboratory "
            "analytes or AE counts unless they explicitly appear in the grid.\n"
        )
    return (
        "(3) Report only operational or clinical content visible in the table. "
        "Do NOT list standard laboratory analytes unless they appear as rows/columns in the grid.\n"
    )


def summary_is_degenerate_grid_narrative(summary: str) -> bool:
    """LLM narrating X/col-placeholder grids as if they were real data."""
    if not (summary or "").strip():
        return False
    if _DEGENERATE_GRID_SUMMARY.search(summary):
        return True
    if len(re.findall(r"\bcol(?:umn)?\s*\d+\b", summary, re.I)) >= 2:
        return True
    return False


# A summary that ASSERTS a clinical study result — a count/denominator, a percentage, an effect
# estimate + CI/p-value, a treatment-arm comparison, or an AE/SAE/median figure. On a NON-DATA
# family (ethics/site/admin/references/abbreviations) such an assertion can only be fabricated
# (those tables carry no results), so it is suppressed. Deliberately excludes bare years and plain
# site/approval identifiers so a faithful governance summary is never blanked.
_RESULT_ASSERTION_RE = re.compile(
    r"(?i)\bN\s*=\s*\d"
    r"|\b\d+(?:\.\d+)?\s*%"
    r"|\b(?:a?HR|a?OR|IRR|RR)\s*=?\s*\d"
    r"|95\s*%\s*CI"
    r"|\bp\s*[<=>≤≥]\s*0?\.\d"
    r"|hazard ratio|odds ratio|incidence (?:rate )?ratio"
    r"|\bplacebo\b|treatment arm|primary endpoint|secondary endpoint"
    r"|\bTEAEs?\b|\bSAEs?\b"
    r"|\bmedian\s+\d"
    r"|\b\d+\s+(?:patients?|subjects?)\b"
)


def summary_asserts_results(summary: str) -> bool:
    """True when a summary states a clinical study RESULT (count/%, effect estimate, arm
    comparison, AE/SAE/median). Used to reject fabricated numbers on non-data tables."""
    return bool(_RESULT_ASSERTION_RE.search(summary or ""))


def summary_should_be_suppressed(summary: str, family: TableFamily) -> bool:
    """Unified post-check after LLM (and optional review) passes."""
    if summary_is_degenerate_grid_narrative(summary):
        return True
    # A non-data (governance/operational/bibliographic/glossary) table has no study results to
    # report; a summary that asserts clinical result numbers for it is a hallucination.
    if is_nondata_family(family) and summary_asserts_results(summary):
        return True
    return summary_contradicts_family(summary, family)


# ---- efficacy vs safety domain (keep efficacy tables/figures out of §12 safety) -----
_EFFICACY_DOMAIN_RE = re.compile(
    r"(?i)\bPGI-?[CS]\b|\bAMRA\b"
    r"|time to (?:onset|substantial|complete|resolution|reduction|end of progression)"
    r"|symptom relief|onset of symptom"
    r"|primary (?:efficacy )?endpoint|secondary (?:efficacy )?endpoint"
    r"|efficacy (?:analysis set|outcomes?|endpoint|evaluation)"
    r"|\bPEAS\b|\bSEAS\b"
    r"|sensitivity analyses for the primary|supplemental analyses for the primary"
    r"|kaplan[- ]meier|\bICE-?\d|intercurrent event"
)
_SAFETY_DOMAIN_RE = re.compile(
    r"(?i)adverse event|\bAE[s']?\b|\bTEAEs?\b|\bSAEs?\b|serious adverse|treatment[- ]?emergent"
    r"|\bdeaths?\b|\bfatal\b|mortalit"
    r"|laborator|h[ae]matolog|clinical chemistr|urinalys|biochemistr"
    r"|vital sign|blood pressure|heart rate|\bECG\b|physical exam"
    r"|extent of exposure|exposure to|concomitant medication"
)


def table_is_efficacy_domain(
    name: str, table_md: str = "", footnote: str = "", formal_caption: str = "",
) -> bool:
    """True when a table/figure is an EFFICACY artefact (endpoint/PGI-C/AMRA/time-to-event/
    efficacy analysis set) and carries NO safety signal — so it must not be placed in a §12 SAFETY
    subsection. Conservative: a table that mentions AEs/SAEs/labs/vitals/exposure is treated as
    safety (not excluded), so a legitimate safety table is never moved out of §12."""
    blob = _blob(name, table_md, footnote, formal_caption)
    if _SAFETY_DOMAIN_RE.search(blob):
        return False
    return bool(_EFFICACY_DOMAIN_RE.search(blob))


def summary_contradicts_family(summary: str, family: TableFamily) -> bool:
    """Post-check: reject summaries that inject lab narrative onto non-lab families."""
    if not (summary or "").strip():
        return False
    if family in (TableFamily.LABORATORY, TableFamily.SAFETY_RESULTS):
        return False
    if family in (
        TableFamily.ETHICS_APPROVAL,
        TableFamily.INVESTIGATOR_SITE,
        TableFamily.ADMINISTRATIVE,
        TableFamily.OBJECTIVES_ENDPOINTS,
        TableFamily.SCHEDULE_OF_ASSESSMENTS,
    ):
        return bool(_LAB_TERMS.search(summary))
    return False


# ====================================================================================
# Phase 38 §5.2/§5.4 — analysis population + count unit (participants vs treated attacks)
# ====================================================================================
class AnalysisPopulation(str, Enum):
    PEAS = "PEAS"            # Primary Efficacy Analysis Set
    SEAS = "SEAS"            # Supportive Efficacy Analysis Set
    PPAS = "PPAS"            # Per-Protocol Analysis Set
    SAFETY = "SAFETY"        # Safety Analysis Set
    PK = "PK"               # Pharmacokinetic Analysis Set
    FAS = "FAS"             # Full Analysis Set
    ITT = "ITT"             # Intent-to-treat
    RANDOMIZED = "RANDOMIZED"
    ENROLLED = "ENROLLED"
    UNKNOWN = "UNKNOWN"


class CountUnit(str, Enum):
    PARTICIPANTS = "PARTICIPANTS"      # the row/denominator unit is patients/subjects
    TREATED_ATTACKS = "TREATED_ATTACKS"  # the unit is HAE attacks / treated attacks (crossover)
    EVENTS = "EVENTS"                  # the unit is adverse-event / occurrence counts
    SITES = "SITES"                    # the unit is sites/centres/committees (operational)
    UNKNOWN = "UNKNOWN"


# Order matters: the MOST specific label wins. Each entry = (population, compiled pattern).
# PEAS/SEAS/PPAS must be matched before the generic "efficacy"/"analysis set" phrasing.
_POP_PATTERNS: list[tuple["AnalysisPopulation", re.Pattern]] = [
    (AnalysisPopulation.PEAS, re.compile(r"(?i)\bprimary efficacy analysis set\b|\bPEAS\b")),
    (AnalysisPopulation.SEAS, re.compile(r"(?i)\bsupportive efficacy analysis set\b|\bSEAS\b")),
    (AnalysisPopulation.PPAS, re.compile(r"(?i)\bper[- ]protocol(?: analysis)? set\b|\bPPAS\b|\bPP set\b")),
    (AnalysisPopulation.PK, re.compile(r"(?i)\b(?:pharmacokinetic|PK)\s+(?:analysis\s+)?(?:set|population)\b|\bPKAS\b")),
    (AnalysisPopulation.SAFETY, re.compile(r"(?i)\bsafety analysis set\b|\bsafety set\b|\bsafety population\b")),
    (AnalysisPopulation.FAS, re.compile(r"(?i)\bfull analysis set\b|\bFAS\b")),
    (AnalysisPopulation.ITT, re.compile(r"(?i)\bintent(?:ion)?[- ]to[- ]treat\b|\bITT\b")),
    (AnalysisPopulation.RANDOMIZED, re.compile(r"(?i)\ball randomi[sz]ed\b|\brandomi[sz]ed (?:set|population|participants)\b")),
    (AnalysisPopulation.ENROLLED, re.compile(r"(?i)\ball enrolled\b|\benrolled (?:set|population)\b")),
]

_ATTACK_TERMS = re.compile(
    r"(?i)\btreated attacks?\b|\bper[- ]attack\b|\bnumber of attacks\b|\battacks treated\b|"
    r"\bHAE attacks?\b|\bqualifying attacks?\b|\battack[- ]level\b")
_PARTICIPANT_TERMS = re.compile(
    r"(?i)\b(?:participants?|patients?|subjects?)\b")
_EVENT_UNIT_TERMS = re.compile(
    r"(?i)\bnumber of events\b|\bevent count\b|\bepisodes?\b|\boccurrences?\b")
_SITE_UNIT_TERMS = re.compile(
    r"(?i)\bsites?\b|\bcentres?\b|\bcenters?\b|\bcommittees?\b|\binvestigators?\b")


def _blob(name: str, table_md: str, footnote: str, formal_caption: str) -> str:
    return " ".join(filter(None, [name, formal_caption, footnote, (table_md or "")[:3000]]))


def detect_analysis_population(
    name: str, table_md: str = "", footnote: str = "", formal_caption: str = "",
) -> "AnalysisPopulation":
    """Deterministically read the analysis SET a table belongs to from its caption/footnote/grid.
    Returns UNKNOWN when nothing explicit is stated (never guessed)."""
    blob = _blob(name, table_md, footnote, formal_caption)
    for pop, pat in _POP_PATTERNS:
        if pat.search(blob):
            return pop
    return AnalysisPopulation.UNKNOWN


def detect_count_unit(
    name: str, table_md: str = "", footnote: str = "", family: "TableFamily | None" = None,
) -> "CountUnit":
    """Deterministically read the UNIT a table counts (participants vs treated attacks vs events vs
    sites). Attacks win over participants when both appear, because a crossover attack-level table
    typically says 'participants with ... treated attacks' — the denominator is attacks."""
    blob = _blob(name, table_md, footnote, "")
    if family in (TableFamily.ETHICS_APPROVAL, TableFamily.INVESTIGATOR_SITE, TableFamily.ADMINISTRATIVE):
        if _SITE_UNIT_TERMS.search(blob):
            return CountUnit.SITES
    if _ATTACK_TERMS.search(blob):
        return CountUnit.TREATED_ATTACKS
    if family == TableFamily.SAFETY_RESULTS and _EVENT_UNIT_TERMS.search(blob):
        return CountUnit.EVENTS
    if _PARTICIPANT_TERMS.search(blob):
        return CountUnit.PARTICIPANTS
    if _EVENT_UNIT_TERMS.search(blob):
        return CountUnit.EVENTS
    return CountUnit.UNKNOWN


def population_prompt_clause(pop: "AnalysisPopulation", unit: "CountUnit") -> str:
    """Extra constraint injected into summarize_table so the summary STATES the population + unit and
    does not interchange analysis sets or confuse participants with attacks."""
    bits = []
    if pop != AnalysisPopulation.UNKNOWN:
        bits.append(
            f"The analysis population for this table is the {pop.value} set — state this population "
            f"explicitly and do NOT describe its counts as belonging to any other analysis set "
            f"(e.g. do not call a {pop.value} result an 'all randomized' or 'safety set' result).")
    if unit == CountUnit.TREATED_ATTACKS:
        bits.append(
            "The counting unit is TREATED ATTACKS, not participants — one participant may contribute "
            "several attacks. Report counts as attacks and never equate the number of attacks with a "
            "number of participants.")
    elif unit == CountUnit.PARTICIPANTS:
        bits.append("The counting unit is PARTICIPANTS (patients/subjects); report counts as participants.")
    if not bits:
        return ""
    return "(POPULATION) " + " ".join(bits) + "\n"


def summary_misstates_population(summary: str, pop: "AnalysisPopulation") -> bool:
    """Post-check: when a table's population is a KNOWN specific set, reject a summary that names a
    DIFFERENT specific set (a clear contradiction). Conservative: never fires on UNKNOWN, and only on
    a genuinely different named set — so it cannot blank a correct or population-silent summary."""
    if not (summary or "").strip() or pop == AnalysisPopulation.UNKNOWN:
        return False
    for other, pat in _POP_PATTERNS:
        if other == pop:
            continue
        # PEAS vs SEAS are both "efficacy" sets; only flag when the OTHER set is explicitly named.
        if pat.search(summary):
            # Allow the correct set to also appear (a summary may reference several sets correctly).
            own = dict(_POP_PATTERNS)[pop]
            if not own.search(summary):
                return True
    return False


# ---------------------------------------------------------------------------- contract
def make_table_id(source_component_id: str, caption: str, table_md: str, page: object = "") -> str:
    """Stable identity for one table instance: source component + caption + grid prefix + page.
    Used as the table->summary association key (spec §5.4) so a summary binds to its EXACT table,
    never by page proximity."""
    key = "|".join([
        str(source_component_id or ""), (caption or "").strip().lower(),
        str(page or ""), (table_md or "")[:400]])
    return "tbl:" + hashlib.sha256(key.encode("utf-8", "ignore")).hexdigest()[:20]


@dataclass
class TableContract:
    """Structured representation of one extracted table (spec §5.2, pragmatic subset)."""
    table_id: str
    source_component_id: str
    family: "TableFamily"
    population: "AnalysisPopulation"
    count_unit: "CountUnit"
    caption: str = ""
    page: object = ""
    destination_section: str = ""      # CSR subsection, set from the S-table router when it matches
    reconstruction_status: str = "RECONSTRUCTED"
    review_status: str = "UNREVIEWED"
    notes: list = field(default_factory=list)


def build_contract(
    name: str, table_md: str = "", footnote: str = "", formal_caption: str = "",
    source_component_id: str = "", page: object = "",
) -> "TableContract":
    """Assemble a TableContract from a table's text — the single association key + classification used
    by the summary path and the §10/§11/§12 routers."""
    caption = (formal_caption or name or "").strip()
    family = classify_table_family(name, table_md, footnote=footnote, formal_caption=formal_caption)
    pop = detect_analysis_population(name, table_md, footnote, formal_caption)
    unit = detect_count_unit(name, table_md, footnote, family=family)
    # A matched supplementary S-table carries its verified destination + authoritative population/unit
    # (read from the appendix caption), which override the generic detectors for that table only.
    dest = ""
    try:
        import csr_s_table_router as _sr
        _route = _sr.classify_s_table(name, formal_caption, table_md)
        if _route is not None:
            dest = _route.destination
            if _route.population != AnalysisPopulation.UNKNOWN:
                pop = _route.population
            if _route.count_unit != CountUnit.UNKNOWN:
                unit = _route.count_unit
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_table_intelligence")
    return TableContract(
        table_id=make_table_id(source_component_id, caption, table_md, page),
        source_component_id=str(source_component_id or ""),
        family=family, population=pop, count_unit=unit, caption=caption, page=page,
        destination_section=dest,
    )