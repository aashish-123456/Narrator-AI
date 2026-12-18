"""CSR §11 EFFICACY EVALUATIONS — source-aware engine (Protocol context + TLF results).

Follows the same source-separation rule as §12: the PROTOCOL/SAP give planned context (data-set
definitions, planned duration, endpoint definitions) and the TLF gives the ACTUAL results. This
module provides:

  * efficacy_tlf_routing(tlf_items, study_ctx): semantically route the study's TLF tables to the
    §11 subsections — 11.2 demographics/baseline, 11.3 treatment compliance, 11.4 study duration,
    11.5 efficacy results — by table CONTENT (not title alone), with a STUDY-IDENTITY gate so a
    wrong-study table is never used (identity beats semantic similarity).
  * build_section11(protocol_result, study_ctx): the PROTOCOL narrative lifted verbatim for
    11.1 Data Sets Analysed and 11.4 Study Duration; 11.5.6 Efficacy Conclusions falls back to an
    explicit NOT_STATED note (conclusions are a results-driven medical-writer judgement, never
    fabricated here).

Study-independent: only clinical heading/term wording is matched — no study names, endpoints or
table numbers hardcoded.
"""

from __future__ import annotations

import re

from csr_section12_evidence import EvidenceBlock, SubsectionSpec, build_evidence
from csr_exc import swallow

# ----------------------------------------------------------------- TLF routing to §11 subsections
_DEMO_RE = re.compile(
    r"demograph|baseline\s+(characteristic|demographic|disease|clinical)|\bbaseline\b.*\b(age|sex|"
    r"race|weight|height|bmi)\b|\bage\b|\bsex\b|\bgender\b|\brace\b|ethnic|body\s+mass|"
    r"medical\s+history|prior\s+(disease|therap|treatment|medication|cancer)|disease\s+"
    r"(duration|severity|stage|grade|characteristic)", re.I)
# Content-based demographics signal (for tables whose NAME is generic, e.g. "Table"): a real
# baseline/demographics table co-mentions age+sex or carries explicit demographic markers.
_DEMO_CONTENT_RE = re.compile(
    r"demographic|baseline\s+character|\bage\b[^|]{0,40}\bsex\b|\bsex\b[^|]{0,40}\bage\b|"
    r"age,?\s*(median|mean)|female\s+sex|sex,?\s*n\s*\(", re.I)
_COMPL_RE = re.compile(
    r"compliance|adherence|treatment\s+administration|dose(s)?\s+(administered|received|taken)|"
    r"doses?\s+missed|treatment\s+interruption", re.I)
_DURATION_RE = re.compile(
    r"(study|treatment|exposure|follow[- ]?up)\s+duration|duration\s+of\s+(study|treatment|"
    r"exposure|therapy|follow[- ]?up)|time\s+on\s+(study|treatment)|observation\s+period|"
    r"extent\s+of\s+follow[- ]?up", re.I)
_EFF_RE = re.compile(
    r"\befficacy\b|\bendpoint\b|response\s+(rate|analysis|status)|primary\s+(efficacy|analysis|"
    r"endpoint|outcome)|secondary\s+(efficacy|analysis|endpoint|outcome)|(metastasis|progression)"
    r"[- ]free|overall\s+survival|time\s+to\s+(event|metastasis|progression|death|response)|"
    r"responder|hazard\s+ratio|odds\s+ratio|\bmfs\b|\bpfs\b|\bos\b|kaplan[- ]?meier|"
    r"change\s+from\s+baseline\s+in\s+.*(score|response|tumou?r|lesion)", re.I)
# a table that is SAFETY/other, never routed into §11
_EFF_EXCLUDE = re.compile(
    r"adverse\s+event|\bae\b|\bteae\b|\bsae\b|serious\s+adverse|\bdeath|\bfatal|mortalit|"
    r"laborator|h[ae]matolog|clinical\s+chemistr|urinalys|vital\s+sign|\becg\b|electrocardiog|"
    r"concomitant\s+medication|extent\s+of\s+exposure|disposition|protocol\s+deviation", re.I)
