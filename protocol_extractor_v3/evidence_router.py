"""Semantic Evidence Router  (§§5-13)  — the RELEVANCE half of the architecture.

This module answers ONE question for every CSR heading / subheading:

    "Which evidence in the registry is semantically relevant to THIS CSR subsection,
     and in what role (PRIMARY / SECONDARY / CONTEXT_ONLY)?"

It is deliberately SEPARATE from the §14 collector (s14_collector.py), which answers a different
question (artifact VALIDITY / COMPLETENESS). Never collapse the two:
    §§5-13  -> "where does this evidence belong?"   (semantic relevance, this module)
    §14     -> "is this a valid study artifact?"     (completeness, s14_collector)

Routing is a two-stage pipeline (task spec §8):
    deterministic candidate retrieval  ->  small candidate set  ->  GPT-OSS:20B relevance decision
The whole registry is NEVER sent to the model. GPT-OSS decides RELEVANCE only; it never determines
numerical truth (spec §29) and never edits Word (spec §28). Routing is cached and degrades
gracefully when GPT-OSS is unavailable (spec §34) — the deterministic candidates are still
returned, flagged REVIEW_REQUIRED.

Nothing here is study-specific: contracts are derived from the CSR heading (standard ICH-E3
structure), never from study content, table numbers, treatment names or filenames (spec §41).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

# roles
PRIMARY = "PRIMARY"
SECONDARY = "SECONDARY"
CONTEXT_ONLY = "CONTEXT_ONLY"
NOT_RELEVANT = "NOT_RELEVANT"

PASS = "PASS"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
FAIL = "FAIL"

_STOP = {"and", "or", "of", "the", "a", "an", "to", "for", "in", "on", "by", "with", "study",
         "csr", "section", "table", "tables", "figure", "figures", "graphs", "listing", "listings",
         "summary", "analysis", "analyses", "results", "result", "data", "patients", "subjects"}

# CSR-structural concept cues per heading family — these describe the ICH-E3 SECTION, not any study.
# Used only to enrich the content contract (required_concepts) and the domain tag for candidate
# retrieval. Keyed by a regex over the (number-stripped) heading text.
_HEADING_CUES = [
    # --- §5-§8 cues (admin/ethics/introduction/objectives; "plan" family) ---
    (r"ethic|regulatory|institutional review|informed consent|good clinical practice|"
     r"independent ethics", "ethics",
     ["ethics committee", "IRB", "IEC", "regulatory approval", "informed consent", "GCP"]),
    (r"investigator|administrative structure|study personnel|study organi|study administ", "administrative",
     ["principal investigator", "investigators", "sponsor", "study administration", "steering committee"]),
    (r"introduction|background", "introduction",
     ["introduction", "background", "disease background", "study rationale", "unmet need"]),
    (r"objective|aims?\b|purpose of", "objectives",
     ["study objective", "primary objective", "secondary objective", "exploratory objective"]),
    # --- §9 Investigational Plan cues (most specific first; "plan"/"statistics" families) ---
    (r"blind|masking|unblind|open[- ]label", "blinding",
     ["blinding", "double-blind", "open-label", "masking", "unblinding"]),
    (r"randomi|allocation|stratif|assign.*treatment|assigning patients", "randomization",
     ["randomization", "allocation", "stratification", "treatment assignment", "randomization scheme"]),
    (r"selection of dose|dose selection|dose rational|dose escalat|selection and timing", "dose",
     ["dose selection", "dose rationale", "dose escalation", "dose levels"]),
    (r"concomitant|prior.*(therap|medication)|prohibited med|washout|rescue med", "concomitant",
     ["concomitant medication", "prior therapy", "prohibited medication", "washout"]),
    (r"treatments? administered|investigational (treatment|product|medicinal)|"
     r"description of .*treatment|study (drug|medication|treatment)", "treatment",
     ["treatment administered", "investigational product", "dosage form", "route", "regimen"]),
    (r"inclusion criteria", "eligibility",
     ["inclusion criteria", "eligibility", "entry criteria"]),
    (r"exclusion criteria", "eligibility",
     ["exclusion criteria", "ineligibility", "contraindication"]),
    (r"eligibilit", "eligibility", ["eligibility criteria", "inclusion", "exclusion"]),
    (r"schedule of assessment|study timing|visit schedule|study duration|timeline|"
     r"follow[- ]?up schedule", "timing",
     ["schedule of assessments", "visit schedule", "study duration", "assessment timing", "timeline"]),
    (r"study location|enrolling cent|study (site|cent(er|re))|countr|geograph", "location",
     ["study centres", "sites", "countries", "enrolling centres", "investigators"]),
    (r"discussion of study design|design rational|justification of (the )?design|"
     r"design consideration", "design_discussion",
     ["design rationale", "discussion of design", "justification", "design considerations"]),
    (r"study design|study schema|investigational plan|study plan|overall design", "design",
     ["study design", "study schema", "treatment arms", "randomization", "parallel group", "duration"]),
    (r"measurement|appropriateness of|assessment of treatment effect", "measurements",
     ["measurements", "assessments", "endpoints measured", "scales", "measurement timing"]),
    (r"data quality|quality assurance|monitoring|source.*verif|query management", "data_quality",
     ["data quality", "monitoring", "source data verification", "query management", "quality control"]),
    (r"statistical (method|and analytical|analytical)|analysis plan|statistical analysis", "statistics",
     ["statistical methods", "analysis populations", "estimand", "missing data", "multiplicity"]),
    (r"protocol amendment|amendment history|amendments?\b", "amendments",
     ["protocol amendment", "amendment history", "amendment date", "reason for amendment"]),
    # --- §10-§12 cues (unchanged) ---
    (r"disposition|discontinu|withdraw|completed|screen", "disposition",
     ["disposition", "enrolled", "completed", "discontinued", "withdrawn", "screen failure"]),
    (r"protocol deviation|violation", "deviation",
     ["protocol deviation", "violation", "major deviation", "minor deviation"]),
    (r"demograph|baseline characteristic", "demographics",
     ["demographics", "age", "sex", "race", "ethnicity", "baseline characteristics"]),
    (r"compliance|exposure|dosing|dose administ", "exposure",
     ["exposure", "treatment duration", "compliance", "dose", "cycles"]),
    (r"efficacy|endpoint|response|outcome", "efficacy",
     ["efficacy", "endpoint", "response", "primary endpoint", "secondary endpoint", "treatment effect"]),
    (r"serious adverse|\bsae\b", "sae",
     ["serious adverse event", "SAE", "seriousness", "treatment-related SAE", "incidence"]),
    (r"death|fatal|mortalit", "death",
     ["death", "fatal", "mortality", "deaths by arm"]),
    (r"adverse event|\bae\b|\bteae\b|treatment[-\s]emergent", "ae",
     ["adverse event", "AE", "TEAE", "treatment-emergent", "incidence", "SOC", "preferred term"]),
    (r"laborator|h?ematolog|chemistry|urinalys", "labs",
     ["laboratory", "haematology", "chemistry", "urinalysis", "shift", "abnormal"]),
    (r"vital sign|\becg\b|electrocardio|physical exam", "vitals",
     ["vital signs", "ECG", "physical examination", "blood pressure", "heart rate"]),
    (r"data set|analysis (set|population)|intention", "populations",
     ["analysis set", "analysis population", "ITT", "per-protocol", "safety set"]),
    (r"statistic|method", "methods",
     ["statistical method", "model", "estimand", "missing data", "multiplicity"]),
    (r"objective", "objectives", ["objective", "primary objective", "secondary objective"]),
    (r"treatment", "treatments",
     ["treatment administered", "investigational product", "dose", "regimen"]),
]


@dataclass
class RouteResult:
    csr_section: str
    heading: str
    protocol_evidence: list = field(default_factory=list)
    sap_evidence: list = field(default_factory=list)
    tlf_tables: list = field(default_factory=list)
    figures: list = field(default_factory=list)
    listings: list = field(default_factory=list)
    primary_evidence: list = field(default_factory=list)
    secondary_evidence: list = field(default_factory=list)
    context_evidence: list = field(default_factory=list)
    missing_expected_evidence: list = field(default_factory=list)
    false_positives_filtered: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)
    relevance_score: float = 0.0
    confidence: float = 0.0
    routing_status: str = REVIEW_REQUIRED
    reasoning_available: bool = False
    candidate_count: int = 0

    def to_dict(self) -> dict:
        return {
            "csr_section": self.csr_section, "heading": self.heading,
            "protocol_evidence": self.protocol_evidence, "sap_evidence": self.sap_evidence,
            "tlf_tables": self.tlf_tables, "figures": self.figures, "listings": self.listings,
            "primary_evidence": self.primary_evidence, "secondary_evidence": self.secondary_evidence,
            "context_evidence": self.context_evidence,
            "missing_expected_evidence": self.missing_expected_evidence,
            "false_positives_filtered": self.false_positives_filtered,
            "conflicts": self.conflicts, "relevance_score": round(self.relevance_score, 3),
            "confidence": round(self.confidence, 3), "routing_status": self.routing_status,
            "reasoning_available": self.reasoning_available, "candidate_count": self.candidate_count,
        }


# ---------------------------------------------------------------- tokens / profiles
def _tokens(text: str) -> set:
    return {t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if t and t not in _STOP
            and len(t) > 2}


def _strip_num(heading: str) -> str:
    return re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", heading or "").strip()


def _artifact_type(obj) -> str:
    if getattr(obj, "png", None) is not None or hasattr(obj, "figure_id"):
        return "FIGURE"
    try:
        import csr_assembly
        if csr_assembly.is_patient_level_listing(obj):
            return "LISTING"
    except Exception as _csr_exc:
        swallow(_csr_exc, "evidence_router")
    name = getattr(obj, "name", "") or getattr(obj, "title", "") or ""
    if re.search(r"\blisting\b|line\s+listing|by\s+(patient|subject)", name, re.I):
        return "LISTING"
    return "TABLE"


def build_profile(obj, *, source_role: str = "", order: int = 0) -> dict:
    """A compact semantic profile for one evidence artifact. Unknown metadata stays unknown
    (never fabricated, spec §6)."""
    atype = _artifact_type(obj)
    role = source_role or getattr(obj, "source", "") or ""
    role = {"protocol": "PROTOCOL", "sap": "SAP", "tlf": "TLF"}.get(str(role).lower(), role.upper() or "TLF")
    title = (getattr(obj, "name", "") or getattr(obj, "title", "") or "").strip()
    caption = (getattr(obj, "caption", "") or getattr(obj, "footnote", "") or "").strip()
    snippet = (getattr(obj, "summary", "") or getattr(obj, "markdown", "")
               or getattr(obj, "surrounding", "") or "")[:400]
    eid = (getattr(obj, "key", None) or getattr(obj, "figure_id", None)
           or getattr(obj, "evidence_id", None) or f"{role}_{atype}_{order:04d}")
    return {
        "evidence_id": str(eid), "artifact_type": atype, "source_role": role,
        "title": title, "caption": caption, "snippet": snippet,
        "source_document": getattr(obj, "source", "") or getattr(obj, "source_document", ""),
        "source_page": getattr(obj, "page", None) or getattr(obj, "source_page", None),
        "source_order": order,
        "_tokens": _tokens(f"{title} {caption} {snippet}"),
        "_obj": obj,
    }


def profiles_from(tlf_items=None, figures=None, protocol_items=None, sap_items=None) -> list:
    """Build profiles for the whole registry (TLF tables/listings + figures + protocol/SAP items)."""
    out, i = [], 0
    for it in (protocol_items or []):
        out.append(build_profile(it, source_role="PROTOCOL", order=i)); i += 1
    for it in (sap_items or []):
        out.append(build_profile(it, source_role="SAP", order=i)); i += 1
    for it in (tlf_items or []):
        out.append(build_profile(it, source_role="TLF", order=i)); i += 1
    for it in (figures or []):
        out.append(build_profile(it, source_role="TLF", order=i)); i += 1
    return out


# ---------------------------------------------------------------- content contract
def derive_contract(section: str, heading: str, existing: dict | None = None) -> dict:
    """Derive a semantic content contract for a CSR heading from the CSR STRUCTURE (never study
    content). Reuses an existing section-specific contract where one is supplied."""
    clean = _strip_num(heading)
    low = clean.lower()
    domain, concepts = "", list(_tokens(clean))
    for pat, dom, cues in _HEADING_CUES:
        if re.search(pat, low):
            domain = dom
            concepts = cues + concepts
            break
    # de-dupe, keep order
    seen, req = set(), []
    for c in concepts:
        k = c.lower()
        if k not in seen:
            seen.add(k); req.append(c)
    fam = _DOMAIN_FAMILY.get(domain, "")
    # allowed = the SPECIFIC heading domain (subsection granularity: 12.2.2->ae, 12.3->sae,
    # 10.1->disposition) — NOT the whole family, so a sibling safety/population domain does not leak
    # into the wrong subsection. forbidden = every domain in a forbidden FAMILY (cross-family guard).
    allowed = {domain} if domain else set()
    forbidden: set = set()
    for ff in _FAMILY_FORBIDS.get(fam, set()):
        forbidden |= {d for d, f in _DOMAIN_FAMILY.items() if f == ff}
    contract = {
        "csr_section": section, "heading": clean, "domain": domain, "domain_family": fam,
        "required_concepts": req[:12],
        "allowed_domains": sorted(allowed), "forbidden_domains": sorted(forbidden),
        "preferred_artifact_types": ["TEXT", "TABLE", "FIGURE", "LISTING"],
        "preferred_source_roles": ["PROTOCOL", "SAP", "TLF"],
        "allow_figures": True, "allow_listings": True,
    }
    if isinstance(existing, dict):
        contract.update({k: v for k, v in existing.items() if v is not None})
    return contract


# ---------------------------------------------------------------- domain classification (generic)
# Domain vocabulary is ICH-E3 structure (AE/SAE/efficacy/disposition/…), NOT study content — no
# study ids, table numbers or treatment names. Each domain belongs to a FAMILY; a section forbids
# the families that must never appear in it (safety never in efficacy/population; efficacy never in
# population/safety). This is how the false-positive guard generalises beyond §11.5.
_DOMAIN_RES = {
    "disposition": re.compile(r"disposition|discontinu|withdraw|\bcompleted\b|screen(ed|\s*fail)|"
                              r"randomi[sz]ed|enrol|allocat|analysis\s+(set|population)|\bitt\b|\bfas\b|"
                              r"per[- ]protocol|safety\s+(set|population)|evaluable", re.I),
    "deviation": re.compile(r"deviation|violation", re.I),
    "demographics": re.compile(r"demograph|baseline\s+characteristic|\bage\b|\bsex\b|\brace\b|ethnic", re.I),
    "efficacy": re.compile(r"\befficacy\b|\bendpoint\b|response\s+(rate|analysis)|primary\s+(efficacy|"
                           r"endpoint|outcome)|secondary\s+(efficacy|endpoint|outcome)|overall\s+survival|"
                           r"progression[- ]free|hazard\s+ratio|kaplan[- ]?meier|change\s+from\s+baseline", re.I),
    "ae": re.compile(r"adverse\s+event|\bae\b|\bteae\b|treatment[- ]emergent", re.I),
    "sae": re.compile(r"serious\s+adverse|\bsae\b", re.I),
    "death": re.compile(r"\bdeath|\bfatal|mortalit", re.I),
    "labs": re.compile(r"laborator|h[ae]matolog|clinical\s+chemistr|urinalys", re.I),
    "vitals": re.compile(r"vital\s+sign|\becg\b|electrocardiog|physical\s+exam", re.I),
    "exposure": re.compile(r"extent\s+of\s+exposure|dose(s)?\s+administ|treatment\s+compliance|adherence", re.I),
    # --- §9 Investigational Plan artifact domains (design/plan + SAP statistics) ---
    "design": re.compile(r"study\s+(design|schema|flow|plan)|treatment\s+schema|randomi[sz]ation\s+schema|"
                         r"design\s+diagram|consort", re.I),
    "timing": re.compile(r"schedule\s+of\s+assessment|visit\s+schedule|study\s+(timeline|duration)|"
                         r"assessment\s+schedule|flow\s*chart", re.I),
    "location": re.compile(r"enrolling\s+cent|study\s+(site|cent(er|re))s?\b|investigator\s+(site|list)|"
                           r"centres?\s+by\s+countr|site\s+list", re.I),
    "eligibility": re.compile(r"inclusion\s+criteria|exclusion\s+criteria|eligibility", re.I),
    "treatment": re.compile(r"treatments?\s+administered|investigational\s+(product|treatment)|"
                            r"dosage\s+form|study\s+medication", re.I),
    "randomization": re.compile(r"randomi[sz]ation(\s+(scheme|list|schedule))?|allocation\s+(sequence|list)|"
                                r"stratification", re.I),
    "blinding": re.compile(r"\bblind|masking|unblind", re.I),
    "concomitant": re.compile(r"concomitant\s+medication|prior\s+medication|washout", re.I),
    "data_quality": re.compile(r"data\s+quality|source\s+data\s+verif|monitoring\s+(visit|report)|"
                               r"query\s+(management|listing)", re.I),
    "amendments": re.compile(r"protocol\s+amendment|amendment\s+(history|summary)", re.I),
    # --- §5-§8 artifact domains (admin/ethics/introduction/objectives) ---
    "ethics": re.compile(r"ethics\s+committee|institutional\s+review\s+board|\bIRB\b|\bIEC\b|"
                         r"independent\s+ethics|informed\s+consent|declaration\s+of\s+helsinki|"
                         r"regulatory\s+approval|competent\s+authority", re.I),
    "administrative": re.compile(r"principal\s+investigator|sub-?investigator|list\s+of\s+investigator|"
                                 r"study\s+personnel|steering\s+committee|data\s+monitoring\s+committee|"
                                 r"contract\s+research\s+organi|\bCRO\b|administrative\s+structure", re.I),
    "introduction": re.compile(r"\bintroduction\b|disease\s+background|clinical\s+background|"
                               r"unmet\s+need|therapeutic\s+background", re.I),
    "objectives": re.compile(r"study\s+objective|primary\s+objective|secondary\s+objective|"
                             r"exploratory\s+objective|aim\s+of\s+the\s+study", re.I),
}
_DOMAIN_FAMILY = {
    "disposition": "population", "deviation": "population", "demographics": "population",
    "efficacy": "efficacy",
    "ae": "safety", "sae": "safety", "death": "safety", "labs": "safety", "vitals": "safety",
    "exposure": "safety",
    # §9 plan/design domains + SAP statistics family
    "design": "plan", "design_discussion": "plan", "timing": "plan", "location": "plan",
    "eligibility": "plan", "treatment": "plan", "randomization": "plan", "dose": "plan",
    "blinding": "plan", "concomitant": "plan", "measurements": "plan", "data_quality": "plan",
    "amendments": "plan", "statistics": "statistics",
    # §5-§8 admin/front-matter domains -> "plan" family (no result tables; FP guard applies)
    "ethics": "plan", "administrative": "plan", "introduction": "plan", "objectives": "plan",
}
# family -> families that must NOT appear in a section of this family (cross-family FP guard).
# A result family (efficacy/safety) and the plan/statistics families never mix: result tables must
# not leak into §9 design/plan/method sections, and design/plan artifacts must not leak into result
# sections. population is distinct from all.
_FAMILY_FORBIDS = {
    "population": {"efficacy", "safety", "plan", "statistics"},
    "efficacy": {"safety", "population"},                      # efficacy sections (e.g. 9.5.3/11.5)
    "safety": {"efficacy", "population", "plan", "statistics"},
    "plan": {"efficacy", "safety"},                            # §9 design/plan: no result tables
    "statistics": {"efficacy", "safety"},                      # §9.7 SAP methods: not the results
}


def classify_domains(obj) -> set:
    """The ICH-E3 domain tags an artifact matches (on its name/title/caption/footnote/body)."""
    txt = "\n".join(str(getattr(obj, a, "") or "") for a in
                    ("name", "title", "caption", "footnote", "markdown"))
    return {d for d, rx in _DOMAIN_RES.items() if rx.search(txt)}


# ---------------------------------------------------------------- candidate retrieval
def _overlap_score(contract: dict, prof: dict) -> float:
    req = _tokens(" ".join(contract.get("required_concepts") or []) + " " + contract.get("heading", ""))
    if not req:
        return 0.0
    hit = len(req & prof["_tokens"])
    score = hit / max(1, len(req))
    # domain cue present in title/caption is a strong signal
    dom = contract.get("domain") or ""
    if dom and dom in " ".join(prof["_tokens"]):
        score += 0.15
    return min(1.0, score)


def candidate_retrieval(contract: dict, profiles: list, *, study_ctx=None, top_k: int = 12,
                        min_score: float = 0.08) -> list:
    """Deterministically narrow the registry to a small candidate set BEFORE the model (spec §8).
    TLF artifacts are identity-gated first (reuses study_context, no second system)."""
    gated = profiles
    if study_ctx is not None and getattr(study_ctx, "known", False):
        try:
            import study_context as sc
            kept = []
            for p in profiles:
                if p["source_role"] != "TLF":
                    kept.append(p); continue
                res = sc.validate_source_identity(
                    f"{p['title']}\n{p['caption']}\n{p['snippet']}", study_ctx)
                if getattr(res, "study_match", None) is not False:   # drop only confirmed-foreign
                    kept.append(p)
            gated = kept
        except Exception:
            gated = profiles
    scored = []
    for p in gated:
        s = _overlap_score(contract, p)
        if s >= min_score:
            scored.append((s, p))
    scored.sort(key=lambda x: (-x[0], x[1]["source_order"]))
    return [p for _s, p in scored[:top_k]]


# ---------------------------------------------------------------- routing cache
_CACHE: dict = {}


def _registry_hash(profiles: list) -> str:
    ids = "|".join(sorted(p["evidence_id"] for p in profiles))
    return hashlib.md5(ids.encode("utf-8", "ignore")).hexdigest()[:12]


def _cache_key(generation_id, section, candidates, prompt_version, model) -> str:
    cids = "|".join(sorted(c["evidence_id"] for c in candidates))
    raw = f"{generation_id}|{section}|{cids}|{prompt_version}|{model}"
    return hashlib.md5(raw.encode("utf-8", "ignore")).hexdigest()


# ---------------------------------------------------------------- the router
def route_section(section: str, heading: str, profiles: list, *, study_ctx=None,
                  generation_id: str = "", contract: dict | None = None, rc=None,
                  use_cache: bool = True) -> RouteResult:
    """Route the registry to ONE CSR subsection. Returns a RouteResult (spec §27). Deterministic
    candidate retrieval always runs; GPT-OSS adds the semantic role decision when available."""
    contract = contract or derive_contract(section, heading)
    candidates = candidate_retrieval(contract, profiles, study_ctx=study_ctx)
    res = RouteResult(csr_section=section, heading=_strip_num(heading),
                      candidate_count=len(candidates))

    # ---- resolve the reasoning client (optional) -----------------------------------------
    if rc is None:
        try:
            import csr_reasoning
            rc = csr_reasoning.client()
        except Exception:
            rc = None
    model = getattr(rc, "model", "gpt-oss:20b") if rc is not None else "none"
    try:
        import csr_reasoning
        pv = csr_reasoning.PROMPT_VERSIONS.get("route", "CSR_ROUTER_V1")
    except Exception:
        pv = "CSR_ROUTER_V1"

    # ---- cache -----------------------------------------------------------------------------
    key = _cache_key(generation_id, section, candidates, pv, model)
    if use_cache and key in _CACHE:
        return _CACHE[key]

    decided = None
    if rc is not None:
        try:
            if rc.available():
                compact = [{"evidence_id": c["evidence_id"], "source_role": c["source_role"],
                            "type": c["artifact_type"], "title": c["title"],
                            "snippet": c["snippet"][:240]} for c in candidates]
                decided = rc.route_evidence(contract.get("heading", heading), contract, compact)
        except Exception:
            decided = None

    by_id = {c["evidence_id"]: c for c in candidates}
    if decided and isinstance(decided, dict) and decided.get("routes"):
        res.reasoning_available = True
        confs = []
        for r in decided.get("routes", []):
            eid = r.get("evidence_id"); role = (r.get("role") or "").upper()
            prof = by_id.get(eid)
            if prof is None:
                continue
            conf = float(r.get("confidence") or 0.0)
            confs.append(conf)
            row = {"evidence_id": eid, "role": role, "reason": r.get("reason", ""),
                   "confidence": conf, "source_role": prof["source_role"],
                   "artifact_type": prof["artifact_type"], "title": prof["title"]}
            if role == NOT_RELEVANT:
                res.false_positives_filtered.append(row)
                continue
            _place_by_source(res, prof, row)
            if role == PRIMARY:
                res.primary_evidence.append(row)
            elif role == SECONDARY:
                res.secondary_evidence.append(row)
            elif role == CONTEXT_ONLY:
                res.context_evidence.append(row)
        res.missing_expected_evidence = list(decided.get("missing_expected") or [])
        res.confidence = round(sum(confs) / len(confs), 3) if confs else 0.0
    else:
        # ---- graceful degradation (spec §34): keep deterministic candidates, flag for review ----
        res.reasoning_available = False
        for prof in candidates:
            row = {"evidence_id": prof["evidence_id"], "role": SECONDARY,
                   "reason": "deterministic candidate (semantic reasoning unavailable)",
                   "confidence": 0.0, "source_role": prof["source_role"],
                   "artifact_type": prof["artifact_type"], "title": prof["title"]}
            _place_by_source(res, prof, row)
            res.secondary_evidence.append(row)

    # ---- false-negative / missing-relevant detection (spec §26) ---------------------------
    _detect_missing(res, contract)

    # ---- aggregate relevance + status -----------------------------------------------------
    res.relevance_score = round(min(1.0, 0.4 * bool(res.primary_evidence)
                                    + 0.3 * bool(res.secondary_evidence)
                                    + 0.3 * res.confidence), 3)
    res.routing_status = _status(res)
    if use_cache:
        _CACHE[key] = res
    return res


def _place_by_source(res: RouteResult, prof: dict, row: dict) -> None:
    sr, at = prof["source_role"], prof["artifact_type"]
    if at == "FIGURE":
        res.figures.append(row)
    elif at == "LISTING":
        res.listings.append(row)
    elif sr == "PROTOCOL":
        res.protocol_evidence.append(row)
    elif sr == "SAP":
        res.sap_evidence.append(row)
    else:
        res.tlf_tables.append(row)


def _detect_missing(res: RouteResult, contract: dict) -> None:
    """False-negative check: a required concept with NO primary/secondary evidence is flagged
    MISSING_RELEVANT_EVIDENCE (spec §26). Model-reported missing items are merged."""
    have = _tokens(" ".join(r.get("title", "") for r in
                            (res.primary_evidence + res.secondary_evidence)))
    missing = set(res.missing_expected_evidence or [])
    # only flag the headline domain concept (first required concept) to avoid noise
    req = contract.get("required_concepts") or []
    if req and not (res.primary_evidence or res.secondary_evidence):
        missing.add("MISSING_RELEVANT_EVIDENCE: " + req[0])
    res.missing_expected_evidence = sorted(missing)


def _status(res: RouteResult) -> str:
    if not res.reasoning_available and res.candidate_count > 0:
        return REVIEW_REQUIRED
    if res.candidate_count == 0:
        return REVIEW_REQUIRED      # nothing found — a human should confirm there is nothing
    if any(m.startswith("MISSING_RELEVANT_EVIDENCE") for m in res.missing_expected_evidence):
        return REVIEW_REQUIRED
    if res.primary_evidence:
        return PASS
    return REVIEW_REQUIRED


def route_sections(sections: list, profiles: list, *, study_ctx=None, generation_id: str = "",
                   rc=None, progress=None) -> dict:
    """Route a list of (section, heading) pairs. Returns {section: RouteResult}."""
    out = {}
    n = len(sections)
    for i, (sec, head) in enumerate(sections):
        out[sec] = route_section(sec, head, profiles, study_ctx=study_ctx,
                                 generation_id=generation_id, rc=rc)
        if progress:
            progress((i + 1) / max(1, n), f"Routing {sec} ({i + 1}/{n})…")
    return out


def aggregate_routing(results: dict) -> dict:
    """Deterministic roll-up for the routing panel (not a model call)."""
    rows, counts = [], {PASS: 0, REVIEW_REQUIRED: 0, FAIL: 0}
    for sec in sorted(results, key=_sec_key):
        r = results[sec]
        counts[r.routing_status] = counts.get(r.routing_status, 0) + 1
        found = len(r.primary_evidence) + len(r.secondary_evidence) + len(r.context_evidence)
        rows.append({"csr_section": sec, "heading": r.heading, "evidence_found": found,
                     "confidence": r.confidence, "status": r.routing_status,
                     "reasoning_available": r.reasoning_available})
    overall = (FAIL if counts.get(FAIL) else
               REVIEW_REQUIRED if counts.get(REVIEW_REQUIRED) else PASS)
    return {"overall": overall, "counts": counts, "rows": rows}


def _sec_key(s: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"\.", str(s))]


# ============================================================ §11.5 PRODUCTION INTEGRATION
# The first section where the semantic router becomes an ACTUAL INPUT to generation (not advisory).
# It SELECTS which complete TLF table/figure artifacts populate §11.5 — it never rewrites a table,
# never touches numbers, never writes Word (the renderer does that). §14 is unaffected.
from dataclasses import dataclass as _dc
from csr_exc import swallow


@_dc
class SectionEvidenceBundle:
    """Generation-ready evidence selection for one CSR subsection, adapted from RouteResult.
    `selected_tables` / `selected_figures` hold the ORIGINAL CSRItem / FigureItem objects (complete
    artifacts, unmodified) that the renderer should place — numerical fidelity is preserved because
    the objects are passed through untouched."""
    csr_section: str
    heading: str
    protocol_evidence: list = field(default_factory=list)
    sap_evidence: list = field(default_factory=list)
    tlf_tables: list = field(default_factory=list)
    figures: list = field(default_factory=list)
    listings: list = field(default_factory=list)
    primary_evidence: list = field(default_factory=list)
    secondary_evidence: list = field(default_factory=list)
    context_evidence: list = field(default_factory=list)
    missing_expected_evidence: list = field(default_factory=list)
    routing_errors: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)
    relevance_score: float = 0.0
    confidence: float = 0.0
    validation_status: str = REVIEW_REQUIRED
    reasoning_available: bool = False
    # the actual artifacts to render (complete, unmodified objects)
    selected_tables: list = field(default_factory=list)
    selected_figures: list = field(default_factory=list)
    excluded: list = field(default_factory=list)

    def summary(self) -> dict:
        return {"csr_section": self.csr_section, "heading": self.heading,
                "primary": len(self.primary_evidence), "secondary": len(self.secondary_evidence),
                "context": len(self.context_evidence), "selected_tables": len(self.selected_tables),
                "selected_figures": len(self.selected_figures), "excluded": len(self.excluded),
                "missing": len(self.missing_expected_evidence),
                "routing_errors": len(self.routing_errors), "confidence": round(self.confidence, 3),
                "relevance_score": round(self.relevance_score, 3),
                "validation_status": self.validation_status,
                "reasoning_available": self.reasoning_available}


def _is_false_positive(obj, contract: dict) -> bool:
    """Generic false-positive guard: an artifact is a false positive for a section when any of its
    domains is in that section's forbidden set (safety never in efficacy/population; efficacy never
    in population/safety). Domain vocabulary is ICH-E3 structure, never study content (spec §13)."""
    forbidden = set(contract.get("forbidden_domains") or [])
    if not forbidden:
        return False
    return bool(classify_domains(obj) & forbidden)


def _is_safety_artifact(obj) -> bool:
    """Back-compat: True when an artifact belongs to a SAFETY domain (AE/SAE/death/lab/vitals/
    exposure). Kept for the §11.5 tests; delegates to the generic domain classifier."""
    return bool(classify_domains(obj) & {d for d, f in _DOMAIN_FAMILY.items() if f == "safety"})


def deterministic_select(tlf_items, contract: dict, study_ctx=None) -> list:
    """Deterministic baseline/fallback selection for a section: identity-valid TLF artifacts whose
    domain matches the section's allowed family. Used when the caller supplies no explicit
    deterministic set (e.g. §10). Study-independent and model-free."""
    allowed = set(contract.get("allowed_domains") or [])
    if not allowed:
        return []
    out = []
    for it in (tlf_items or []):
        if study_ctx is not None and getattr(study_ctx, "known", False):
            try:
                import study_context as sc
                txt = "\n".join(str(getattr(it, a, "") or "") for a in ("name", "markdown", "footnote"))
                if getattr(sc.validate_source_identity(txt, study_ctx), "study_match", None) is False:
                    continue
            except Exception as _csr_exc:
                swallow(_csr_exc, "evidence_router")
        doms = classify_domains(it)
        if (doms & allowed) and not (doms & set(contract.get("forbidden_domains") or [])):
            out.append(it)
    return out


def build_section_evidence_bundle(csr_section: str, heading: str, tlf_items, figures=None, *,
                                  study_ctx=None, generation_id: str = "", rc=None,
                                  deterministic_evidence=None, contract=None) -> SectionEvidenceBundle:
    """GENERIC section bundle builder (generalises the validated §11.5 pipeline, spec §4).

    identity-gated candidate retrieval -> GPT-OSS semantic routing -> role assignment ->
    deterministic∪semantic union (an LLM miss can never DROP valid evidence) -> generic
    false-positive guard (forbidden-domain artifact => FAIL) -> false-negative recovery
    (REVIEW_REQUIRED) -> graceful fallback when GPT-OSS is unavailable. Selected artifacts are the
    ORIGINAL CSRItem/FigureItem objects — numbers/tables are never rewritten. §14 is untouched."""
    tlf_items = list(tlf_items or [])
    figures = list(figures or [])
    contract = contract or derive_contract(csr_section, heading)

    if deterministic_evidence is None:
        deterministic_evidence = deterministic_select(tlf_items, contract, study_ctx=study_ctx)
    deterministic_evidence = list(deterministic_evidence or [])

    profiles = profiles_from(tlf_items=tlf_items, figures=figures)
    r = route_section(csr_section, heading, profiles, study_ctx=study_ctx,
                      generation_id=generation_id, contract=contract, rc=rc)
    by_id = {p["evidence_id"]: p["_obj"] for p in profiles}

    b = SectionEvidenceBundle(
        csr_section=csr_section, heading=r.heading or _strip_num(heading),
        protocol_evidence=r.protocol_evidence, sap_evidence=r.sap_evidence,
        tlf_tables=r.tlf_tables, figures=r.figures, listings=r.listings,
        primary_evidence=r.primary_evidence, secondary_evidence=r.secondary_evidence,
        context_evidence=r.context_evidence,
        missing_expected_evidence=list(r.missing_expected_evidence),
        relevance_score=r.relevance_score, confidence=r.confidence,
        reasoning_available=r.reasoning_available)

    sel_tables: list = []
    sel_figs: list = []
    seen: set = set()
    status = PASS

    def _take(obj):
        oid = id(obj)
        if oid in seen:
            return
        seen.add(oid)
        (sel_figs if (getattr(obj, "png", None) is not None or hasattr(obj, "figure_id"))
         else sel_tables).append(obj)

    if r.reasoning_available:
        for row in (r.primary_evidence + r.secondary_evidence + r.figures + r.listings):
            obj = by_id.get(row.get("evidence_id"))
            if obj is not None:
                _take(obj)
        for obj in deterministic_evidence:           # false-negative recovery (union)
            if id(obj) not in seen:
                _take(obj)
                b.missing_expected_evidence.append(
                    "FALSE_NEGATIVE_RECOVERED: " + (getattr(obj, "name", "")
                                                    or getattr(obj, "title", "") or "artifact"))
                status = REVIEW_REQUIRED
    else:
        for obj in deterministic_evidence:           # graceful fallback (spec §26/§43)
            _take(obj)
        status = REVIEW_REQUIRED

    # generic false-positive guard (forbidden domains => FAIL)
    kept_tables, kept_figs = [], []
    for obj in sel_tables:
        if _is_false_positive(obj, contract):
            b.routing_errors.append({"routing_error_type": "FALSE_POSITIVE",
                                     "evidence_id": getattr(obj, "key", "") or getattr(obj, "name", ""),
                                     "reason": f"Artifact domain not relevant to {csr_section} "
                                               f"({', '.join(sorted(classify_domains(obj)))})"})
            b.excluded.append(obj); status = FAIL
        else:
            kept_tables.append(obj)
    for obj in sel_figs:
        if _is_false_positive(obj, contract):
            b.routing_errors.append({"routing_error_type": "FALSE_POSITIVE",
                                     "evidence_id": getattr(obj, "figure_id", "") or getattr(obj, "title", ""),
                                     "reason": f"Figure domain not relevant to {csr_section}"})
            b.excluded.append(obj); status = FAIL
        else:
            kept_figs.append(obj)

    b.selected_tables = kept_tables
    b.selected_figures = kept_figs
    if status != FAIL:
        if any(m.startswith(("MISSING_RELEVANT_EVIDENCE", "FALSE_NEGATIVE")) for m in
               b.missing_expected_evidence):
            status = REVIEW_REQUIRED
        elif not kept_tables and not kept_figs:
            status = REVIEW_REQUIRED
    b.validation_status = status
    return b


def section12_deterministic(tlf_items, section: str, study_ctx=None) -> list:
    """The EXISTING §12 structural per-subsection TLF routing (csr_assembly.*_tlf_routing) for one
    subsection — the validated deterministic floor that the semantic bundle augments (never
    replaces, spec §23). Used as the §12 bundle's deterministic baseline, mirroring how §11.5 uses
    efficacy_tlf_routing. Study-independent; reuses the existing safety routers unchanged.
    Falls back to pure-Python regex routing when csr_assembly is unavailable (e.g. fitz missing)."""
    tlf_items = list(tlf_items or [])
    if not tlf_items:
        return []
    try:
        import csr_assembly as A
        if section == "12.1":
            return list(A.exposure_tlf_routing(tlf_items).get("tables") or [])
        if section in ("12.2.2", "12.2"):
            ae = A.ae_tlf_routing(tlf_items)
            return list((ae.get("incidence") or []) + (ae.get("summary") or []))
        if section == "12.2.3":
            return list(A.ae_tlf_routing(tlf_items).get("treatment_related") or [])
        if section == "12.2.4":
            return list(A.ae_tlf_routing(tlf_items).get("listing") or [])
        if section == "12.3":
            r = A.sae_tlf_routing(tlf_items)
            return list((r.get("tables") or []) + (r.get("listing") or []))
        if section == "12.4":
            r = A.death_tlf_routing(tlf_items)
            return list((r.get("tables") or []) + (r.get("listing") or []))
        if section in ("12.5", "12.5.1"):
            return list(A.labs_tlf_routing(tlf_items).get("tables") or [])
        if section == "12.6":
            r = A.vitals_tlf_routing(tlf_items)
            return list((r.get("tables") or []) + (r.get("listing") or []))
        return []
    except Exception as _csr_exc:
        swallow(_csr_exc, "evidence_router")
    # --- Pure-Python regex fallback (no csr_assembly dependency) --- #
    # Applies when csr_assembly cannot be imported (e.g. fitz/PyMuPDF absent in test envs).
    # Uses the same ICH-E3 semantic signals as the full assembly routers. Study-agnostic.
    return _section12_regex_fallback(tlf_items, section)


# ---------------------------------------------------------------------------
# Pure-Python regex fallback for section12_deterministic
# Used when csr_assembly cannot be imported (e.g. fitz/PyMuPDF absent in CI).
# Mirrors the ICH-E3 semantic signals used by the full assembly safety routers.
# Study-agnostic: no disease names, drug names, or table IDs.
# ---------------------------------------------------------------------------

_S12_REGEX: dict[str, re.Pattern] = {
    "12.1":   re.compile(
        r"\bexposure\b"
        r"|extent\s+of\s+exposure"
        r"|duration\s+of\s+(treatment|exposure|therapy)"
        r"|treatment\s+duration"
        r"|doses?\s+(administered|received|given|dispensed)"
        r"|cumulative\s+dose"
        r"|number\s+of\s+(doses|cycles|infusions)"
        r"|compliance\b",
        re.I,
    ),
    # 12.2 / 12.2.2 — incidence / overview (all AEs)
    "12.2":   re.compile(
        r"adverse\s+event|\bae\b|\bteae\b|treatment[- ]?emergent"
        r"|incidence|by\s+system\s+organ|preferred\s+term|\bsoc\b"
        r"|any\s+(grade|causality|treatment[- ]related)",
        re.I,
    ),
    "12.2.2": re.compile(
        r"adverse\s+event|\bae\b|\bteae\b|treatment[- ]?emergent"
        r"|incidence|by\s+system\s+organ|preferred\s+term|\bsoc\b"
        r"|any\s+(grade|causality|treatment[- ]related)",
        re.I,
    ),
    "12.2.3": re.compile(
        r"treatment[- ]?related|drug[- ]?related|by\s+relationship"
        r"|causalit|relatedness|possibly\s+related|probably\s+related",
        re.I,
    ),
    "12.2.4": re.compile(
        r"listing|by\s+(patient|subject)"
        r"|patient[- ]level|subject[- ]level"
        r"|individual\s+(patient|subject)\s+(ae|adverse)",
        re.I,
    ),
    "12.3":   re.compile(
        r"serious\s+adverse|\bsae\b|\bsaes\b"
        r"|serious\s+treatment[- ]?emergent"
        r"|medically\s+important",
        re.I,
    ),
    "12.4":   re.compile(
        r"\bdeaths?\b|\bfatal\b|mortalit",
        re.I,
    ),
    # 12.5 / 12.5.1 — labs
    "12.5":   re.compile(
        r"laborator|h[ae]matolog|clinical\s+chemistr|urinalys|\blab\b"
        r"|biochemistry|electrolyte|liver\s+function|renal\s+function"
        r"|coagulation|thyroid",
        re.I,
    ),
    "12.5.1": re.compile(
        r"laborator|h[ae]matolog|clinical\s+chemistr|urinalys|\blab\b"
        r"|biochemistry|electrolyte|liver\s+function|renal\s+function"
        r"|coagulation|thyroid",
        re.I,
    ),
    "12.6":   re.compile(
        r"vital\s+sign|blood\s+pressure|\bheart\s+rate\b|pulse"
        r"|respiratory\s+rate|\becg\b|electrocardiog"
        r"|physical\s+exam|body\s+weight|\bbmi\b|temperature",
        re.I,
    ),
}

# Exclude efficacy-analysis artefacts from §12.4 (deaths in survival-analysis tables should
# NOT appear in the Safety Deaths subsection — those belong to §11).
_S12_EFFICACY_EXCLUDE = re.compile(
    r"hazard\s+ratio|kaplan|survival\s+analys|time\s+to\s+(event|death|progression)"
    r"|primary\s+endpoint|secondary\s+endpoint|\bos\b|\bpfs\b|\bdfs\b",
    re.I,
)


def _section12_regex_fallback(tlf_items: list, section: str) -> list:
    """Fallback for section12_deterministic when csr_assembly is unavailable.

    Inspects item name + first 400 chars of markdown using the pre-compiled
    ICH-E3 safety patterns above.  Returns only the items whose textual
    content signals membership in *section*.  Study-agnostic; no side-effects.
    """
    rx = _S12_REGEX.get(section)
    if rx is None:
        return []
    out: list = []
    for it in tlf_items:
        name = (getattr(it, "name", None) or "")
        md   = (getattr(it, "markdown", None) or "")[:400]
        # Also check caption / title fields that some item types expose
        caption = (getattr(it, "caption", None) or "")
        title   = (getattr(it, "title", None) or "")
        blob    = f"{name}\n{caption}\n{title}\n{md}"
        if not rx.search(blob):
            continue
        # §12.4 exclusion: skip efficacy-analysis tables that mention deaths
        if section == "12.4" and _S12_EFFICACY_EXCLUDE.search(blob):
            continue
        out.append(it)
    return out


# §12 subsection headings (ICH-E3 structure; actual template headings override where available)
SECTION12_TARGETS = [
    ("12.1", "Extent of Exposure"),
    ("12.2.1", "Brief Summary of Adverse Events"),
    ("12.2.2", "Incidence of Adverse Events"),
    ("12.2.3", "Treatment-Related Adverse Events"),
    ("12.2.4", "Adverse Events Listing by Patients"),
    ("12.3", "Serious Adverse Events"),
    ("12.4", "Deaths"),
    ("12.5", "Clinical Laboratory Evaluation"),
    ("12.5.1", "Evaluation of Each Laboratory Parameter"),
    ("12.6", "Vital Signs, Physical Findings and Other Safety"),
]


def build_section12_bundles(tlf_items, figures=None, *, study_ctx=None, generation_id: str = "",
                            rc=None, targets=None, progress=None) -> dict:
    """Build generic SectionEvidenceBundles for every §12 subsection (evidence-SELECTION layer only).
    Each bundle's deterministic baseline is the EXISTING §12 structural routing for that subsection,
    so the validated safety selection is preserved and the semantic router can only ADD a missed
    relevant table (FN recovery) or EXCLUDE a cross-family artifact (FP guard). The existing §12
    extractor/generator/reconciler/validator/reviewer remain authoritative downstream."""
    targets = targets or SECTION12_TARGETS
    out = {}
    n = len(targets)
    for i, (sec, head) in enumerate(targets):
        det = section12_deterministic(tlf_items, sec, study_ctx=study_ctx)
        out[sec] = build_section_evidence_bundle(
            sec, head, tlf_items, figures, study_ctx=study_ctx, generation_id=generation_id,
            rc=rc, deterministic_evidence=det)
        if progress:
            progress((i + 1) / max(1, n), f"Routing {sec} ({i + 1}/{n})…")
    return out


# §5-§8 front-matter — declarative semantic contracts (NOT source-section mappings). §5/§6 keep
# manual authoring (sec5_subs/sec6_subs/personnel); §7/§8 are Protocol prose. The router selects the
# few relevant artifacts (investigator/centre tables -> §6, background figures -> §7) and EXCLUDES
# efficacy/safety RESULT tables from all of §5-§8 (cross-family FP guard). planned_vs_observed per §.
SECTION5_8_TARGETS = [
    ("5", "Ethics and Regulatory Approval", "ACTUAL"),         # planned framework vs actual approval
    ("6", "Investigators and Study Administrative Structure", "OBSERVED"),
    ("7", "Introduction", "CONTEXT"),
    ("8", "Study Objectives", "PLANNED"),
]


def build_section5_8_bundles(tlf_items, figures=None, *, study_ctx=None, generation_id: str = "",
                             rc=None, targets=None, progress=None) -> dict:
    """Build generic SectionEvidenceBundles for §5-§8 (evidence-SELECTION layer). §5/§6 keep their
    manual workflows (this only augments with validated source artifacts); §7/§8 are Protocol prose.
    The cross-family FP guard keeps efficacy/safety RESULT tables out of §5-§8 (e.g. a result table
    is never an objective — §8, §48). Existing extraction/rendering stays authoritative."""
    targets = targets or SECTION5_8_TARGETS
    out = {}
    n = len(targets)
    for i, t in enumerate(targets):
        sec, head = t[0], t[1]
        out[sec] = build_section_evidence_bundle(
            sec, head, tlf_items, figures, study_ctx=study_ctx, generation_id=generation_id, rc=rc)
        if progress:
            progress((i + 1) / max(1, n), f"Routing {sec} ({i + 1}/{n})…")
    return out


# §9 Investigational Plan — declarative semantic contracts (NOT source-section mappings). Each entry
# is (csr_section, heading, planned_vs_observed_default). Routing is semantic via derive_contract;
# most §9 content is PROTOCOL/SAP prose (handled by existing extractors) — the router adds TLF-table/
# figure selection + the cross-family FP guard (no AE/efficacy result tables in §9 plan sections).
SECTION9_TARGETS = [
    ("9.1", "Overall Study Design and Plan", "PLANNED"),
    ("9.1.1", "Study Timing", "PLANNED"),
    ("9.1.2", "Study Location", "OBSERVED"),          # enrolling centres are actual
    ("9.2", "Discussion of Study Design", "PLANNED"),
    ("9.3.1", "Inclusion Criteria", "PLANNED"),
    ("9.3.2", "Exclusion Criteria", "PLANNED"),
    ("9.4.1", "Treatments Administered", "PLANNED"),
    ("9.4.2", "Description of Investigational Treatment", "PLANNED"),
    ("9.4.3", "Method of Assigning Patients to Treatment Groups", "PLANNED"),
    ("9.4.4", "Selection of Doses in the Study", "PLANNED"),
    ("9.4.6", "Blinding", "PLANNED"),
    ("9.4.7", "Prior and Concomitant Therapy", "PLANNED"),
    ("9.5.1", "Measurements of Treatment Effect", "PLANNED"),
    ("9.5.2", "Appropriateness of Measurements", "PLANNED"),
    ("9.5.3", "Efficacy Variables", "ANALYZED"),
    ("9.6", "Data Quality Assurance", "PLANNED"),
    ("9.7.1", "Statistical and Analytical Plans", "ANALYSIS_METHOD"),
    ("9.8", "Protocol Amendments", "OBSERVED"),
]
# §9.4.5 (Selection and Timing of Dose) is MANUAL free text in the current app — preserved, not routed.
SECTION9_MANUAL = {"9.4.5"}


def build_section9_bundles(tlf_items, figures=None, *, study_ctx=None, generation_id: str = "",
                          rc=None, targets=None, progress=None) -> dict:
    """Build generic SectionEvidenceBundles for §9 subsections (evidence-SELECTION layer). §9 is
    mostly Protocol/SAP PROSE (existing extractors own it); these bundles route the few relevant TLF
    tables/figures (centres->9.1.2, efficacy endpoints->9.5.3, design/randomization figures) and,
    crucially, EXCLUDE efficacy/safety RESULT tables from §9 plan sections via the cross-family FP
    guard. The existing §9 extraction/rendering stays authoritative; bundles only augment."""
    targets = targets or SECTION9_TARGETS
    out = {}
    n = len(targets)
    for i, t in enumerate(targets):
        sec, head = t[0], t[1]
        out[sec] = build_section_evidence_bundle(
            sec, head, tlf_items, figures, study_ctx=study_ctx, generation_id=generation_id, rc=rc)
        if progress:
            progress((i + 1) / max(1, n), f"Routing {sec} ({i + 1}/{n})…")
    return out


def build_section_11_5_bundle(tlf_items, figures=None, *, study_ctx=None, generation_id: str = "",
                              rc=None, heading: str = "Efficacy Results",
                              deterministic_11_5=None) -> SectionEvidenceBundle:
    """§11.5 bundle — the validated golden reference. Now a thin wrapper over the GENERIC builder,
    preserving the original behaviour: its deterministic baseline stays the existing efficacy TLF
    routing (csr_section11.efficacy_tlf_routing['11.5']) so selection is byte-for-byte unchanged."""
    if deterministic_11_5 is None:
        try:
            import csr_section11 as _s11
            deterministic_11_5 = _s11.efficacy_tlf_routing(
                list(tlf_items or []), study_ctx=study_ctx).get("11.5", [])
        except Exception:
            deterministic_11_5 = []
    return build_section_evidence_bundle(
        "11.5", heading, tlf_items, figures, study_ctx=study_ctx, generation_id=generation_id,
        rc=rc, deterministic_evidence=deterministic_11_5)
