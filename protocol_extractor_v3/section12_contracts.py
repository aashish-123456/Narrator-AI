"""CSR Section 12 — Phase 2: section boundaries, semantic contracts, source-role &
table-type classification, and protocol→CSR mapping.

Phase 2 is an EVIDENCE & SEMANTIC PREPARATION layer (it does NOT generate final CSR prose —
that is Phase 3). It sits on top of Phase 1 (study_context: identity gating) and the existing
verbatim engine (csr_section12_evidence: protocol lift + provenance) and the TLF routing
(csr_assembly). It adds, as structured data + reusable validators:

  * SECTION_CONTRACTS  -- per-subsection purpose, expected/required concepts, allowed & forbidden
                          source-roles, allowed table types (NOT baked into an LLM prompt).
  * classify_source_role(item)      -- PROTOCOL_DEFINITION / CSR_RESULT_TABLE / CONCOMITANT / ...
  * classify_table_type(item)       -- AE_INCIDENCE_TABLE / PATIENT_LEVEL_AE_LISTING / DEATH_* / ...
  * validate_table_for_section(...) -- accept/reject a table for a target subsection by its type.
  * detect_section12(result)        -- dynamic Section-12 boundary detection (TOC-aware).
  * protocol_map(result)            -- which protocol sections feed each CSR subsection (semantic).
  * build_phase2_report(...)        -- the §36/§37 debug/internal representation for Phase 3.

Nothing here hardcodes a study, a protocol section number, or a table number. Classification uses
table STRUCTURE + terminology + the Phase-1 identity decision, never a keyword blacklist. Protocol
evidence is kept in a SEPARATE channel from CSR result evidence (protocol never becomes a result).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


# ----------------------------------------------------------------- source roles / table types
PROTOCOL_ROLES = {"PROTOCOL_DEFINITION", "PROTOCOL_METHODOLOGY", "PROTOCOL_PLANNED_ASSESSMENT"}
RESULT_ROLES = {"CSR_RESULT_NARRATIVE", "CSR_RESULT_TABLE", "CSR_SUMMARY_TABLE",
                "CSR_PATIENT_LISTING", "CSR_STATISTICAL_RESULT"}

AE_TABLE_TYPES = {"AE_SUMMARY_TABLE", "AE_INCIDENCE_TABLE", "TREATMENT_RELATED_AE_TABLE",
                  "PATIENT_LEVEL_AE_LISTING"}
SAE_TABLE_TYPES = {"SAE_SUMMARY_TABLE", "SAE_PATIENT_LISTING"}
DEATH_TABLE_TYPES = {"DEATH_SUMMARY_TABLE", "DEATH_PATIENT_LISTING"}
EXPOSURE_TABLE_TYPES = {"EXPOSURE_TABLE", "TREATMENT_COMPLIANCE_TABLE"}
_AGGREGATE_TYPES = {"AE_SUMMARY_TABLE", "AE_INCIDENCE_TABLE", "TREATMENT_RELATED_AE_TABLE",
                    "SAE_SUMMARY_TABLE", "DEATH_SUMMARY_TABLE", "EXPOSURE_TABLE",
                    "TREATMENT_COMPLIANCE_TABLE"}
_PATIENT_TYPES = {"PATIENT_LEVEL_AE_LISTING", "SAE_PATIENT_LISTING", "DEATH_PATIENT_LISTING"}

# terminology for the non-safety table families (structure-aware where possible).
_CONMED_RE = re.compile(r"concomitant\s+(medication|therap|treatment|drug)|prior\s+medication|"
                        r"con[- ]?med|\batc\b|medication\s+class", re.I)
_LAB_RE = re.compile(r"laborator|haematolog|hematolog|biochemistr|clinical\s+chemistr|urinalys|"
                     r"\balt\b|\bast\b|creatinine|bilirubin|haemoglobin|hemoglobin|neutrophil\s+count|"
                     r"reference\s+range", re.I)
_VITAL_RE = re.compile(r"vital\s+sign|blood\s+pressure|\bheart\s+rate\b|pulse\s+rate|respiratory\s+rate|"
                       r"body\s+temperature|\bweight\b\s+and\s+height|physical\s+examination", re.I)
_ECG_RE = re.compile(r"\becg\b|electrocardiogram|\bqt\b|\bqtc\b|\bpr\s+interval\b|qrs", re.I)


def _text_of(item) -> str:
    return "\n".join(str(getattr(item, a, "") or "") for a in ("name", "markdown", "footnote"))


def classify_table_type(item) -> str:
    """Classify a TLF table by STRUCTURE + terminology (not table number). Order matters: a
    patient-level listing is detected structurally first within each family; specific safety
    families (death, SAE, exposure) take priority over the generic AE family; non-safety families
    (conmed/lab/vital/ecg) are separated out so they can be rejected from safety subsections."""
    import csr_assembly as A
    name = getattr(item, "name", "") or ""
    text = _text_of(item)
    patient = A.is_patient_level_listing(item)

    # exposure (name-gated, PK excluded) -- checked before AE so an "exposure" table isn't AE
    if A._EXPOSURE_NAME_RE.search(name) and not (
            A._EXPOSURE_PK_RE.search(name) and not re.search(
                r"duration|extent\s+of\s+exposure|treatment\s+exposure", name, re.I)):
        if re.search(r"compliance|adherence", name, re.I):
            return "TREATMENT_COMPLIANCE_TABLE"
        return "EXPOSURE_TABLE"

    # deaths as a safety event (not efficacy mortality analysis)
    if A._DEATH_GATE_RE.search(text) and not A._DEATH_ANALYSIS_RE.search(name) and (
            A._DEATH_SAFETY_RE.search(name) or A._DEATH_SAFETY_RE.search(text)):
        return "DEATH_PATIENT_LISTING" if patient else "DEATH_SUMMARY_TABLE"

    # non-safety families -- only when the table is NOT actually an AE/SAE table
    is_ae = bool(A._AE_GATE_RE.search(text))
    if not is_ae:
        if _CONMED_RE.search(text):
            return "CONCOMITANT_MEDICATION_TABLE"
        if _ECG_RE.search(text):
            return "ECG_TABLE"
        if _VITAL_RE.search(text):
            return "VITAL_SIGN_TABLE"
        if _LAB_RE.search(text):
            return "LAB_TABLE"
        return "OTHER"

    # serious adverse events (specific) -- an SAE table, not the general AE incidence table
    if A._SAE_TITLE_RE.search(name) and not A._AE_GENERAL_RE.search(name):
        return "SAE_PATIENT_LISTING" if patient else "SAE_SUMMARY_TABLE"

    # adverse-event family
    if patient:
        return "PATIENT_LEVEL_AE_LISTING"
    if A._AE_RELATED_RE.search(text):
        return "TREATMENT_RELATED_AE_TABLE"
    if A._AE_INCIDENCE_RE.search(text):
        return "AE_INCIDENCE_TABLE"
    return "AE_SUMMARY_TABLE"


def classify_source_role(item, *, document_type: str = "TLF") -> str:
    """The evidence's source role. A TLF/results table maps to a CSR_* result role by its table
    type (patient listing -> CSR_PATIENT_LISTING; aggregate -> CSR_RESULT_TABLE); non-safety tables
    keep their own role so they can be rejected from safety subsections. Protocol evidence
    (EvidenceBlock, document_type='PROTOCOL') maps to PROTOCOL_DEFINITION vs METHODOLOGY vs PLANNED
    by its own wording -- it is NEVER a result role."""
    if str(document_type).upper() == "PROTOCOL":
        text = getattr(item, "markdown", "") or _text_of(item)
        if re.search(r"\b(is|are)\s+defined\s+as|\bdefinition\b|\bmeans\b|is\s+any\s+untoward|"
                     r"refers?\s+to|\bcriteria\b", text, re.I):
            return "PROTOCOL_DEFINITION"
        if re.search(r"will\s+be\s+(summari[sz]ed|analy[sz]ed|tabulat|present|calculat|derived)|"
                     r"statistical|analysis\s+population|by\s+treatment\s+group", text, re.I):
            return "PROTOCOL_METHODOLOGY"
        return "PROTOCOL_PLANNED_ASSESSMENT"
    tt = classify_table_type(item)
    if tt in _PATIENT_TYPES:
        return "CSR_PATIENT_LISTING"
    if tt == "CONCOMITANT_MEDICATION_TABLE":
        return "CONCOMITANT_MEDICATION"
    if tt == "LAB_TABLE":
        return "LAB_RESULT"
    if tt == "VITAL_SIGN_TABLE":
        return "VITAL_SIGN"
    if tt == "ECG_TABLE":
        return "ECG"
    if tt in _AGGREGATE_TYPES:
        return "CSR_RESULT_TABLE"
    return "UNKNOWN"


# ----------------------------------------------------------------- section contracts
@dataclass
class SectionExtractionContract:
    section: str
    title: str
    purpose: str
    protocol_concepts: list = field(default_factory=list)
    required_result_concepts: list = field(default_factory=list)
    allowed_table_types: set = field(default_factory=set)
    forbidden_source_roles: set = field(default_factory=set)
    patient_listing_allowed: bool = False
    aggregate_table_allowed: bool = True

    @property
    def allowed_source_roles(self) -> set:
        roles = {"CSR_RESULT_NARRATIVE", "CSR_RESULT_TABLE", "CSR_SUMMARY_TABLE",
                 "CSR_STATISTICAL_RESULT", "PROTOCOL_DEFINITION"}
        if self.patient_listing_allowed:
            roles.add("CSR_PATIENT_LISTING")
        return roles - self.forbidden_source_roles


_NON_SAFETY = {"CONCOMITANT_MEDICATION", "LAB_RESULT", "VITAL_SIGN", "ECG"}

SECTION_CONTRACTS = {
    "12.1": SectionExtractionContract(
        "12.1", "EXTENT OF EXPOSURE",
        "Actual treatment/procedure exposure (duration, dose, cycles, % exposed).",
        protocol_concepts=["planned dose", "dose frequency", "treatment duration", "dose modification",
                           "dose interruption", "treatment discontinuation", "compliance"],
        required_result_concepts=["exposure_duration", "doses_administered", "subjects_exposed"],
        allowed_table_types=EXPOSURE_TABLE_TYPES,
        forbidden_source_roles=_NON_SAFETY, patient_listing_allowed=True),
    "12.2.1": SectionExtractionContract(
        "12.2.1", "BRIEF SUMMARY OF ADVERSE EVENTS",
        "Overall AE / SAE / TEAE / treatment-related AE summary (high-level).",
        protocol_concepts=["AE definition", "severity", "seriousness", "causality",
                           "treatment-emergent", "safety population"],
        required_result_concepts=["subjects_with_ae", "subjects_with_sae", "overall_summary"],
        allowed_table_types={"AE_SUMMARY_TABLE", "AE_INCIDENCE_TABLE", "SAE_SUMMARY_TABLE"},
        forbidden_source_roles=_NON_SAFETY, patient_listing_allowed=False),
    "12.2.2": SectionExtractionContract(
        "12.2.2", "INCIDENCE OF ADVERSE EVENTS",
        "Aggregate AE incidence by SOC/PT, treatment group, severity, relationship.",
        protocol_concepts=["AE definition", "severity", "treatment-emergent", "collection period"],
        required_result_concepts=["ae_incidence", "soc_pt_counts"],
        allowed_table_types={"AE_INCIDENCE_TABLE", "AE_SUMMARY_TABLE", "TREATMENT_RELATED_AE_TABLE"},
        forbidden_source_roles=_NON_SAFETY, patient_listing_allowed=False),
    "12.2.3": SectionExtractionContract(
        "12.2.3", "TREATMENT RELATED ADVERSE EVENTS",
        "Actual treatment-related (causality) AE results.",
        protocol_concepts=["causal relationship", "severity", "treatment-emergent", "safety population"],
        required_result_concepts=["treatment_related_ae", "causality"],
        allowed_table_types={"TREATMENT_RELATED_AE_TABLE"},
        forbidden_source_roles=_NON_SAFETY, patient_listing_allowed=False),
    "12.2.4": SectionExtractionContract(
        "12.2.4", "LISTING OF ADVERSE EVENTS BY PATIENTS",
        "Patient-level AE listing (subject-level rows).",
        protocol_concepts=[],
        required_result_concepts=["patient_ae_rows"],
        allowed_table_types={"PATIENT_LEVEL_AE_LISTING"},
        forbidden_source_roles=_NON_SAFETY, patient_listing_allowed=True,
        aggregate_table_allowed=False),
    "12.3": SectionExtractionContract(
        "12.3", "SERIOUS ADVERSE EVENTS AND OTHER SIGNIFICANT ADVERSE EVENTS",
        "Actual SAE / significant-AE results.",
        protocol_concepts=["SAE definition", "seriousness criteria", "hospitalization",
                           "life-threatening", "death", "causality", "reporting", "follow-up"],
        required_result_concepts=["subjects_with_sae", "sae_by_soc_pt", "treatment_related_sae"],
        allowed_table_types=SAE_TABLE_TYPES | {"DEATH_SUMMARY_TABLE", "DEATH_PATIENT_LISTING"},
        forbidden_source_roles=_NON_SAFETY, patient_listing_allowed=True),
    "12.4": SectionExtractionContract(
        "12.4", "DEATHS",
        "Actual deaths (as a safety event) — counts, cause, treatment relationship.",
        protocol_concepts=["death reporting", "cause of death", "causality", "follow-up",
                           "fatal AE/SAE"],
        required_result_concepts=["death_count", "cause_of_death", "treatment_relationship"],
        allowed_table_types=DEATH_TABLE_TYPES,
        forbidden_source_roles=_NON_SAFETY, patient_listing_allowed=True),
}


@dataclass
class TableValidation:
    accepted: bool
    table_type: str
    reasons: list = field(default_factory=list)
    secondary: bool = False       # accepted only as secondary/contextual evidence, not primary


def validate_table_for_section(item, section: str) -> TableValidation:
    """Accept/reject a TLF table for a target Section-12 subsection using its TABLE TYPE against the
    subsection's contract. A non-safety table (conmed/lab/vital/ecg) is rejected from every safety
    subsection; a wrong safety-table type is rejected (e.g. an aggregate incidence table for the
    §12.2.4 patient listing, or a patient listing as PRIMARY evidence for §12.2.2). Adjacent
    subsections are protected because each has a distinct allowed_table_types set."""
    contract = SECTION_CONTRACTS.get(section)
    tt = classify_table_type(item)
    if contract is None:
        return TableValidation(True, tt, ["NO_CONTRACT"])
    role = classify_source_role(item)
    if role in contract.forbidden_source_roles or tt in {"CONCOMITANT_MEDICATION_TABLE",
                                                          "LAB_TABLE", "VITAL_SIGN_TABLE", "ECG_TABLE"}:
        return TableValidation(False, tt, [f"FORBIDDEN_ROLE:{role}", f"WRONG_TABLE_TYPE:{tt}"])
    if tt in contract.allowed_table_types:
        return TableValidation(True, tt, ["TABLE_TYPE_MATCH"])
    # patient listing where only aggregates are wanted -> secondary/context only, not primary
    if tt in _PATIENT_TYPES and not contract.patient_listing_allowed:
        return TableValidation(True, tt, ["PATIENT_LISTING_SECONDARY_ONLY"], secondary=True)
    # aggregate where only a patient listing is wanted (e.g. 12.2.4) -> reject
    if tt in _AGGREGATE_TYPES and not contract.aggregate_table_allowed:
        return TableValidation(False, tt, [f"WRONG_TABLE_TYPE:{tt}", "AGGREGATE_NOT_A_LISTING"])
    return TableValidation(False, tt, [f"WRONG_TABLE_TYPE:{tt}"])


# ----------------------------------------------------------------- rules-driven TLF name search
# The reference CSR-rules document lists, for each §12 subsection, the terminology of the TABLES that
# belong under it ("Related terms": e.g. §12.2.2 INCIDENCE OF ADVERSE EVENTS -> tables whose NAME says
# "Incidence"). Per the user's rule, the SAME rules used to pull protocol content are applied to the
# TLF side: for a subsection we search every TLF table's NAME for that subsection's rule terms and, if
# a table matches AND its table TYPE genuinely fits the subsection (validate_table_for_section, so a
# non-safety or wrong-family table is still rejected), we populate it there. Nothing here is a table
# number or a study-specific name -- only the doc's per-subsection terminology + structural validation.
_S12_RULE_NAME_TERMS = {
    "12.1": re.compile(
        r"extent\s+of\s+exposure|(?<!pk\s)exposure|duration\s+of\s+(exposure|treatment|dosing|therapy)|"
        r"treatment\s+duration|cumulative\s+dose|total\s+dose|dose(?:s)?\s+(administered|received|delivered|"
        r"taken)|treatment\s+compliance|\bcompliance\b|\badherence\b|treatment\s+procedures?", re.I),
    "12.2.1": re.compile(
        r"summary\s+of\s+(adverse|treatment[- ]?emergent|safety)|overall\s+summary|adverse\s+event(?:s)?\s+"
        r"(summary|overview)|overview\s+of\s+adverse|number\s+of\s+subjects\s+with\s+(?:any\s+)?adverse", re.I),
    "12.2.2": re.compile(r"\bincidence\b|\bfrequenc", re.I),
    "12.2.3": re.compile(
        r"treatment[- ]?related|drug[- ]?related|study\s+drug[- ]?related|related\s+adverse|"
        r"\bcausal|relationship\s+to\s+(study\s+)?(drug|treatment)", re.I),
    "12.2.4": re.compile(
        r"\blisting\b|by\s+(subject|patient)|individual\s+(subject|patient|adverse)|patient[- ]?level|"
        r"subject[- ]?level|line\s+listing", re.I),
    "12.3": re.compile(
        r"serious\s+adverse|\bsae(s)?\b|significant\s+adverse|hospitali[sz]|life[- ]?threatening", re.I),
    "12.4": re.compile(r"\bdeath(s)?\b|\bfatal|mortalit|died|cause\s+of\s+death", re.I),
    "12.5": re.compile(
        r"laborator|h[ae]+matolog|clinical\s+chemistr|biochemistr|urinalys|liver\s+function|renal\s+function|"
        r"coagulation|electrolyte|reference\s+range|shift\s+table", re.I),
    "12.5.1": re.compile(
        r"laborator|h[ae]+matolog|clinical\s+chemistr|biochemistr|urinalys|liver\s+function|renal\s+function|"
        r"coagulation|electrolyte|reference\s+range|shift\s+table|laboratory\s+parameter", re.I),
    "12.6": re.compile(
        r"vital\s+sign|physical\s+exam|\becg\b|electrocardiog|blood\s+pressure|heart\s+rate|pulse\s+rate|"
        r"respiratory\s+rate|body\s+temperature", re.I),
}
# subsections with no contract in SECTION_CONTRACTS (labs/vitals) -- gate by table FAMILY instead.
_S12_RULE_FAMILY = {
    "12.5": {"LAB_TABLE"},
    "12.6": {"VITAL_SIGN_TABLE", "ECG_TABLE"},
}


def _rule_table_key(item):
    return getattr(item, "key", None) or getattr(item, "name", None) or id(item)


def tables_for_section(items, section: str, *, exclude_keys=None) -> list:
    """Rules-driven TLF search for one §12 subsection: return the TLF tables whose NAME matches the
    subsection's rule terminology AND whose table type genuinely fits the subsection. `exclude_keys`
    lets the caller skip tables already routed elsewhere (so a table is never placed twice). Order of
    `items` is preserved; duplicates are removed. Additive to the structural routing, not a
    replacement -- it only surfaces genuinely-related tables the structural router did not place."""
    term = _S12_RULE_NAME_TERMS.get(section)
    if term is None or not items:
        return []
    exclude = set(exclude_keys or ())
    family = _S12_RULE_FAMILY.get(section)
    out, seen = [], set()
    for it in items or []:
        name = getattr(it, "name", "") or ""
        if not term.search(name):
            continue
        if family is not None:                     # labs/vitals: no contract -> gate by family
            if classify_table_type(it) not in family:
                continue
        else:                                       # safety subsections: full contract validation
            v = validate_table_for_section(it, section)
            if not v.accepted or v.secondary:       # primary-type matches only (no listing-as-context)
                continue
        k = _rule_table_key(it)
        if k in exclude or k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out


# ----------------------------------------------------------------- section boundary detection
_TOC = re.compile(r"\.{4,}")                       # dotted leaders -> a table-of-contents row
_S12 = re.compile(r"^(12(?:\.\d+){0,2})\b")


@dataclass
class CSRSectionContext:
    section_number: str
    raw_title: str
    normalized_title: str
    parent_section: str
    start_page: int = -1
    end_page: int = -1
    source_role: str = "CSR_SECTION_HEADING"


def normalize_section_heading(raw: str) -> tuple[str, str]:
    """(section_number, normalized_title) from a raw heading. Normalizes case, whitespace, hyphen
    and Unicode punctuation; keeps the raw for audit at the call site. Returns ('', '') if the line
    is not a Section-12 heading."""
    s = re.sub(r"\s+", " ", (raw or "").replace("–", "-").replace("—", "-")).strip()
    m = re.match(r"^(12(?:\.\d+){0,2})\.?\s+(.+)$", s)
    if not m:
        return "", ""
    num = m.group(1)
    title = re.sub(r"[-‐-―]", "-", m.group(2)).upper().strip(" .:")
    return num, title


def detect_section12(result) -> list:
    """Dynamically detect Section 12 and its subsections in a document (protocol OR CSR) from its
    HEADINGS, not page numbers alone. TOC lines (dotted leaders) are used only to know a section
    exists — they are marked SECTION_NAVIGATION and never returned as content. A section ends
    immediately before the next sibling/section heading. Returns list[CSRSectionContext] in order."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
    except Exception:
        return []

    def _is_toc_page(text: str) -> bool:
        lines = [l for l in text.splitlines() if l.strip()]
        if not lines:
            return False
        # a contents page: many dotted-leader rows, OR mostly "<num> Title <pageno>" nav rows
        leaders = sum(1 for l in lines if _TOC.search(l))
        navrows = sum(1 for l in lines if re.match(r"^\s*\d+(?:\.\d+)*\.?\s+\S.*?\s+\d{1,3}\s*$", l))
        return leaders >= 4 or (len(lines) >= 8 and navrows >= max(6, len(lines) * 0.5))

    # title -> section number, from the contracts (so a heading whose NUMBER is Word auto-numbered
    # and absent from the text layer -- e.g. "BRIEF SUMMARY OF ADVERSE EVENTS" -- is still placed).
    title_to_num = {c.title: sec for sec, c in SECTION_CONTRACTS.items()}
    title_to_num["SAFETY EVALUATION"] = "12"
    title_to_num["ADVERSE EVENTS"] = "12.2"
    _MONTHS = re.compile(r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)", re.I)

    def _title_match(norm_title: str) -> str:
        """A §12 section number if this heading TITLE matches a known contract title: EXACTLY, or
        the line is a PREFIX of a (long) contract title -- i.e. a heading that WRAPPED onto two
        lines. A prose line that merely STARTS WITH a short title (e.g. 'DEATHS WORLDWIDE ...') is
        NOT a match, so titles like 'DEATHS' require the whole line to equal them."""
        nt = norm_title.strip(" .:")
        if nt in title_to_num:
            return title_to_num[nt]
        for t, sec in title_to_num.items():
            if len(t) >= 24 and len(nt) >= 20 and t.startswith(nt):   # wrapped long heading only
                return sec
        return ""

    raw_found: list = []                       # (num, raw, title, page, literal) -- deduped later
    for pg in range(doc.page_count):
        text = doc[pg].get_text("text")
        if _is_toc_page(text):                 # TOC = SECTION_NAVIGATION, never content evidence
            continue
        for ln in text.splitlines():
            s = ln.strip()
            if not s or _TOC.search(s) or len(s) > 88:
                continue
            lead = re.match(r"^(\d+(?:\.\d+)*)\b", s)
            num, title = normalize_section_heading(s)     # literal "12.x TITLE"
            literal = bool(num)
            # a bare top-level "12 ..." is the section only when its title is the safety-eval title;
            # otherwise it's prose/cross-reference ("12 OCT 2016", "12 PATIENTS WITH ...").
            if num and "." not in num and _title_match(title) != "12":
                num = ""
            if num and _MONTHS.match(title):               # "12 OCT 2016" is a date, not a heading
                num = ""
            if num and "." in num:
                # a literal numbered subsection must actually look like its contract title (guards
                # against a table title / cross-reference that happens to start "12.2 ...").
                ct = SECTION_CONTRACTS.get(num)
                if ct is not None and _title_match(title) != num and not title.startswith(ct.title[:14]):
                    num = ""
            if not num:
                # title-only heading (Word auto-number absent) -- but not if the line carries a
                # NON-12 section number ("9.5.1.2.1 Extent of Exposure" is a §9.5 heading).
                if lead and not lead.group(1).startswith("12"):
                    continue
                nt = re.sub(r"\s+", " ", s.replace("–", "-").replace("—", "-")).upper().strip(" .:")
                nt = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", nt)
                sec = _title_match(nt)
                if not sec:
                    continue
                num, title = sec, nt
            if re.match(r"^12(?:\.\d+)?\s+(month|week|day|mg|ml|hour|patient|subject|of|to|and|or)",
                        s, re.I) or re.search(r"\s\d{1,3}\s*$", s):
                continue
            raw_found.append((num, s, title, pg, literal))
    doc.close()
    if not raw_found:
        return []
    # Anchor: the page where Section 12 actually BEGINS (first literal-numbered 12 / 12.1 / 12.2
    # heading in the body). Earlier hits that match a §12 title are cross-references / table titles
    # elsewhere in the document, so they are dropped -- this fixes ordering on a real authored CSR.
    starts = [pg for (num, s, t, pg, lit) in raw_found if lit and num in ("12", "12.1", "12.2")]
    anchor = min(starts) if starts else 0
    seen: set = set()
    found: list = []
    for num, s, title, pg, lit in sorted(raw_found, key=lambda z: z[3]):
        if pg < anchor or num in seen:
            continue
        seen.add(num)
        parent = num.rsplit(".", 1)[0] if "." in num else ""
        found.append(CSRSectionContext(num, s, title, parent, start_page=pg))
    for i, c in enumerate(found):
        c.end_page = (found[i + 1].start_page if i + 1 < len(found) else -1)
    return found