# an EFFICACY-ANALYSIS table (statistical analysis of the study endpoint) -> §11.5 even when the
# endpoint itself is mortality/time-to-death: mortality-as-efficacy, not death-as-safety. Death
# LISTINGS ("characteristics of patients who died", "deaths by arm") do NOT match this.
_EFF_ANALYSIS_RE = re.compile(
    r"primary\s+endpoint|secondary\s+endpoint|coefficients?\s+(of|for)|"
    r"cox\s+(proportional|model|regression)|restricted\s+mean\s+survival|\brmst\b|"
    r"risk\s+ratio|hazard\s+ratio|incidence\s+rate\s+ratio|time\s+to\s+event|"
    r"logistic\s+regression|imputation\s+model|subgroup\s+analys|sensitivity\s+analys", re.I)
# but a death/mortality LISTING is still a safety death table, not an efficacy analysis
_DEATH_LISTING_RE = re.compile(
    r"patients?\s+who\s+died|characteristics\s+of\s+.*died|deaths?\s+by\s+(arm|group|treatment)|"
    r"listing\s+of\s+deaths|fatal\s+(adverse\s+event|ae)s?\b", re.I)
# Planned endpoint/objective definition tables — not actual efficacy results (§11.5).
_ENDPOINT_DEFINITION_ONLY = re.compile(
    r"(?i)^(summary\s+of\s+)?endpoint\s+definitions?|definitions?\s+of\s+(primary|secondary)\s+"
    r"endpoint|objectives?\s+and\s+endpoints?\b(?!.*\banalys)|efficacy\s+variables?\s*\("
    r"planned\)|primary\s+and\s+secondary\s+endpoints?\s*$")
# a missing-data / imputation / dropout table -> §11.5.2.1 (Handling of Dropouts or Missing Data),
# NOT the general efficacy bucket (e.g. "Overview of missing values", "Variables included in the
# imputation models").
_MISSING_RE = re.compile(
    r"missing\s+(value|data|observation)|imputation\s+model|handling\s+of\s+(missing|dropout)|"
    r"\bdrop-?out\s+(rate|analysis|summary)|incomplete\s+(data|crf)", re.I)


def _text(it) -> str:
    return "\n".join(str(getattr(it, a, "") or "") for a in ("name", "markdown", "footnote"))


# Phase 38: the published-appendix S-tables carry their own verified destination. This tool numbers
# §11.4 = study duration and §11.5 = efficacy results, so the router's efficacy destination ("11.4" in
# the ICH-E3 spec the router follows) maps to THIS template's efficacy leaf "11.5". Baseline/compliance
# coincide. An S-table whose true home is outside §11 (§10 disposition, §12 safety, §9.5 definitions)
# is excluded here ("" -> None) so the §10/§12 routers place it instead.
_S_DEST_TO_S11_LEAF = {"11.2": "11.2", "11.3": "11.3", "11.4": "11.5"}


def _s_table_section11_leaf(name: str, blob: str) -> str | None:
    """§11 leaf for an explicit appendix S-table, "" if the S-table belongs OUTSIDE §11, or None if
    it is not an S-table (caller then uses the generic family routing). Explicit 'Table S<n>' only, so
    a real sponsor TLF table (numbered 14.x, never 'Table S<n>') is never captured by keyword."""
    try:
        import csr_s_table_router as _sr
        sid = _sr.s_id_from(name, name, blob)
        if not sid:
            return None
        r = _sr.S_TABLE_ROUTES[sid]
    except Exception:
        return None
    if r.data_class == "DEFINITION":
        return ""  # S1 endpoint definitions are not a §11 result
    return _S_DEST_TO_S11_LEAF.get(r.destination, "")


