"""Document Identity Engine for the Narrator intake.

Classifies an uploaded clinical document as exactly one of **Protocol**, **SAP** (Statistical
Analysis Plan) or **TLF** (Tables/Listings/Figures) from its CONTENT -- never from a keyword
or the filename alone. It answers "what is this document primarily intended to accomplish?":

  * PROTOCOL = how the study is CONDUCTED   (design, population, eligibility, procedures, safety)
  * SAP      = how the data is ANALYSED     (analysis populations, models, missing data, estimands)
  * TLF      = how results are PRESENTED     (table/listing/figure shells, output numbering, cells)

The classifier reasons over the DOCUMENT as a whole, not one section. Real clinical documents
overlap -- a protocol has a "Statistical Analysis" section; an SAP restates the objectives; a
TLF's table titles mention "adverse events" and "analysis population". So the engine weighs:

  1. Filename / metadata            -- a soft hint, never the decision
  2. Section-heading fingerprint    -- which characteristic sections are present, weighted by
                                       strength (VERY_STRONG / STRONG / MEDIUM)
  3. Purpose DISTRIBUTION           -- what FRACTION of pages carry each purpose. This is the
                                       decisive protocol-vs-SAP signal: a protocol's statistical
                                       analysis is ONE concentrated section (SAP content on a few
                                       % of pages), whereas an SAP carries analysis methodology
                                       across the whole document (and repeats "Statistical
                                       Analysis Plan" in its running header).
  4. Structural / layout            -- real table density (find_tables), TLF output numbering,
                                       result cells, subject listings, treatment columns
  5. Positive + NEGATIVE evidence   -- a strong SAP or TLF fingerprint counts against Protocol
  6. Semantic intent (LLM)          -- "what is the document doing?" as the reasoning layer,
                                       validated against the deterministic evidence (a purpose
                                       the model claims must have real evidence; it cannot invent)
  7. Dominant purpose + review gate -- one label of the three, a confidence, and review_required
                                       when the evidence is thin or conflicting (never forced)

Every decision is traceable: per-class scores, the evidence FOR (with strength), the evidence
AGAINST, the rule IDs that fired, a plain-language rationale, and why the runners-up were
rejected. Identification is SEPARATE from extraction -- this only says what the document is.

Rules referenced in the audit trail:
  DOC-001 strong Protocol conduct structure -> Protocol evidence
  DOC-002 a "Statistical Analysis" SECTION alone does NOT imply SAP
  DOC-003 substantive, DISTRIBUTED statistical methodology -> SAP evidence
  DOC-004 strong TLF output structure (shells / numbering / dense result grids) -> TLF evidence
  DOC-006 Protocol + only an incidental statistical section -> Protocol
  DOC-011 the title/filename cannot override substantive document content
  DOC-012 generic keywords cannot independently determine the type
  DOC-013 statistical terminology inside a Protocol is not sufficient SAP evidence
  DOC-014 table/listing/figure terms inside a Protocol/SAP are not sufficient TLF evidence
  DOC-010 insufficient / conflicting evidence -> review required (never forced)

Deterministic (fitz text layer + find_tables); the LLM pass fails open (deterministic decides
without it). Only reads; never writes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from csr_exc import swallow


# --------------------------------------------------------------------------- data model
LABELS = ("protocol", "sap", "tlf")
LABEL_NAME = {"protocol": "Protocol", "sap": "SAP", "tlf": "TLF", "unknown": "Unknown"}


@dataclass
class DocClass:
    label: str = "unknown"                        # protocol | sap | tlf | unknown
    confidence: float = 0.0                        # 0-100 certainty in the winning label
    decision: str = "human_review"                # auto | human_review
    mixed: bool = False                            # two purposes both substantively present
    dominant_purpose: str = ""                     # protocol | sap | tlf
    scores: dict = field(default_factory=dict)     # raw weighted score per class
    probs: dict = field(default_factory=dict)      # normalised 0-100 per class
    distribution: dict = field(default_factory=dict)   # page-fraction per purpose
    substantive: dict = field(default_factory=dict)    # class -> bool (is it substantively present)
    evidence: dict = field(default_factory=dict)   # class -> ["Signal (STRENGTH)", ...]
    contradictions: list = field(default_factory=list)  # signals against the winner
    negative_evidence: list = field(default_factory=list)
    rules_fired: list = field(default_factory=list)
    rejected: dict = field(default_factory=dict)   # competing label -> why rejected
    rationale: str = ""
    review_required: bool = False
    tlf_inventory: dict = field(default_factory=dict)   # {tables, listings, figures, total}
    tlf_components: list = field(default_factory=list)   # ["TABLE","FIGURE",...] (document parts)
    llm_used: bool = False
    note: str = ""

    @property
    def label_name(self) -> str:
        return LABEL_NAME.get(self.label, "Unknown")

    @property
    def ui_kind(self) -> str:
        """The intake dropdown value (falls back to Protocol when unknown so a type is set)."""
        return {"protocol": "Protocol", "sap": "SAP", "tlf": "TLF"}.get(self.label, "Protocol")


def _strength(w: float) -> str:
    return "VERY_STRONG" if w >= 14 else "STRONG" if w >= 9 else "MEDIUM" if w >= 6 else "WEAK"


# --------------------------------------------------------------------- per-page purpose regex
# Used to measure the DISTRIBUTION of each purpose across the document (what fraction of pages
# is devoted to study conduct vs analysis methodology vs output presentation).
_PAGE_PROT = re.compile(
    r"schedule of (assessment|event|activit|procedure)|inclusion criteria|exclusion criteria|"
    r"eligibility criteria|informed consent|study design|study population|randomi[sz]ation|"
    r"investigational (product|device|medicinal)|protocol (deviation|amendment)|"
    r"concomitant (medication|therap)|study procedure|adverse event report", re.I)
_PAGE_SAP = re.compile(
    r"analysis (set|population)|statistical analysis plan|statistical method|statistical model|"
    r"missing data|imputation|estimand|intercurrent event|multiplicity|sensitivity analys|"
    r"\b(mmrm|ancova|logistic regression|cox|kaplan[- ]meier|log[- ]rank)\b|"
    r"least squares mean|\blsmean|hazard ratio|covariate", re.I)
_PAGE_TLF = re.compile(
    r"\btable\s+\d|\blisting\s+\d|\bfigure\s+\d|\bn\s*\(\s*%\s*\)|"
    r"\d+\.\d+\s*\(\s*\d+\.\d+\s*\)|\b95%\s*ci\b|treatment group|\bshell\b", re.I)
_PAGE_SAP_PLAN = re.compile(r"statistical analysis plan", re.I)


# --------------------------------------------------------------------------- text + layout
def _read_pages(pdf_bytes: bytes, max_pages: int = 60,
                table_scan: int = 22) -> tuple[str, dict]:
    """Return (full lowercased text, layout dict). Samples up to max_pages evenly across a long
    document so signals reflect the whole file. `layout` carries the purpose DISTRIBUTION
    (fraction of pages matching each purpose + the SAP-plan header frequency) and real table
    density from find_tables on a bounded subset of pages."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return "", _empty_layout()
    total = doc.page_count
    idxs = (list(range(total)) if total <= max_pages
            else sorted({int(i * total / max_pages) for i in range(max_pages)}))
    # table_scan <= 0 skips find_tables() entirely. find_tables is the slowest step by far, and a
    # caller that only needs a quick type label (library card) does not need table density.
    if table_scan <= 0:
        tbl_idxs = set()
    elif len(idxs) <= table_scan:
        tbl_idxs = set(idxs)
    else:
        tbl_idxs = {idxs[int(i * len(idxs) / table_scan)] for i in range(table_scan)}
    texts = []
    land = tpages = cells = scanned = 0
    pp = sp = tp = plan = 0
    for i in idxs:
        try:
            page = doc[i]
            txt = page.get_text("text") or ""
        except Exception:
            txt = ""
        texts.append(txt)
        if _PAGE_PROT.search(txt):
            pp += 1
        if _PAGE_SAP.search(txt):
            sp += 1
        if _PAGE_TLF.search(txt):
            tp += 1
        if _PAGE_SAP_PLAN.search(txt):
            plan += 1
        try:
            if page.rect.width > page.rect.height * 1.05:
                land += 1
        except Exception as _csr_exc:
            swallow(_csr_exc, "doc_identifier")
        if i in tbl_idxs:
            scanned += 1
            try:
                tl = list(page.find_tables().tables)
            except Exception:
                tl = []
            if tl:
                tpages += 1
                cells += sum(t.row_count * t.col_count for t in tl)
    doc.close()
    n = max(len(idxs), 1)
    layout = {
        "prot_frac": pp / n, "sap_frac": sp / n, "tlf_frac": tp / n, "sap_plan_frac": plan / n,
        "table_frac": tpages / max(scanned, 1), "cells_pp": cells / max(scanned, 1),
        "landscape_frac": land / n, "pages": total, "sampled": len(idxs),
    }
    return "\n".join(texts).lower(), layout