# ----------------------------------------------------------------- protocol -> CSR mapping
_KEY_TO_SECTION = {"exposure": "12.1", "ae": "12.2.1", "sae": "12.3", "deaths": "12.4"}


def protocol_map(result=None, evidence: dict | None = None) -> dict:
    """Which PROTOCOL sections feed each CSR subsection, derived semantically from the verbatim
    engine's evidence blocks. Pass `evidence` (an already-built csr_section12_evidence.build_all
    result) to avoid recomputing; otherwise it is built from `result`. Each entry keeps the protocol
    section number, heading, match type and inferred source-role. Section numbers are discovered."""
    out: dict = {}
    if evidence is not None:
        allb = evidence
    else:
        import csr_section12_evidence as EV
        try:
            allb = EV.build_all(result)
        except Exception:
            return out
    for key, blocks in allb.items():
        sec = _KEY_TO_SECTION.get(key, key)
        rows = []
        for b in blocks:
            rows.append({
                "protocol_section": getattr(b, "source_section", ""),
                "protocol_title": getattr(b, "source_heading", ""),
                "concept": getattr(b, "semantic_topic", ""),
                "match_type": getattr(b, "match_type", ""),
                "source_role": classify_source_role(b, document_type="PROTOCOL"),
            })
        out[sec] = rows
    return out