def tlf_home_subsection(it) -> str | None:
    """Single §11 leaf for one TLF table (same priority as efficacy_tlf_routing)."""
    name = getattr(it, "name", "") or ""
    blob = _text(it)
    s_leaf = _s_table_section11_leaf(name, blob)
    if s_leaf is not None:
        return s_leaf or None
    if _ENDPOINT_DEFINITION_ONLY.search(name.strip()):
        return None
    if _DEMO_RE.search(name) or _DEMO_CONTENT_RE.search(blob):
        return "11.2"
    if _COMPL_RE.search(name):
        return "11.3"
    if _DURATION_RE.search(name):
        return "11.4"
    if _MISSING_RE.search(name):
        return "11.5.2.1"
    if _EFF_ANALYSIS_RE.search(name) and not _DEATH_LISTING_RE.search(name):
        return "11.5"
    if _EFF_RE.search(name) and not _EFF_EXCLUDE.search(name):
        return "11.5"
    if _EFF_RE.search(blob) and not _EFF_EXCLUDE.search(blob) and not _EFF_EXCLUDE.search(name):
        return "11.5"
    # Supplementary / blinded TLF tables (Table S*) are study results unless safety-tagged.
    if re.search(r"(?i)\bTable\s+S\d+\b", name) and not _EFF_EXCLUDE.search(name + "\n" + blob):
        return "11.5"
    return None


def table_belongs_in_subsection(it, section: str) -> bool:
    """True when this TLF table belongs under the given §11 subsection (not merely named vaguely)."""
    home = tlf_home_subsection(it)
    if section == "11.5.1":
        section = "11.5"
    return home == section


def efficacy_tlf_routing(tlf_items, study_ctx=None) -> dict:
    """Route the study's TLF tables to §11 subsections by content. Returns
    {"11.2","11.3","11.4","11.5"} -> list[CSRItem]. Wrong-study tables are dropped first (identity
    gate). Each table lands in ONE subsection (specific families before the broad efficacy family)."""
    out = {"11.2": [], "11.3": [], "11.4": [], "11.5": [], "11.5.2.1": []}
    items = list(tlf_items or [])
    # study-identity gate (identity beats semantic similarity) — never drop the whole package
    if study_ctx is not None and getattr(study_ctx, "known", False):
        try:
            import study_gate as _sg
            gated = [it for it in items if _sg.accepted(_text(it), study_ctx)]
            if gated:
                items = gated
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section11")
    for it in items:
        home = tlf_home_subsection(it)
        if home:
            out[home].append(it)
    return out


# ----------------------------------------------------------------- §11 figures (co-route with tables)
_S11_DESIGN_FIG = re.compile(
    r"study\s+design|consort|disposition|patient\s+flow|subject\s+flow|schedule\s+of|"
    r"visit\s+timeline|schema\b", re.I)
_S11_SAFETY_FIG = re.compile(
    r"adverse\s+event|\bae\b|\bteae\b|\bsae\b|serious\s+adverse|treatment[- ]?emergent|"
    r"laborator|vital\s+sign|\becg\b|extent\s+of\s+exposure", re.I)
_S11_EFF_FIG_TYPES = {
    "EFFICACY", "KAPLAN_MEIER", "FOREST_PLOT", "TREATMENT_RESPONSE", "BIOMARKER",
    "LINE_GRAPH", "BAR_CHART", "SURVIVAL", "DEMOGRAPHIC", "PK",
}


def _figure_blob(f) -> str:
    try:
        import csr_figures as _cf
        return _cf.figure_blob(f)
    except Exception:
        return "\n".join(str(getattr(f, a, "") or "")
                         for a in ("title", "caption", "surrounding")).strip()


def _s11_figure_eligible(f) -> bool:
    if getattr(f, "user_removed", False):
        return False
    if getattr(f, "figure_class", "") == "PROTOCOL_EXPLANATORY":
        return False
    blob = _figure_blob(f)
    if _S11_DESIGN_FIG.search(blob):
        return False
    if (getattr(f, "domain", "") or "").upper() == "SAFETY":
        return False
    ft = (getattr(f, "figure_type", "") or "").upper()
    if ft == "SAFETY" or _S11_SAFETY_FIG.search(blob):
        if not re.search(r"overall\s+survival|progression|efficacy|endpoint|hazard\s+ratio|"
                         r"kaplan|forest\s+plot|response\s+rate", blob, re.I):
            return False
    return bool(blob)