def _empty_layout() -> dict:
    return {"prot_frac": 0.0, "sap_frac": 0.0, "tlf_frac": 0.0, "sap_plan_frac": 0.0,
            "table_frac": 0.0, "cells_pp": 0.0, "landscape_frac": 0.0, "pages": 0, "sampled": 0}


# --------------------------------------------------------------------------- signal tables
# (regex, weight, human label). A CATEGORY scores once -- a repeated word can't stack. Weight
# also yields the audit strength tier via _strength(). Operational-conduct sections are the
# strong Protocol signals; analysis methodology the strong SAP signals.
_PROTOCOL_SIGS = [
    (r"schedule of (assessment|event|activit|procedure)", 18, "Schedule of assessments"),
    (r"\b(inclusion criteria|exclusion criteria|eligibility criteria)\b", 16, "Eligibility criteria"),
    (r"\binformed consent\b", 12, "Informed consent"),
    (r"\bstudy design\b", 12, "Study design"),
    (r"\b(investigational (product|medicinal|device)|study drug administration|dose modification)\b",
     10, "Investigational product / dosing"),
    (r"\bprotocol (deviation|amendment|violation)", 10, "Protocol deviations / amendments"),
    (r"\brandomi[sz]ation\b|\bblinding\b|double-blind", 9, "Randomization / blinding"),
    (r"\bethic(s|al)\b|\b(irb|iec|ethics committee)\b", 8, "Ethics / IRB"),
    (r"\bstudy population\b|\btarget population\b", 8, "Study population"),
    (r"\bconcomitant (medication|therap)", 7, "Concomitant medications"),
    (r"\b(adverse event|serious adverse event|pharmacovigilance)\b", 6, "Adverse-event reporting"),
    (r"\bsynopsis\b", 6, "Synopsis"),
    (r"\bstudy (objective|endpoint)s?\b|\bprimary objective\b", 6, "Objectives / endpoints"),
    (r"\bbackground\b|\brationale\b", 5, "Background / rationale"),
]
_SAP_SIGS = [
    (r"\bstatistical analysis plan\b", 18, "Statistical Analysis Plan (as a plan)"),
    (r"\banalysis (set|population)s?\b|\b(itt|per[- ]protocol|safety|full analysis) (set|population)\b",
     18, "Analysis sets / populations"),
    (r"\bstatistical (method|model)s?\b", 12, "Statistical methods / models"),
    (r"\b(missing data|imputation|last observation carried forward|\blocf\b|multiple imputation)\b",
     14, "Missing-data handling"),
    (r"\bestimand", 12, "Estimands"),
    (r"\bintercurrent event", 10, "Intercurrent events"),
    (r"\bmultiplicity\b|\bfamily[- ]wise\b|bonferroni|hochberg|\balpha (spending|level)\b",
     10, "Multiplicity control"),
    (r"\bsensitivity analys", 9, "Sensitivity analyses"),
    (r"\b(mmrm|ancova|logistic regression|cox (proportional|regression)|kaplan[- ]meier|"
     r"mixed[- ]effect|log[- ]rank|hazard ratio)\b", 12, "Named statistical models"),
    (r"\b(derivation|programming|analysis conventions|handling of)\b", 7, "Derivation / rules"),
    (r"\b(confidence interval|two[- ]sided|p[- ]value|significance level|least squares mean|"
     r"\blsmean)\b", 6, "Inferential-stat methodology"),
    (r"\bsubgroup analys", 6, "Subgroup analyses"),
    (r"\binterim analys", 6, "Interim analysis"),
]


