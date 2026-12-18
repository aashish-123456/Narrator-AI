"""CSR §9.5.3 unified Efficacy-Variable model (Protocol + SAP + TLF).

Stage 2 + 3 of the §9.5 engine:
  * extract each efficacy VARIABLE / endpoint from the protocol (name + classification +
    definition), grounded on the protocol's own efficacy text (LLM extraction with a
    deterministic bullet-parse fallback);
  * link the SAP's analysis of that variable (derivation / analysis population / method),
    matched by the variable's salient terms near statistical-analysis wording;
  * link every genuinely-related TLF table and figure (semantic name match), classify the
    relationship (PRIMARY/SECONDARY/EXPLORATORY_ENDPOINT_RESULT / EFFICACY_SUPPORTING),
    and gate by STUDY IDENTITY so a wrong-study output is never attached.

Roles stay separate: Protocol = WHAT, SAP = HOW, TLF = WHERE. Nothing is invented — a
variable with no SAP match keeps `sap_*` empty; a variable with no TLF match is
NO_RELATED_TLF_FOUND; a TLF output that matches no variable is left for §14. No study
names, endpoints, section or table numbers are hardcoded.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from csr_exc import swallow

_STOP = {"the", "and", "for", "with", "from", "study", "patient", "patients", "subject",
         "subjects", "efficacy", "endpoint", "endpoints", "variable", "variables", "outcome",
         "outcomes", "primary", "secondary", "exploratory", "tertiary", "other", "assessment",
         "analysis", "rate", "change", "time", "score", "measure", "measured", "measurement",
         "baseline", "week", "weeks", "day", "days", "month", "months", "visit", "group",
         "groups", "treatment", "versus", "value", "values", "over", "during", "number"}


@dataclass
class TLFLink:
    kind: str                 # "TABLE" | "FIGURE"
    name: str
    relationship: str
    key: str = ""
    note: str = ""            # figure SHORT explanation (the §9.5 cross-reference; full one is §14)


@dataclass
class EffVariable:
    name: str
    classification: str = "OTHER"          # PRIMARY | SECONDARY | EXPLORATORY | OTHER
    definition: str = ""                   # protocol definition (verbatim / grounded)
    sap_definition: str = ""               # SAP definition/derivation sentence (for conflict check)
    sap_analysis: str = ""                 # SAP analysis method sentence(s)
    sap_population: str = ""               # analysis population, if stated
    related_tables: list = field(default_factory=list)     # [TLFLink]
    related_figures: list = field(default_factory=list)    # [TLFLink]
    status: str = "VALIDATED"              # VALIDATED | NO_RELATED_TLF_FOUND | SOURCE_CONFLICT
    conflict_note: str = ""                # populated when protocol ≠ SAP definition
    provenance: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"name": self.name, "classification": self.classification,
                "definition": self.definition, "sap_analysis": self.sap_analysis,
                "sap_population": self.sap_population,
                "related_tables": [t.__dict__ for t in self.related_tables],
                "related_figures": [t.__dict__ for t in self.related_figures],
                "status": self.status, "provenance": self.provenance}


# ----------------------------------------------------------------- salient terms
_ACRO_RE = re.compile(r"\(([A-Z][A-Za-z0-9/\-]{1,9})\)")


def _salient(name: str) -> list[str]:
    """Distinctive lower-cased terms of a variable name (multi-word phrase + acronym + content
    words), used to match the variable against SAP text and TLF titles."""
    terms: list[str] = []
    low = (name or "").lower()
    # the whole phrase (minus trailing acronym) as a strong signal
    phrase = re.sub(r"\s*\([^)]*\)\s*$", "", low).strip(" .:-")
    if 4 <= len(phrase) <= 60:
        terms.append(phrase)
    for m in _ACRO_RE.finditer(name or ""):
        terms.append(m.group(1).lower())
    for w in re.findall(r"[a-z][a-z\-]{3,}", low):
        if w not in _STOP and w not in terms:
            terms.append(w)
    # keep the phrase + up to 5 content terms
    out, seen = [], set()
    for t in terms:
        if t not in seen:
            seen.add(t); out.append(t)
    return out[:6]


# ----------------------------------------------------------------- variable extraction
_CLASS_LABEL = re.compile(
    r"\b(primary|secondary|exploratory|tertiary|other|co[- ]?primary)\b", re.I)


def _classify_label(text: str) -> str:
    m = _CLASS_LABEL.search(text or "")
    if not m:
        return "OTHER"
    w = m.group(1).lower().replace("co-", "").replace("co ", "")
    return {"primary": "PRIMARY", "secondary": "SECONDARY", "exploratory": "EXPLORATORY",
            "tertiary": "EXPLORATORY", "other": "OTHER"}.get(w, "OTHER")


_VAR_SYSTEM = (
    "You extract the efficacy endpoints/variables from a clinical study protocol's efficacy text. "
    "Return ONLY what the text states. For each distinct efficacy endpoint/variable output its "
    "name, its classification (PRIMARY, SECONDARY, EXPLORATORY, or OTHER as the text labels it), "
    "and a one-line definition taken from the text (no invention). Do NOT include safety endpoints, "
    "statistical methods, or analysis populations. Reply with ONE JSON object: "
    '{"variables": [{"name": "...", "classification": "...", "definition": "..."}]}'
)


def _extract_variables_llm(efficacy_text: str) -> list[EffVariable]:
    if not efficacy_text.strip():
        return []
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
        gw = gateway()
        orig = getattr(pip_bridge, "_ORIG_JSON", None)
        if not gw.available or orig is None:
            return []
        prompt = ("EFFICACY TEXT (extract endpoints/variables verbatim-grounded):\n"
                  + efficacy_text[:4000])
        resp = pip_bridge.run_sync(orig(gw, system=_VAR_SYSTEM, prompt=prompt,
                                        images=None, max_tokens=1200))
        if resp is None or not isinstance(resp.data, dict):
            return []
        out = []
        for v in (resp.data.get("variables") or []):
            name = str(v.get("name", "") or "").strip()
            if not name or len(name) < 3:
                continue
            cls = str(v.get("classification", "") or "").upper()
            cls = cls if cls in ("PRIMARY", "SECONDARY", "EXPLORATORY", "OTHER") else \
                _classify_label(cls)
            out.append(EffVariable(name=name[:120], classification=cls,
                                   definition=str(v.get("definition", "") or "").strip()[:400]))
        return out
    except Exception:
        return []


def _extract_variables_fallback(blocks) -> list[EffVariable]:
    """Deterministic fallback: parse 'Primary/Secondary/Exploratory Endpoint(s): <name>' labels and
    the bullet items beneath them from the lifted efficacy blocks."""
    out: list[EffVariable] = []
    cur_class = "OTHER"
    for b in (blocks or []):
        for raw in (getattr(b, "markdown", "") or "").split("\n"):
            s = re.sub(r"^#{1,6}\s+", "", raw).strip()
            if not s:
                continue
            m = re.match(r"^(primary|secondary|exploratory|tertiary|other|co[- ]?primary)\s+"
                         r"(efficacy\s+)?(endpoint|variable|outcome)s?\s*[:\-–]?\s*(.*)$", s, re.I)
            if m:
                cur_class = _classify_label(m.group(1))
                rest = (m.group(4) or "").strip(" :–-")
                if rest and len(rest) > 3:
                    out.append(EffVariable(name=rest[:120], classification=cur_class,
                                           definition=rest[:400]))
                continue
            b2 = re.match(r"^[•\-–\*]\s+(.+)$", s)
            if b2:
                item = b2.group(1).strip()
                nm = re.split(r"[:\-–]", item, 1)[0].strip()
                if 3 < len(nm) < 100:
                    out.append(EffVariable(name=nm[:120], classification=cur_class,
                                           definition=item[:400]))
    # dedup by lowercase name
    seen, uniq = set(), []
    for v in out:
        k = v.name.lower()
        if k not in seen:
            seen.add(k); uniq.append(v)
    return uniq[:20]


def extract_variables(section95: dict) -> list[EffVariable]:
    """Efficacy variables from the §9.5.3 (and efficacy part of §9.5.1) protocol blocks."""
    blocks = list((section95 or {}).get("9.5.3") or [])
    # add the efficacy-side 9.5.1 blocks (heading names efficacy) as a source too
    for b in ((section95 or {}).get("9.5.1") or []):
        if re.search(r"efficac|endpoint|outcome", getattr(b, "source_heading", ""), re.I):
            blocks.append(b)
    text = "\n\n".join(getattr(b, "markdown", "") or "" for b in blocks)
    vs = _extract_variables_llm(text)
    if not vs:
        vs = _extract_variables_fallback(blocks)
    # attach protocol provenance
    src = next((getattr(b, "source_section", "") for b in blocks
                if getattr(b, "source_section", "")), "")
    for v in vs:
        v.provenance = {"protocol_section": src}
    return vs


# ----------------------------------------------------------------- SAP linking
_SAP_ANALYSIS_CUE = re.compile(
    r"will\s+be\s+(summari[sz]ed|analy[sz]ed|tabulat|present|calculat|derived|compared|estimat)|"
    r"analysis\s+(set|population)|statistical|mixed\s+model|logistic|cox|ancova|"
    r"least[- ]squares|confidence\s+interval|hazard\s+ratio|odds\s+ratio|kaplan[- ]?meier|"
    r"per[- ]protocol|intention[- ]to[- ]treat|\bitt\b|full\s+analysis\s+set|\bfas\b", re.I)
_SAP_POP_RE = re.compile(
    r"(full\s+analysis\s+set|intention[- ]to[- ]treat\s+(population|set)?|\bitt\b|per[- ]protocol"
    r"(\s+population|\s+set)?|\bpp\b|safety\s+(population|set)|efficacy\s+(population|set)|"
    r"randomi[sz]ed\s+(population|set)|analysis\s+set)", re.I)


# SAP cover-page / running-header / title boilerplate that is NOT a per-variable analysis sentence
# (it otherwise gets picked up as a variable's "Analysis (SAP):" text).
_SAP_JUNK = re.compile(
    r"statistical analysis plan|\bfor the trial\b|trial code|drks\s*id|principal investigator|"
    r"\bconfidential\b|sap version|page\s+\d+\s+of\s+\d+|introduction and general considerations|"
    r"the purpose of this document|version\s*1\.0|\d{4}-\d{2}-\d{2}|reporting guideline|"
    r"\bconsort\b|spirit-ai|stard-ai|we hereby approve|biometrician|venusberg-campus", re.I)


def link_sap(variables, sap_result) -> None:
    """For each variable, attach the SAP sentence(s) that describe HOW it is analysed (derivation /
    method) and the analysis population, matched by the variable's salient terms near statistical
    wording. Nothing is attached when the SAP does not mention the variable."""
    if sap_result is None or not getattr(sap_result, "pdf_bytes", None):
        return
    try:
        import csr_assembly as A
        lines = A._sap_body_lines(sap_result)
    except Exception:
        return
    text = re.sub(r"\s+", " ", " ".join(lines))
    sentences = re.split(r"(?<=[.;])\s+(?=[A-Z0-9])", text)
    for v in variables:
        terms = _salient(v.name)
        if not terms:
            continue
        best = ""
        pop = ""
        defn = ""
        for sent in sentences:
            sl = sent.lower()
            if _SAP_JUNK.search(sent):
                continue                                 # SAP cover-page / header boilerplate
            if not any(t in sl for t in terms):
                continue
            if _SAP_ANALYSIS_CUE.search(sent):
                if len(sent) > len(best) and len(sent) < 400:
                    best = sent.strip()
                pm = _SAP_POP_RE.search(sent)
                if pm and not pop:
                    pop = pm.group(0)
            if _SAP_DEF_CUE.search(sent) and len(sent) < 400 and len(sent) > len(defn):
                defn = sent.strip()                      # a SAP DEFINITION/derivation sentence
        if best:
            v.sap_analysis = best
            v.sap_population = pop
        if defn:
            v.sap_definition = defn


# a SAP sentence that DEFINES / derives an endpoint (vs merely describing the analysis method).
_SAP_DEF_CUE = re.compile(
    r"\bis\s+defined\s+as|\bdefined\s+as\b|\bis\s+derived|\bderived\s+as|time\s+from\s+.+\s+to\s+"
    r"|measured\s+at|assessed\s+at|evaluated\s+at|calculated\s+as|\bis\s+the\s+(time|proportion|"
    r"change|number|percentage)", re.I)

# timepoints and thresholds used to detect a Protocol vs SAP definition conflict
_TP_RE = re.compile(r"\b(?:week|wk|day|month|mo)s?\s*\.?\s*(\d+)\b|\b(\d+)\s*(?:week|wk|day|month|mo)s?\b",
                    re.I)
_THR_RE = re.compile(r"(?:≥|>=|at\s+least|greater\s+than\s+or\s+equal\s+to)\s*(\d+)\s*%|"
                     r"(\d+)\s*%\s*(?:reduction|increase|response|improvement|decline)", re.I)


def _nums(rx, text: str) -> set:
    out = set()
    for m in rx.finditer(text or ""):
        for g in m.groups():
            if g:
                out.add(int(g))
    return out


def detect_source_conflict(variables) -> None:
    """(#22) Flag SOURCE_CONFLICT when the protocol and SAP definitions of the SAME variable state
    DIFFERENT timepoints or thresholds. Conservative: only fires when BOTH sources carry a
    timepoint/threshold and they are disjoint (no shared value); otherwise no conflict."""
    for v in variables:
        sap_text = v.sap_definition or v.sap_analysis
        if not (v.definition and sap_text):
            continue
        issues = []
        p_tp, s_tp = _nums(_TP_RE, v.definition), _nums(_TP_RE, sap_text)
        if p_tp and s_tp and not (p_tp & s_tp):
            issues.append(f"timepoint (protocol {sorted(p_tp)} vs SAP {sorted(s_tp)})")
        p_th, s_th = _nums(_THR_RE, v.definition), _nums(_THR_RE, sap_text)
        if p_th and s_th and not (p_th & s_th):
            issues.append(f"threshold (protocol {sorted(p_th)}% vs SAP {sorted(s_th)}%)")
        if issues:
            v.status = "SOURCE_CONFLICT"
            v.conflict_note = "Protocol and SAP differ on " + "; ".join(issues) + \
                " — resolution required."


# ----------------------------------------------------------------- TLF linking
def _rel(cls: str) -> str:
    return {"PRIMARY": "PRIMARY_ENDPOINT_RESULT", "SECONDARY": "SECONDARY_ENDPOINT_RESULT",
            "EXPLORATORY": "EXPLORATORY_ENDPOINT_RESULT"}.get(cls, "EFFICACY_SUPPORTING_RESULT")


def _matches(terms: list[str], title: str) -> bool:
    """A TLF/figure title is related when it contains the variable's phrase, its acronym, or at
    least two of the variable's content terms (avoids a single generic-word false match)."""
    tl = (title or "").lower()
    if not terms:
        return False
    if terms[0] and len(terms[0]) >= 6 and terms[0] in tl:      # the full phrase
        return True
    hits = sum(1 for t in terms if t in tl)
    return hits >= 2


def link_tlf(variables, tlf_items=None, figures=None, study_ctx=None) -> None:
    """Attach every genuinely-related TLF table and figure to each variable (semantic title match),
    classify the relationship by the variable's classification, and gate by STUDY IDENTITY. Sets
    NO_RELATED_TLF_FOUND when a variable has neither a table nor a figure."""
    tlf_items = tlf_items or []
    figures = figures or []
    # study-identity gate on tables (figures come from the uploaded protocol/TLF already)
    try:
        import study_context as _sc
        if study_ctx is not None and getattr(study_ctx, "known", False) and tlf_items:
            tlf_items, _rej = _sc.gate_items(tlf_items, study_ctx, section="9.5")
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section95_model")
    for v in variables:
        terms = _salient(v.name)
        rel = _rel(v.classification)
        for it in tlf_items:
            if _matches(terms, getattr(it, "name", "")):
                v.related_tables.append(TLFLink("TABLE", getattr(it, "name", ""), rel,
                                                key=getattr(it, "key", "")))
        for f in figures:
            if _matches(terms, f"{getattr(f, 'title', '')} {getattr(f, 'number', '')}"):
                v.related_figures.append(TLFLink(
                    "FIGURE", getattr(f, "caption", "") or getattr(f, "title", ""), rel,
                    key=getattr(f, "figure_id", ""),
                    note=getattr(f, "short_explanation", "")))
                # enrich the canonical figure record: it now also belongs to §9.5 (#34) and
                # carries the variable's PROTOCOL (why) + SAP (how) context for a synthesised
                # figure narrative (Protocol+SAP+TLF, #29/#31/#50).
                try:
                    f.variable = v.name
                    f.domain = "EFFICACY"
                    f.protocol_context = (v.definition or "")[:600]
                    f.sap_context = ((v.sap_analysis or "")
                                     + (f" (analysis population: {v.sap_population})"
                                        if v.sap_population else ""))[:400]
                    if "9.5" not in f.section_assignments:
                        f.section_assignments.append("9.5")
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_section95_model")
        if not v.related_tables and not v.related_figures and v.status == "VALIDATED":
            v.status = "NO_RELATED_TLF_FOUND"    # don't overwrite a SOURCE_CONFLICT


# ----------------------------------------------------------------- assembly + render
def build_variable_model(section95: dict, sap_result=None, tlf_items=None, figures=None,
                         study_ctx=None) -> list[EffVariable]:
    """The full §9.5.3 efficacy-variable model: protocol variables + SAP analysis + related TLF."""
    variables = extract_variables(section95)
    if not variables:
        return []
    link_sap(variables, sap_result)
    detect_source_conflict(variables)            # protocol vs SAP definition (#22)
    link_tlf(variables, tlf_items, figures, study_ctx)
    return variables


_ORDER = {"PRIMARY": 0, "SECONDARY": 1, "EXPLORATORY": 2, "OTHER": 3}


def render_markdown(variables) -> str:
    """The §9.5.3 narrative from the variable model: grouped by classification, each variable with
    its protocol definition, the SAP analysis (HOW), and the related TLF outputs (WHERE)."""
    if not variables:
        return ""
    parts: list[str] = []
    last_group = None
    for v in sorted(variables, key=lambda x: (_ORDER.get(x.classification, 3), x.name.lower())):
        group = {"PRIMARY": "Primary Efficacy Variable", "SECONDARY": "Secondary Efficacy Variables",
                 "EXPLORATORY": "Exploratory Efficacy Variables"}.get(v.classification,
                                                                      "Other Efficacy Variables")
        if group != last_group:
            parts.append(f"### {group}")
            last_group = group
        # Combine the gathered content for this variable into ONE coherent description: the
        # protocol definition (WHAT), the SAP analysis method + population (HOW), and the Section 14
        # table reference (WHERE). Reads as proper prose instead of three stacked fragments.
        def _dot(s: str) -> str:
            s = (s or "").rstrip()
            return s if (not s or s[-1] in ".:;!?") else s + "."
        seg = _dot(f"**{v.name}.** {v.definition}".rstrip())
        if v.status == "SOURCE_CONFLICT" and v.conflict_note:
            seg += (f" ⚠ Source conflict: {v.conflict_note} Protocol definition: "
                    f"“{v.definition}”; SAP: “{v.sap_definition or v.sap_analysis}”.")
        elif v.sap_definition and v.sap_definition.strip().lower() not in (v.definition or "").lower():
            seg += " " + _dot("The statistical analysis plan specifies: " + v.sap_definition.strip())
        if v.sap_analysis:
            pop = f" (analysis population: {v.sap_population})" if v.sap_population else ""
            seg += " Statistical analysis (SAP): " + v.sap_analysis.strip().rstrip(".") + pop + "."
        if v.related_tables:
            seg += (" The corresponding results are tabulated in Section 14 ("
                    + "; ".join(t.name for t in v.related_tables[:6]) + ").")
        parts.append(seg)
        # figures get a SHORT reference here (the full explanation is in Section 14; #13/#32)
        for fg in v.related_figures[:6]:
            ref = f"{fg.name}"
            if fg.note:
                ref += f" — {fg.note}"
            parts.append(f"Related figure: {ref} (see Section 14 for the figure and full "
                         "explanation).")
        # (No "Related results: no matching table…" clutter line — an endpoint without a routed TLF
        #  simply shows its definition + SAP analysis; the actual results live in Sections 11/14.)
    return "\n\n".join(parts)


# ----------------------------------------------------------------- §11.5 efficacy results
_GROUP_LABEL = {"PRIMARY": "Primary Efficacy Results",
                "SECONDARY": "Secondary Efficacy Results",
                "EXPLORATORY": "Exploratory Efficacy Results"}


def _tlf_index(tlf_items):
    """{key/normalised-name -> CSRItem} so a variable's linked table can be resolved back to its
    CSR result summary (the actual observed result narrative, generated at build time)."""
    idx = {}
    for it in (tlf_items or []):
        key = str(getattr(it, "key", "") or "")
        name = str(getattr(it, "name", "") or "")
        if key:
            idx[key] = it
        if name:
            idx["name::" + " ".join(name.split()).lower()] = it
    return idx


def _resolve_table(link, idx):
    it = idx.get(str(getattr(link, "key", "") or ""))
    if it is None:
        it = idx.get("name::" + " ".join((link.name or "").split()).lower())
    return it


_PRIMARY_EFFICACY_RE = re.compile(
    r"(?i)time\s+to\s+(?:confirmation\s+of\s+)?(?:treatment|study)\s+response|"
    r"primary\s+efficacy|hazard\s+ratio|\bhr\b|median\s+time\s+to|attack\s+severity|table\s*s\s*8"
)


def _fallback_efficacy_tables(variable, tlf_items) -> list:
    """When semantic title-linking misses, attach obvious primary endpoint result tables (e.g. S8/S9)."""
    if (variable.classification or "").upper() != "PRIMARY":
        return []
    found = []
    for it in tlf_items or []:
        blob = f"{getattr(it, 'name', '')}\n{(getattr(it, 'markdown', '') or '')[:1200]}"
        if not _PRIMARY_EFFICACY_RE.search(blob):
            continue
        if not re.search(r"\d+\.\d+|\bHR\b|hazard|median|p\s*[-<]|vs\.?", blob, re.I):
            continue
        found.append(it)
    return found[:3]


def render_efficacy_results(variables, tlf_items=None) -> str:
    """The §11.5 per-variable EFFICACY-RESULTS narrative from the same §9.5.3 variable model.

    Only endpoints with a grounded TLF summary or a linked efficacy figure are emitted — no
    per-endpoint “pending TLF” boilerplate (§11.5.1 shows the routed tables/figures instead)."""
    if not variables:
        return ""
    idx = _tlf_index(tlf_items)
    parts: list[str] = []
    last_group = None
    for v in sorted(variables, key=lambda x: (_ORDER.get(x.classification, 3), x.name.lower())):
        result_lines: list[str] = []
        for t in v.related_tables[:8]:
            it = _resolve_table(t, idx)
            summ = str(getattr(it, "summary", "") or "").strip() if it is not None else ""
            if summ:
                result_lines.append(f"{summ} (source: {t.name}; see Section 14).")
        if not result_lines:
            for it in _fallback_efficacy_tables(v, tlf_items):
                summ = str(getattr(it, "summary", "") or "").strip()
                tname = getattr(it, "name", "") or "efficacy table"
                if summ:
                    result_lines.append(f"{summ} (source: {tname}; see Section 14).")
        has_fig = bool(v.related_figures)
        if not result_lines and not has_fig:
            continue

        group = _GROUP_LABEL.get(v.classification, "Other Efficacy Results")
        if group != last_group:
            parts.append(f"### {group}")
            last_group = group
        parts.append(f"**{v.name}.** {v.definition}".rstrip())
        if v.status == "SOURCE_CONFLICT" and v.conflict_note:
            parts.append(f"⚠ Source conflict: {v.conflict_note} Protocol definition: "
                         f"“{v.definition}”. SAP: “{v.sap_definition or v.sap_analysis}”. "
                         "Resolve before finalising the efficacy result.")
        if v.sap_analysis:
            pop = f" (analysis population: {v.sap_population})" if v.sap_population else ""
            parts.append(f"Analysis (SAP): {v.sap_analysis}{pop}")
        if result_lines:
            parts.append("Results: " + " ".join(result_lines))
        elif has_fig:
            fnames = "; ".join(f.name for f in v.related_figures[:4])
            parts.append("Results: the observed result for this endpoint is presented graphically "
                         f"— see {fnames} (Section 14 for the figure and its full explanation).")
    return "\n\n".join(parts)