def figure_belongs_in_section11(f, section: str, *, table_sections: dict | None = None) -> bool:
    """True when an efficacy-related figure genuinely belongs in one §11 subsection."""
    if not _s11_figure_eligible(f):
        return False
    sec = "11.5" if section == "11.5.1" else section
    blob = _figure_blob(f)
    ft = (getattr(f, "figure_type", "") or "").upper()
    table_sections = dict(table_sections or {})

    # An efficacy-RESULTS figure (endpoint proportions, Kaplan-Meier, forest/subgroup, survival)
    # belongs in the efficacy-results subsection — NEVER in demographics (11.2), compliance (11.3) or
    # duration (11.4), even when cross_validate loosely linked it to a table routed there. Without
    # this guard an efficacy figure (e.g. "proportion of attacks achieving efficacy endpoints") was
    # co-routed into §11.2 and §11.3 via its related_tables.
    if sec in ("11.2", "11.3", "11.4") and ft in {
            "EFFICACY", "KAPLAN_MEIER", "FOREST_PLOT", "SURVIVAL", "TREATMENT_RESPONSE"}:
        return False

    for tname in getattr(f, "related_tables", None) or []:
        tn = re.sub(r"\s+", " ", (tname or "").lower()).strip()
        for key in (tname, tn):
            routed = table_sections.get(key)
            if routed in ("11.5", "11.5.1"):
                routed = "11.5"
            if routed == sec:
                return True

    for assign in getattr(f, "section_assignments", None) or []:
        s = str(assign).strip()
        if s == section or (section == "11.5.1" and s == "11.5"):
            return True

    if sec == "11.2":
        return ft == "DEMOGRAPHIC" or _DEMO_RE.search(blob) or _DEMO_CONTENT_RE.search(blob)
    if sec == "11.3":
        return bool(_COMPL_RE.search(blob))
    if sec == "11.4":
        return bool(_DURATION_RE.search(blob))
    if sec == "11.5.2.1":
        return bool(_MISSING_RE.search(blob))
    if sec == "11.5":
        if _S11_SAFETY_FIG.search(blob) and not _EFF_RE.search(blob):
            return False
        return ft in _S11_EFF_FIG_TYPES or (
            _EFF_RE.search(blob) and not _EFF_EXCLUDE.search(blob))
    return False


def efficacy_figure_routing(
    figures,
    tlf_items=None,
    *,
    table_sections: dict | None = None,
) -> dict[str, list]:
    """Route TLF efficacy figures to §11 subsections (one home each, related-table aware)."""
    routes = {k: [] for k in ("11.2", "11.3", "11.4", "11.5", "11.5.1", "11.5.2.1")}
    table_sections = dict(table_sections or {})
    seen: dict[str, set] = {k: set() for k in routes}

    def _place(f, sec: str) -> bool:
        if sec == "11.5":
            sec = "11.5.1"
        if sec not in routes:
            return False
        if not figure_belongs_in_section11(f, sec, table_sections=table_sections):
            return False
        fid = id(f)
        if fid in seen[sec]:
            return False
        routes[sec].append(f)
        seen[sec].add(fid)
        return True

    for f in figures or []:
        if not _s11_figure_eligible(f):
            continue
        blob = _figure_blob(f)
        anchored = False
        for tname in getattr(f, "related_tables", None) or []:
            tn = re.sub(r"\s+", " ", (tname or "").lower()).strip()
            sec = table_sections.get(tname) or table_sections.get(tn)
            if sec and _place(f, sec):
                anchored = True
        for assign in getattr(f, "section_assignments", None) or []:
            s = str(assign).strip()
            if re.match(r"11(?:\.\d+)*$", s) and _place(f, s):
                anchored = True
        if anchored:
            continue
        ft = (getattr(f, "figure_type", "") or "").upper()
        home = None
        if ft == "DEMOGRAPHIC" or _DEMO_RE.search(blob):
            home = "11.2"
        elif _COMPL_RE.search(blob):
            home = "11.3"
        elif _DURATION_RE.search(blob):
            home = "11.4"
        elif _MISSING_RE.search(blob):
            home = "11.5.2.1"
        elif ft in _S11_EFF_FIG_TYPES or (
                _EFF_RE.search(blob) and not _EFF_EXCLUDE.search(blob)):
            home = "11.5.1"
        if home:
            _place(f, home)
    routes["11.5"] = list(routes["11.5.1"])
    return routes