def _cat_hits(text: str, sigs) -> tuple[float, list[str]]:
    score, ev = 0.0, []
    for pat, w, label in sigs:
        if re.search(pat, text):
            score += w
            ev.append(f"{label} ({_strength(w)})")
    return score, ev


# --------------------------------------------------------------------------- TLF inventory
# Captures ACTUAL table/listing/figure OBJECTS by their declared number -- including lettered
# and sectioned numbering ("Table S13", "Table 14.2.1", "Figure S3", "Listing 16.2") that a bare
# "\btable\s+\d+" misses. Distinct object NUMBERS are counted (an object cited in the TOC, its
# caption and the text counts once), so the inventory reflects the document's real output
# structure, not the number of textual references (rules TLF-016 / TLF-019 / TLF-023).
_OBJ_DECL = re.compile(r"\b(table|listing|figure)s?\s+((?:[a-z]-?)?\d+(?:\.\d+)*)\b", re.I)


def _tlf_inventory(text: str) -> dict:
    tabs: set[str] = set()
    lists: set[str] = set()
    figs: set[str] = set()
    for typ, num in _OBJ_DECL.findall(text):
        t, n = typ.lower(), num.upper()
        (tabs if t == "table" else lists if t == "listing" else figs).add(n)
    return {"tables": len(tabs), "listings": len(lists), "figures": len(figs),
            "total": len(tabs) + len(lists) + len(figs),
            "table_series": _series_max(tabs), "listing_series": _series_max(lists),
            "figure_series": _series_max(figs)}