# ----------------------------------------------------------------- Phase 2 report (§36/§37)
def build_phase2_report(tlf_items, study_ctx=None, *, protocol_mapping: dict | None = None,
                        result=None, evidence: dict | None = None) -> dict:
    """The Phase-2 internal representation / debug artifact (no final prose — that is Phase 3).
    For each Section-12 subsection: its semantic contract, the mapped protocol sections (definition
    channel), and each RESULT (TLF) candidate's study-identity decision + source-role + table-type +
    section validation (result channel). Protocol and result channels are kept separate so a protocol
    definition can never be presented as an actual result. Pass `protocol_mapping` (from
    `protocol_map`) to avoid recomputing it."""
    import study_context as SC
    pmap = protocol_mapping if protocol_mapping is not None else protocol_map(result, evidence)
    report: dict = {"study": (study_ctx.summary() if study_ctx else ""), "sections": {}}
    for sec, contract in SECTION_CONTRACTS.items():
        result_rows = []
        for it in tlf_items or []:
            id_res = (SC.validate_source_identity(SC._item_text(it), study_ctx)
                      if study_ctx is not None else None)
            study_ok = (id_res.accepted if id_res is not None else True)
            tv = validate_table_for_section(it, sec)
            # a table is section-usable only if BOTH study identity AND table-type validate
            accepted = bool(study_ok and tv.accepted)
            if tv.table_type in ("OTHER",) and not accepted:
                pass
            reasons = list(tv.reasons)
            if id_res is not None and not study_ok:
                reasons = ["STUDY_ID_MISMATCH"] + reasons
            result_rows.append({
                "candidate": getattr(it, "name", "")[:60],
                "source_role": classify_source_role(it),
                "table_type": tv.table_type,
                "study_match": (id_res.study_match if id_res is not None else None),
                "section_match": tv.accepted,
                "accepted": accepted,
                "secondary": tv.secondary,
                "reasons": reasons,
            })
        report["sections"][sec] = {
            "title": contract.title,
            "purpose": contract.purpose,
            "semantic_contract": {
                "protocol_concepts": contract.protocol_concepts,
                "required_result_concepts": contract.required_result_concepts,
                "allowed_table_types": sorted(contract.allowed_table_types),
                "forbidden_source_roles": sorted(contract.forbidden_source_roles),
                "patient_listing_allowed": contract.patient_listing_allowed,
                "aggregate_table_allowed": contract.aggregate_table_allowed,
            },
            "protocol_mapping": pmap.get(sec, []),
            "result_evidence": result_rows,
            "status": ("FOUND" if any(r["accepted"] for r in result_rows)
                       else ("PROTOCOL_ONLY" if pmap.get(sec) else "NO_VALID_SOURCE_EVIDENCE")),
        }
    return report