def audit_section11_placement(
    tlf_items,
    figures=None,
    *,
    study_ctx=None,
    s11_protocol: dict | None = None,
) -> dict:
    """Validate §11 table/figure routing before export (issues → csr_validation warnings)."""
    figures = list(figures or [])
    route = efficacy_tlf_routing(tlf_items, study_ctx=study_ctx)
    issues: list[dict] = []
    table_validated = 0

    def _tkey(it):
        return getattr(it, "key", None) or getattr(it, "name", None) or id(it)

    homes: dict = {}
    for sec, items in route.items():
        for it in items or []:
            homes[_tkey(it)] = sec
            nm = re.sub(r"\s+", " ", (getattr(it, "name", "") or "").lower()).strip()
            if nm:
                homes[nm] = sec

    for sec, items in route.items():
        for it in items or []:
            if table_belongs_in_subsection(it, sec):
                table_validated += 1
            else:
                issues.append({
                    "kind": "TABLE_MISROUTED",
                    "subsection": sec,
                    "name": getattr(it, "name", ""),
                    "expected": tlf_home_subsection(it),
                })

    fig_route = efficacy_figure_routing(figures, tlf_items, table_sections=homes)
    fig_validated = 0
    for sec, figs in fig_route.items():
        if sec == "11.5":
            continue
        for f in figs or []:
            if figure_belongs_in_section11(f, sec, table_sections=homes):
                fig_validated += 1
            else:
                issues.append({
                    "kind": "FIGURE_MISROUTED",
                    "subsection": sec,
                    "title": getattr(f, "title", ""),
                })

    proto = s11_protocol or {}
    content_checks = {
        "11.1_protocol_blocks": len(proto.get("11.1") or []),
        "11.4_protocol_blocks": len(proto.get("11.4") or []),
    }
    eff_n = len(route.get("11.5") or [])
    status = "OK"
    if not eff_n and not fig_route.get("11.5.1") and not route.get("11.2"):
        status = "NO_EFFICACY_ARTIFACTS"
    elif issues:
        status = "ISSUES"

    return {
        "status": status,
        "issues": issues,
        "tables_by_subsection": {
            k: [getattr(it, "name", "") for it in (route.get(k) or [])]
            for k in route
        },
        "figures_by_subsection": {
            k: [getattr(f, "title", "") for f in (fig_route.get(k) or [])]
            for k in fig_route if k != "11.5"
        },
        "efficacy_tables_validated": table_validated,
        "efficacy_figures_validated": fig_validated,
        "tables_found": sum(len(v) for v in route.values()),
        "figures_routed": sum(len(fig_route.get(k) or []) for k in ("11.2", "11.3", "11.4", "11.5.1", "11.5.2.1")),
        "content_checks": content_checks,
    }


# ----------------------------------------------------------------- protocol narrative
_DATASETS_SPEC = SubsectionSpec(
    key="datasets", csr_number="11.1", csr_title="Data Sets Analysed",
    semantic_topic="ANALYSIS_POPULATIONS",
    direct=[
        re.compile(r"^analysis\s+(sets?|populations?)$", re.I),
        re.compile(r"^data\s+sets?\s+analy[sz]ed$", re.I),
        re.compile(r"^(study\s+)?populations?\s+(analy[sz]ed|for\s+analysis)$", re.I),
        re.compile(r"^(full\s+analysis|per[- ]protocol|intention[- ]to[- ]treat|safety|efficacy[- ]"
                   r"evaluable|modified\s+intention[- ]to[- ]treat)\s+(set|population)$", re.I),
    ],
    related=[
        re.compile(r"^(definition|derivation)\s+of\s+(analysis\s+)?(sets?|populations?)$", re.I),
        re.compile(r"^analysis\s+populations?$", re.I),
    ],
)
_DURATION_SPEC = SubsectionSpec(
    key="duration", csr_number="11.4", csr_title="Study Duration",
    semantic_topic="STUDY_DURATION",
    direct=[
        re.compile(r"^study\s+duration$", re.I),
        re.compile(r"^duration\s+of\s+(the\s+)?(study|treatment|participation|follow[- ]?up)$", re.I),
        re.compile(r"^(study|treatment|observation|follow[- ]?up)\s+period$", re.I),
        re.compile(r"^length\s+of\s+(the\s+)?study$", re.I),
    ],
    related=[re.compile(r"^extent\s+of\s+follow[- ]?up$", re.I)],
)