def _series_max(nums: set[str]) -> int:
    """Largest group of objects sharing a numbering prefix -- i.e. the longest SEQUENTIAL output
    series (Table S1..S27 -> 27). Sequential numbering is strong TLF evidence (TLF-018)."""
    from collections import Counter
    c: Counter = Counter()
    for n in nums:
        c[re.sub(r"\d+$", "", n)] += 1     # strip trailing digits -> the series prefix
    return max(c.values()) if c else 0


# --------------------------------------------------------------------------- TLF signals
def _tlf_signals(text: str, layout: dict) -> tuple[float, list[str], dict]:
    ev = []
    score = 0.0
    inv = _tlf_inventory(text)
    total = inv["total"]
    series = max(inv["table_series"], inv["listing_series"], inv["figure_series"])
    # PRIMARY signal: the count of actual output OBJECTS (TLF-016), not textual references.
    if total:
        score += min(44.0, 1.5 * total)
        ev.append(f"{inv['tables']} tables, {inv['listings']} listings, {inv['figures']} "
                  f"figures = {total} output objects (VERY_STRONG)")
    # A dedicated SEQUENTIAL output series (Table S1..S27) is a very strong package signal.
    if series >= 5:
        score += 16.0
        ev.append(f"Sequential output series of {series} (VERY_STRONG)")
    shells = len(re.findall(r"\b(table|listing|figure)\s+shell", text)) + \
        len(re.findall(r"\btlf shell", text))
    if shells:
        score += 12.0
        ev.append("Table/Listing/Figure shells (VERY_STRONG)")
    statcells = len(re.findall(r"\bn\s*\(\s*%\s*\)", text)) + \
        len(re.findall(r"\d+\.\d+\s*\(\s*\d+\.\d+\s*\)", text)) + \
        len(re.findall(r"\b95%\s*ci\b", text)) + len(re.findall(r"\bp\s*[=<>]\s*0?\.\d", text))
    populated = statcells >= 6
    if populated:
        score += min(14.0, statcells)
        ev.append("Populated result cells: n(%), mean(SD), CI, p (STRONG)")
    subject_listing = bool(re.search(r"\busubjid\b|\bsubject (id|number)\b|"
                                     r"\bpatient (id|number)\b", text)) and \
        len(re.findall(r"\busubjid\b|\bsubject (id|number)\b", text)) >= 2
    if subject_listing:
        score += 10.0
        ev.append("Subject-level listing columns (STRONG)")
    if re.search(r"\bplacebo\b", text) and re.search(r"\bn\s*=\s*\d+", text):
        score += 8.0
        ev.append("Treatment-group columns (Placebo, N=) (STRONG)")
    elif re.search(r"\b(treatment group|active|arm [ab1-9])\b", text) and re.search(r"\bn\s*=\s*\d+", text):
        score += 6.0
        ev.append("Treatment-group columns (MEDIUM)")
    tfrac, cells = layout.get("table_frac", 0.0), layout.get("cells_pp", 0.0)
    if tfrac > 0.35:                                  # supporting evidence only (TLF-024)
        score += min(12.0, 20.0 * tfrac)
        ev.append(f"{tfrac*100:.0f}% of pages carry tables (STRONG)")
    if layout.get("landscape_frac", 0.0) > 0.3:
        score += 5.0
        ev.append("Many landscape (wide-table) pages (MEDIUM)")
    meta = {"inventory": inv, "total": total, "series": series, "shells": shells,
            "populated": populated, "statcells": statcells, "subject_listing": subject_listing,
            "table_frac": tfrac, "cells_pp": cells}
    return score, ev, meta