_EFF_CONCL_NOT_STATED = (
    "The efficacy conclusion is drawn from the validated efficacy analyses presented in "
    "Section 11.5 (primary endpoint, key secondary endpoints, supportive and sensitivity "
    "analyses), interpreted in the context of the study's crossover design. Based on the source "
    "documents provided for this report, the complete validated efficacy outputs required to "
    "finalise this conclusion are pending; the efficacy conclusion is therefore to be finalised by "
    "the sponsor's medical and statistical reviewers against those validated results."
)


_UNIT = r"(?:days?|weeks?|months?|years?)"
_DUR_FIELDS = [
    ("Total study duration per subject", r"duration\s+of\s+study\s*[:\-]?\s*([0-9][^\n•]{0,30}?" + _UNIT + r")"),
    ("Screening", r"\bscreening\s*[:\-]?\s*([0-9][^\n•]{0,20}?" + _UNIT + r")"),
    ("Treatment", r"\btreatment\s*[:\-]?\s*([0-9][^\n•]{0,20}?" + _UNIT + r")"),
    ("Follow-up", r"follow[- ]?up\s*[:\-]?\s*([0-9][^\n•]{0,20}?" + _UNIT + r")"),
    ("Recruiting period", r"recruiting\s+period\s*[:\-]?\s*([0-9][^\n•]{0,20}?" + _UNIT + r")"),
    ("First patient first visit (FPFV)", r"(?:start\s+date|fpfv)[^:\n]*[:\-]?\s*([A-Z][a-z]+\s+\d{4}|\d[^\n•]{2,30})"),
    ("Planned last patient last visit (LPLV)", r"(?:planned\s+end\s+date|lplv)[^:\n]*[:\-]?\s*([A-Z][a-z]+\s+\d{4}|\d[^\n•]{2,30})"),
]


def _duration_fallback(result) -> list:
    """§11.4 Study Duration fallback: many protocols state the study timeline only in the synopsis
    (not under a 'Study Duration' heading), so the heading matcher finds nothing. Scan the protocol
    text for the planned timeline fields (study duration, screening/treatment/follow-up, recruiting
    period, FPFV/LPLV) and build a short PLANNED-duration narrative. Returns [] if none are found;
    no counts are invented -- only values written in the protocol are reported."""
    try:
        import fitz
        raw = getattr(result, "pdf_bytes", None)
        if not raw:
            return []
        doc = fitz.open(stream=raw, filetype="pdf")
        # scan the whole document, not just the first 40 pages: in a combined file a publication
        # supplement can be bound ahead of the protocol, pushing the synopsis / "Study Duration"
        # section past page 40.
        text = "\n".join((doc[i].get_text("text") or "") for i in range(doc.page_count))
        doc.close()
    except Exception:
        return []
    # (a) a narrative "Study Duration" section: lift the sentence(s) that state the planned per-
    #     participant / overall study duration (they carry a time unit). Preferred over the field list
    #     because many protocols phrase duration as prose ("average duration ... approximately 42
    #     weeks"), not as "Screening: x weeks" fields.
    _narr = re.compile(
        r"(?is)((?:the\s+)?(?:duration\s+of\s+(?:an?\s+)?(?:individual'?s?\s+)?participation|"
        r"total\s+study\s+duration|the\s+(?:average|estimated|expected|planned|overall)\s+"
        r"(?:study\s+)?duration|each\s+participant\s+will\s+(?:be\s+in|participate))"
        r"[^.]*?\b(?:days?|weeks?|months?|years?)\b[^.]*\.(?:\s+[A-Z][^.]*?\b"
        r"(?:days?|weeks?|months?|years?)\b[^.]*\.)?)")
    mnar = _narr.search(text)
    if mnar:
        narr = re.sub(r"\s+", " ", mnar.group(1)).strip()
        narr = narr[:1].upper() + narr[1:]           # the lifted sentence may start mid-line lowercase
        if 25 <= len(narr) <= 700:
            lead = "As planned in the protocol, the study duration was as follows."
            return [EvidenceBlock(
                match_type="PROTOCOL_PLANNED", source_document="Protocol", source_section="",
                source_heading="Study Duration (protocol)", semantic_topic="STUDY_DURATION",
                markdown=lead + "\n\n" + narr, content_type="PARAGRAPH")]
    _STOP = re.compile(
        r"(?i)\b(?:trial\s+duration|recruiting\s+period|screening|treatment|follow[- ]?up|"
        r"start\s+date|planned\s+end|duration\s+of\s+study|fpfv|lplv|time\s+schedule|"
        r"schedule\s+of|per\s+subject|visit)\b")
    found = []
    for label, pat in _DUR_FIELDS:
        m = re.search(pat, text, re.I)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip()
            val = _STOP.split(val)[0].strip(" .;:-")     # cut at the next field label if fields ran together
            if val and len(val) >= 2 and val.lower() not in ("not", "na", "n/a"):
                found.append((label, val))
    if not found:
        return []
    lead = ("As planned in the protocol, the study timeline was as follows. The actual study "
            "duration is determined from the study results.")
    # one bullet PER BLOCK (blank-line separated) so each renders as its own list item; a leading
    # "Label:" is bolded by the renderer -- no markdown "**", whose opening marker the bullet-strip
    # would otherwise eat.
    bullets = "\n\n".join(f"- {lab}: {val}" for lab, val in found)
    return [EvidenceBlock(
        match_type="PROTOCOL_PLANNED", source_document="Protocol", source_section="",
        source_heading="Study timeline (synopsis)", semantic_topic="STUDY_DURATION",
        markdown=lead + "\n\n" + bullets, content_type="PARAGRAPH")]


def _gate(blocks, study_ctx):
    if study_ctx is None or not getattr(study_ctx, "known", False):
        return list(blocks or [])
    try:
        import study_gate as _sg
    except Exception:
        return list(blocks or [])
    out = []
    for b in (blocks or []):
        txt = (getattr(b, "source_heading", "") or "") + "\n" + (getattr(b, "markdown", "") or "")
        if _sg.accepted(txt, study_ctx):
            out.append(b)
    return out


def build_section11(result, study_ctx=None) -> dict:
    """{'11.1': [EvidenceBlock], '11.4': [EvidenceBlock], '11.5.6': [EvidenceBlock]} — the PROTOCOL
    narrative for §11 (data sets analysed, study duration) + an explicit efficacy-conclusions
    NOT_STATED note. Wrong-study blocks are gated out."""
    out = {"11.1": [], "11.4": [], "11.5.6": []}
    try:
        import csr_builder as B
        if not B._has_text_layer(result):
            return out
    except Exception:
        return out
    try:
        out["11.1"] = _gate(build_evidence(result, _DATASETS_SPEC, claimed=set()), study_ctx)
    except Exception:
        out["11.1"] = []
    try:
        out["11.4"] = _gate(build_evidence(result, _DURATION_SPEC, claimed=set()), study_ctx)
    except Exception:
        out["11.4"] = []
    if not out["11.4"]:                       # no "Study Duration" heading -> scan synopsis timeline
        try:
            out["11.4"] = _gate(_duration_fallback(result), study_ctx)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_section11")
    out["11.5.6"] = [EvidenceBlock(
        match_type="NOT_STATED", source_document="Protocol", source_section="",
        source_heading="Efficacy Conclusions", semantic_topic="EFFICACY_CONCLUSIONS",
        markdown=_EFF_CONCL_NOT_STATED, content_type="PARAGRAPH")]
    return out