def _tlf_components(inv: dict) -> list[str]:
    """The TLF object TYPES present (document components) -- separate from the document TYPE.
    document_type stays 'TLF'; components are ['TABLE','FIGURE',...] (TLF-023)."""
    out = []
    if inv.get("tables"):
        out.append("TABLE")
    if inv.get("listings"):
        out.append("LISTING")
    if inv.get("figures"):
        out.append("FIGURE")
    return out


# --------------------------------------------------------------------------- filename hint
def _filename_hint(name: str) -> tuple[str, str]:
    n = (name or "").lower()
    if re.search(r"\bsap\b|statistical analysis plan", n):
        return "sap", "filename says SAP"
    if re.search(r"\b(tlf|tfl)\b|tables? and figures|listing", n):
        return "tlf", "filename says TLF"
    if re.search(r"\bprotocol\b|\bprot[_-]", n):
        return "protocol", "filename says Protocol"
    return "", ""


# --------------------------------------------------------------------------- main classify
_STRONG = 30.0          # a class needs at least this weighted score to stand on its own


def classify_bytes(pdf_bytes: bytes, filename: str = "", *, use_llm: bool = True,
                   max_pages: int = 60, table_scan: int = 22) -> DocClass:
    text, layout = _read_pages(pdf_bytes, max_pages=max_pages, table_scan=table_scan)
    if not text.strip():
        r = DocClass(review_required=True,
                     note="No text layer (scanned or image PDF) — identify manually.")
        hint, why = _filename_hint(filename)
        if hint:
            r.label, r.dominant_purpose = hint, hint
            r.note += f" Filename hint: {why}."
        return r

    p_cat, p_ev = _cat_hits(text, _PROTOCOL_SIGS)
    s_cat, s_ev = _cat_hits(text, _SAP_SIGS)
    t_score, t_ev, t_meta = _tlf_signals(text, layout)

    pf, sf = layout["prot_frac"], layout["sap_frac"]
    plan_frac = layout["sap_plan_frac"]

    # --- distribution-aware scoring -----------------------------------------------------
    # Protocol: section evidence + how much of the document is study-conduct.
    p_score = 0.7 * p_cat + 40.0 * pf
    # SAP: analysis methodology is only substantive when it is DISTRIBUTED across the document
    # (a plan), not concentrated in one protocol section. Category evidence is scaled by how
    # much of the document actually carries analysis methodology; the "Statistical Analysis
    # Plan" running header is a very strong distributed signal. This is what stops a protocol's
    # single statistical-analysis section from being read as an SAP (DOC-002 / DOC-013).
    conc = min(1.0, 0.30 + 2.2 * sf)          # concentration factor: ~0.4 for a lone section
    s_score = 0.55 * s_cat * conc + 55.0 * sf + 45.0 * plan_frac
    # TLF: the layout/output score already reflects an output package.

    # --- strong-fingerprint booleans ----------------------------------------------------
    prot_very = any(k in " ".join(p_ev) for k in
                    ("Schedule of assessments", "Eligibility criteria", "Informed consent",
                     "Study design"))
    strong_protocol = prot_very and pf >= 0.2
    strong_sap = (plan_frac >= 0.25) or (sf >= 0.35 and len(s_ev) >= 3)
    # TLF is substantive when the document holds a real INVENTORY of output objects -- a large
    # count and/or a sequential output series (Table S1..S27) -- not just a few table references
    # (TLF-016 / TLF-018 / TLF-019). Table density is only supporting evidence (TLF-024).
    obj_total = t_meta["total"]
    obj_series = t_meta["series"]
    output_package = obj_total >= 12 or obj_series >= 5 or t_meta["shells"] >= 2
    strong_tlf = output_package or (obj_total >= 6 and t_meta["populated"]
                                    and layout["table_frac"] > 0.35)
    # An SAP that specifies many shells also has a big inventory; the "Statistical Analysis Plan"
    # running header (plan_frac) tells the two apart -- a real analysis PLAN vs an output PACKAGE.
    tlf_is_package = output_package and plan_frac < 0.25

    # --- negative evidence (a strong other-purpose fingerprint counts against a class) ----
    neg = []
    contra = {"protocol": [], "sap": [], "tlf": []}
    if strong_sap and not strong_protocol and not tlf_is_package:
        p_score -= 22; contra["protocol"].append("distributed SAP methodology (not just a section)")
        neg.append("Protocol: SAP methodology is distributed, not a single section")
    if strong_tlf and not (strong_protocol or strong_sap):
        p_score -= 26; contra["protocol"].append("document is an output package, not narrative")
    if strong_protocol and not strong_sap:
        s_score -= 24
        contra["sap"].append("study-conduct structure dominates; statistics is one section")
        neg.append("SAP: statistical content is a concentrated section (DOC-002)")
    # TLF-020 / TLF-025: when the document IS an output package (large object inventory) and is
    # NOT itself a distributed statistical-analysis PLAN, the surrounding statistical narrative is
    # SUPPORTING text around the outputs -- it must not let SAP outrank TLF. Demote SAP/Protocol.
    if tlf_is_package:
        s_score -= 40
        neg.append("SAP: statistical text supports the displayed outputs; not an analysis plan "
                   "(TLF-020/TLF-025)")
        contra.setdefault("sap", []).append("output package with supporting narrative, not a plan")
        p_score -= 20
    if not strong_tlf and obj_total < 5:
        t_score -= 22; contra["tlf"].append("few output objects — narrative, not a TLF package")
        neg.append("TLF: no substantive inventory of table/listing/figure outputs")

    scores = {"protocol": max(0.0, p_score), "sap": max(0.0, s_score), "tlf": max(0.0, t_score)}
    evidence = {"protocol": p_ev, "sap": s_ev, "tlf": t_ev}
    substantive = {"protocol": strong_protocol, "sap": strong_sap, "tlf": strong_tlf}
    total = sum(scores.values()) or 1.0
    probs = {k: 100.0 * v / total for k, v in scores.items()}
    ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (top_label, top_score), (second_label, second_score) = ordered[0], ordered[1]

    r = DocClass(scores=scores, probs=probs, distribution=layout, substantive=substantive,
                 evidence=evidence, negative_evidence=neg)
    r.dominant_purpose = top_label
    r.label = top_label
    lead = (top_score - second_score) / max(top_score, 1.0)
    # a "close call" flag when two purposes both stand strongly
    r.mixed = sum(1 for v in substantive.values() if v) >= 2 and lead < 0.15
    rules = []
    if strong_protocol:
        rules.append("DOC-001")
    if strong_protocol and not strong_sap:
        rules += ["DOC-002", "DOC-006", "DOC-013"]
    if strong_sap:
        rules.append("DOC-003")
    if strong_tlf:
        rules += ["DOC-004", "DOC-014", "TLF-016"]
    if obj_series >= 5:
        rules += ["TLF-017", "TLF-018"]
    if t_meta["total"] and len(_tlf_components(t_meta["inventory"])) >= 2:
        rules.append("TLF-019")
    if t_meta["populated"]:
        rules.append("TLF-021")
    if tlf_is_package:
        rules += ["TLF-020", "TLF-025"]

    # --- semantic reasoning layer (validated against deterministic evidence) -------------
    det_label = top_label
    guess = ""
    if use_llm:
        head, mid = text[:7000], text[len(text) // 2: len(text) // 2 + 6000]
        guess = _llm_classify(head + "\n...\n" + mid, filename)
    if guess in LABELS:
        r.llm_used = True
        # A purpose the model names must be supported by real evidence -- it cannot invent one.
        supported = (scores[guess] >= 12.0 or substantive.get(guess)
                     or (guess == "tlf" and t_meta["total"] >= 5))
        if supported:
            r.label = guess
            rules.append("DOC-011")   # content (not the title) drove it
        else:
            r.label = det_label
            rules.append("DOC-012")
            r.note = (f"Semantic review suggested {LABEL_NAME[guess]} but the document lacks "
                      f"supporting evidence; kept content-based {LABEL_NAME[det_label]}.")
    else:
        r.label = det_label

    r.dominant_purpose = r.label
    r.contradictions = contra.get(r.label, [])

    # --- confidence + review gate -------------------------------------------------------
    agree = (guess == det_label) or (guess == "" and top_score >= _STRONG)
    if scores[r.label] < 12.0 and not r.substantive.get(r.label):
        r.label = "unknown"
        r.dominant_purpose = ""
        r.decision = "human_review"
        r.review_required = True
        rules.append("DOC-010")
        r.note = "Insufficient discriminating evidence — please confirm the type."
        hint, why = _filename_hint(filename)
        if hint:
            r.label = hint
            r.dominant_purpose = hint
            r.note += f" Fell back to filename ({why})."
    else:
        base = probs.get(r.label, 0.0)
        if agree:
            r.confidence = round(min(96.0, max(72.0, base + 25.0)), 1)
            r.decision = "auto"
            r.note = r.note or "Content signals and semantic review agree."
        elif r.llm_used and guess in LABELS and guess == r.label:
            r.confidence = round(max(60.0, base + 12.0), 1)
            r.decision = "auto"
            r.note = r.note or (f"Semantic review says {LABEL_NAME[r.label]} "
                                f"(content signals leaned {LABEL_NAME[det_label]}).")
        else:
            r.confidence = round(max(55.0, base), 1)
            r.decision = "auto"
            r.note = r.note or "Classified from content signals."
        if r.mixed:
            r.review_required = True
            r.decision = "human_review"
            others = [LABEL_NAME[k] for k in LABELS if substantive.get(k) and k != r.label]
            if others:
                r.note = (f"{LABEL_NAME[r.label]} dominates but the document also carries "
                          f"substantive {', '.join(others)} content — confirm.")

    # TLF is the document TYPE; the inventory records the component object types (TLF-023).
    r.tlf_inventory = t_meta["inventory"]
    if r.label == "tlf":
        r.tlf_components = _tlf_components(t_meta["inventory"])
        # A dedicated output package (large inventory / sequential series) is strong STRUCTURAL
        # certainty even when supporting statistical narrative coexists -> HIGH confidence.
        if tlf_is_package and not r.review_required:
            r.confidence = round(max(r.confidence, 85.0), 1)

    r.rules_fired = sorted(set(rules))
    r.rejected = _rejections(r.label, scores, substantive, t_meta, plan_frac, sf)
    r.rationale = _rationale(r, layout)
    return r


def _rejections(label, scores, sub, t_meta, plan_frac, sf) -> dict:
    """Why each competing purpose was rejected -- mandatory audit content."""
    out = {}
    for k in LABELS:
        if k == label:
            continue
        if k == "sap":
            out["SAP"] = ("statistical content is a concentrated section, not a distributed "
                          "analysis plan" if not sub["sap"] else "present but not dominant")
        elif k == "protocol":
            out["Protocol"] = ("no dominant study-conduct structure" if not sub["protocol"]
                               else "present but not dominant")
        elif k == "tlf":
            out["TLF"] = ("not primarily an output package of table/listing/figure shells"
                          if not sub["tlf"] else "present but not dominant")
    return out


def _rationale(r: DocClass, layout: dict) -> str:
    if r.label == "unknown":
        return ("The document did not present a dominant study-conduct, analysis-methodology or "
                "output-presentation purpose with enough evidence to classify confidently.")
    name = r.label_name
    d = ("study conduct" if r.label == "protocol" else
         "statistical analysis methodology" if r.label == "sap" else
         "statistical output presentation")
    ev = "; ".join((r.evidence.get(r.label) or [])[:4])
    inv = r.tlf_inventory or {}
    dist = (f"analysis methodology on {layout['sap_frac']*100:.0f}% of pages"
            if r.label == "sap" else
            f"study-conduct content on {layout['prot_frac']*100:.0f}% of pages"
            if r.label == "protocol" else
            f"{inv.get('total', 0)} output objects "
            f"({inv.get('tables', 0)} tables, {inv.get('figures', 0)} figures, "
            f"{inv.get('listings', 0)} listings)")
    reject = "; ".join(f"{k}: {v}" for k, v in list(r.rejected.items())[:2])
    return (f"Primary purpose is {d}, classified as {name}. Evidence: {ev}. "
            f"Distribution: {dist}. Rejected — {reject}.")


_LLM_SYS = (
    "You identify a clinical trial document as exactly one of: protocol, sap, tlf.\n"
    "protocol = a study-conduct specification: what the study is and HOW it will be conducted "
    "(objectives, design, population, eligibility, procedures, visits, safety, ethics). A "
    "protocol OFTEN contains a 'Statistical Analysis' section -- that alone does NOT make it an "
    "sap.\n"
    "sap = a Statistical Analysis Plan: a document whose PRIMARY purpose is HOW the data will be "
    "analysed (analysis populations/sets, statistical models, hypotheses, missing-data handling, "
    "multiplicity, estimands, sensitivity/subgroup analyses) -- analysis methodology throughout, "
    "not one section.\n"
    "tlf = a Tables/Listings/Figures output package: the actual produced summary tables, subject "
    "listings and figures / shells (output numbering, treatment columns, result cells).\n"
    "Judge the DOCUMENT'S OVERALL PURPOSE, not individual keywords or the title. Answer with a "
    'single JSON object {"type": "protocol|sap|tlf"} and nothing else.'
)


def _llm_classify(text: str, filename: str) -> str:
    try:
        import pip_bridge
        from pip_api.adapters.llm import gateway
    except Exception:
        return ""
    gw = gateway()
    if not gw.available:
        return ""
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return ""
    prompt = f"FILENAME: {filename}\n\nDOCUMENT EXCERPT:\n{text}"
    try:
        resp = pip_bridge.run_sync(orig(gw, system=_LLM_SYS, prompt=prompt, images=None,
                                        max_tokens=60))
    except Exception:
        return ""
    if resp is None or not isinstance(resp.data, dict):
        return ""
    val = str(resp.data.get("type") or "").strip().lower()
    return val if val in LABELS else ""


def classify_document(file_bytes: bytes, filename: str = "", *, use_llm: bool = True,
                      max_pages: int = 60, table_scan: int = 22) -> DocClass:
    """Public entry: identify an uploaded document from its content (+ filename as a soft hint).

    max_pages/table_scan bound how much of a long PDF is read. The defaults suit an authoritative
    upload classification; a caller that only needs a quick type label (e.g. a library card) can
    pass a much lighter scan, since find_tables() on many pages is what makes a full read slow."""
    try:
        return classify_bytes(file_bytes, filename, use_llm=use_llm,
                              max_pages=max_pages, table_scan=table_scan)
    except Exception as e:                       # never let intake crash on a bad file
        r = DocClass(review_required=True,
                     note=f"Identification failed ({type(e).__name__}); please set the type.")
        hint, why = _filename_hint(filename)
        if hint:
            r.label, r.dominant_purpose = hint, hint
        return r
