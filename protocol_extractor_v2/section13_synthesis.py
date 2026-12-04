"""§13 Discussion & Overall Conclusions — evidence-synthesis engine.

§13 is NOT a retrieval section. It synthesizes VALIDATED evidence already established by §7-§12 into
a traceable discussion + overall conclusion. The guiding rule (spec §45): make §13 TRACEABLE, not
"smart" — the LLM reasons over a constrained evidence graph; Python owns numeric truth, identity,
provenance and the benefit-risk / planned-vs-observed guards (section13_validator).

Pipeline (spec §21):
    build_section13_evidence_graph()  -> Section13EvidenceBundle (identity-gated, domain-grouped nodes)
    build_claim_candidates()          -> deterministic grounded claims (no invented numbers/verdicts)
    [optional] gpt-oss synthesize_discussion() -> proposed claims, each RE-VALIDATED against the graph
    section13_validator.validate_claims() -> validated / review / rejected ledger
    render_section13_markdown()        -> deterministic prose for the fixed template

No GPT-OSS call happens during Word export; the result is precomputed + cached and consumed
deterministically. §13 never dumps all artifacts (that is §14) and never reproduces §11/§12 wholesale.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import section13_validator as _V

# domain -> §13 evidence group
_GROUP = {
    "objectives": "objective_evidence", "design": "design_evidence",
    "design_discussion": "design_evidence", "timing": "design_evidence",
    "eligibility": "population_evidence", "disposition": "population_evidence",
    "deviation": "population_evidence", "demographics": "population_evidence",
    "efficacy": "efficacy_evidence",
    "ae": "safety_evidence", "sae": "safety_evidence", "death": "safety_evidence",
    "labs": "safety_evidence", "vitals": "safety_evidence", "exposure": "treatment_evidence",
    "treatment": "treatment_evidence", "randomization": "treatment_evidence", "dose": "treatment_evidence",
}
# families that are OBSERVED results in the TLF
_OBSERVED_FAMILIES = {"efficacy", "safety", "population"}
# when an artifact matches several domains, pick the MOST SPECIFIC (e.g. a "Serious Adverse Events"
# table matches both ae+sae -> sae; a deaths table matches ae+death -> death).
_DOMAIN_PRIORITY = ["death", "sae", "labs", "vitals", "exposure", "deviation", "disposition",
                    "demographics", "randomization", "dose", "blinding", "concomitant", "timing",
                    "location", "eligibility", "design", "design_discussion", "data_quality",
                    "amendments", "objectives", "measurements", "statistics", "efficacy", "treatment",
                    "ae"]


def _primary_domain(doms: set) -> str:
    for d in _DOMAIN_PRIORITY:
        if d in doms:
            return d
    return sorted(doms)[0]


@dataclass
class Section13EvidenceBundle:
    csr_section: str = "13"
    heading: str = "Discussion and Overall Conclusions"
    study_context: dict = field(default_factory=dict)
    objective_evidence: list = field(default_factory=list)
    design_evidence: list = field(default_factory=list)
    population_evidence: list = field(default_factory=list)
    treatment_evidence: list = field(default_factory=list)
    efficacy_evidence: list = field(default_factory=list)
    safety_evidence: list = field(default_factory=list)
    limitations_evidence: list = field(default_factory=list)
    validated_claims: list = field(default_factory=list)
    candidate_claims: list = field(default_factory=list)
    rejected_claims: list = field(default_factory=list)
    review_claims: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)
    missing_expected_evidence: list = field(default_factory=list)
    audit: list = field(default_factory=list)
    reasoning_available: bool = False
    confidence: float = 0.0
    validation_status: str = _V.REVIEW_REQUIRED

    def all_nodes(self) -> list:
        return (self.objective_evidence + self.design_evidence + self.population_evidence
                + self.treatment_evidence + self.efficacy_evidence + self.safety_evidence
                + self.limitations_evidence)

    def evidence_index(self) -> dict:
        return {n["evidence_id"]: n for n in self.all_nodes()}

    def summary(self) -> dict:
        return {"csr_section": "13", "heading": self.heading,
                "objective": len(self.objective_evidence), "design": len(self.design_evidence),
                "population": len(self.population_evidence), "treatment": len(self.treatment_evidence),
                "efficacy": len(self.efficacy_evidence), "safety": len(self.safety_evidence),
                "limitations": len(self.limitations_evidence),
                "validated": len(self.validated_claims), "review": len(self.review_claims),
                "rejected": len(self.rejected_claims), "conflicts": len(self.conflicts),
                "missing": len(self.missing_expected_evidence),
                "confidence": round(self.confidence, 3), "reasoning_available": self.reasoning_available,
                "validation_status": self.validation_status}


def _node(obj, domain: str, family: str, identity: str, order: int) -> dict:
    eid = (getattr(obj, "key", None) or getattr(obj, "figure_id", None)
           or f"N13_{domain}_{order:03d}")
    state = "OBSERVED" if family in _OBSERVED_FAMILIES else "PLANNED"
    title = (getattr(obj, "name", "") or getattr(obj, "title", "") or "").strip()
    summary = (getattr(obj, "summary", "") or "")[:600]
    body = (getattr(obj, "markdown", "") or getattr(obj, "surrounding", "") or "")[:600]
    return {"evidence_id": str(eid), "domain": domain, "family": family,
            "evidence_state": state, "study_identity": identity, "title": title,
            "summary": summary, "text": (title + " " + summary + " " + body).strip()[:900],
            "supports_verdict": False, "_obj": obj}


def build_section13_evidence_graph(study_ctx=None, tlf_items=None, figures=None,
                                   protocol_page=None, limitations_text=None) -> Section13EvidenceBundle:
    """Assemble the §13 evidence graph from identity-gated, domain-classified validated evidence.
    Only same-study artifacts are admitted; foreign ones are dropped (recorded in audit). Protocol
    objective/design context is admitted as PLANNED nodes."""
    import evidence_router as _er
    b = Section13EvidenceBundle()
    audit = []
    known = study_ctx is not None and getattr(study_ctx, "known", False)
    b.study_context = {"study_key": getattr(study_ctx, "study_key", "") if study_ctx else "",
                       "known": bool(known)}

    def _identity(obj) -> str:
        if not known:
            return "NO_TARGET_IDENTITY"
        try:
            import study_context as sc
            txt = "\n".join(str(getattr(obj, a, "") or "") for a in ("name", "markdown", "footnote",
                                                                      "title", "caption"))
            m = getattr(sc.validate_source_identity(txt, study_ctx), "study_match", None)
            return "VALIDATED" if m is True else "FOREIGN" if m is False else "UNKNOWN"
        except Exception:
            return "UNKNOWN"

    order = 0
    for obj in list(tlf_items or []) + list(figures or []):
        doms = _er.classify_domains(obj)
        if not doms:
            continue
        # pick the most specific domain -> group
        dom = _primary_domain(doms)
        fam = _er._DOMAIN_FAMILY.get(dom, "")
        group = _GROUP.get(dom)
        if group is None:
            continue
        ident = _identity(obj)
        if ident == "FOREIGN":
            audit.append({"evidence_id": getattr(obj, "key", "") or getattr(obj, "name", ""),
                          "action": "REJECT", "reason": "WRONG_STUDY"})
            continue
        node = _node(obj, dom, fam, ident, order); order += 1
        getattr(b, group).append(node)
        audit.append({"evidence_id": node["evidence_id"], "action": "ACCEPT",
                      "domain": dom, "state": node["evidence_state"]})

    # Protocol PLANNED context (objectives / design) — no numbers, cannot assert results
    def _planned_node(text, domain, group, i):
        t = (text or "").strip()
        if not t:
            return
        nid = f"P13_{domain}_{i}"
        getattr(b, group).append({"evidence_id": nid, "domain": domain, "family": "plan",
                                  "evidence_state": "PLANNED", "study_identity": "VALIDATED",
                                  "title": domain.title(), "summary": t[:400], "text": t[:900],
                                  "supports_verdict": False, "_obj": None})
        audit.append({"evidence_id": nid, "action": "ACCEPT", "domain": domain, "state": "PLANNED"})

    if protocol_page is not None:
        for attr, dom, grp in (("objectives_text", "objectives", "objective_evidence"),
                               ("study_objectives", "objectives", "objective_evidence")):
            v = getattr(protocol_page, attr, None)
            val = getattr(v, "value", v) if v is not None else None
            if isinstance(val, str) and val.strip():
                _planned_node(val, dom, grp, order); order += 1
                break
        sd = getattr(protocol_page, "study_design", None)
        if sd is not None and getattr(sd, "filled", False):
            _planned_node(getattr(sd, "value", ""), "design", "design_evidence", order); order += 1

    if isinstance(limitations_text, str) and limitations_text.strip():
        _planned_node(limitations_text, "design", "limitations_evidence", order); order += 1

    b.audit = audit
    return b


def _deterministic_candidates(b: Section13EvidenceBundle) -> list:
    """Conservative, fully-grounded §13 claims: they NAME the validated evidence available per topic
    and NEVER assert a positive/overall verdict or invent numbers. These are the safe floor (and the
    fallback when GPT-OSS is unavailable)."""
    out = []

    def _mk(ctype, text, nodes):
        eids = [n["evidence_id"] for n in nodes]
        state = "OBSERVED" if any(n["evidence_state"] == "OBSERVED" for n in nodes) else "PLANNED"
        out.append({"text": text, "claim_type": ctype, "evidence_ids": eids,
                    "evidence_state": state, "confidence": 0.9, "origin": "deterministic"})

    def _result_nodes(nodes):
        return [n for n in nodes
                if n.get("evidence_state") == "OBSERVED"
                and n.get("study_identity") in ("VALIDATED", "NO_TARGET_IDENTITY")]

    population = _result_nodes(b.population_evidence)
    efficacy = _result_nodes(b.efficacy_evidence)
    safety = _result_nodes(b.safety_evidence)
    if b.population_evidence and not population:
        b.missing_expected_evidence.append({
            "domain": "population",
            "reason": "No observed, identity-validated disposition or baseline result is available.",
        })
    if b.efficacy_evidence and not efficacy:
        b.missing_expected_evidence.append({
            "domain": "efficacy",
            "reason": "Efficacy artifacts are present, but none has an embedded study id that validates the table itself.",
        })
    if not safety:
        b.missing_expected_evidence.append({
            "domain": "safety",
            "reason": "Actual safety results are not in the identity-validated package. Planned protocol definitions are not results.",
        })
    if population:
        _mk("POPULATION",
            "Observed disposition or baseline results are available for review. "
            "This statement does not estimate the analysed population.",
            population)
    if efficacy:
        titles = "; ".join(n["title"] for n in efficacy[:5] if n["title"])
        _mk("EFFICACY",
            "Efficacy displays are limited to the identity-validated analyses"
            + (f" ({titles})" if titles else "")
            + ". No overall study-success conclusion is drawn from those displays.",
            efficacy)
    if safety:
        doms = sorted({n["domain"] for n in safety})
        _mk("SAFETY",
            "Safety statements are limited to identity-validated observed results in: "
            f"{', '.join(doms)}. Absence of harm is not inferred.",
            safety)
    return out


def build_section13(study_ctx=None, tlf_items=None, figures=None, protocol_page=None, *,
                    rc=None, limitations_text=None, use_llm=True) -> Section13EvidenceBundle:
    """Full §13 pipeline: graph -> candidates (deterministic + optional gpt-oss, each validated) ->
    ledger -> status. Deterministic except the optional gpt-oss claim PROPOSAL, which is always
    re-validated by section13_validator (an unsupported proposal is rejected, never rendered)."""
    b = build_section13_evidence_graph(study_ctx, tlf_items, figures, protocol_page, limitations_text)
    idx = b.evidence_index()
    candidates = _deterministic_candidates(b)

    # optional semantic synthesis — proposals are untrusted until re-validated
    if use_llm and rc is not False:
        try:
            if rc is None:
                import csr_reasoning
                rc = csr_reasoning.client()
            if rc is not None and rc.available():
                graph = {"study": b.study_context,
                         "nodes": [{k: n[k] for k in ("evidence_id", "domain", "evidence_state",
                                                      "title", "summary")} for n in b.all_nodes()]}
                proposed = rc.synthesize_discussion(graph)
                if proposed and isinstance(proposed, dict):
                    b.reasoning_available = True
                    for c in proposed.get("claims", []) or []:
                        c = dict(c); c["origin"] = "gpt-oss"
                        candidates.append(c)
                    b.missing_expected_evidence = list(proposed.get("missing_expected_evidence") or [])
        except Exception:
            b.reasoning_available = False

    b.candidate_claims = candidates
    parts = _V.validate_claims(candidates, idx)
    b.validated_claims = parts["validated"]
    b.review_claims = parts["review_required"]
    b.rejected_claims = parts["rejected"]
    # audit the claim decisions
    for c in b.rejected_claims:
        b.audit.append({"claim": c.get("text", "")[:80], "action": "REJECT_CLAIM",
                        "reasons": c.get("validation", {}).get("reasons", [])})
    confs = [c.get("confidence", 0.0) for c in b.validated_claims]
    b.confidence = round(sum(confs) / len(confs), 3) if confs else 0.0
    b.validation_status = _V.aggregate_status(parts, b.conflicts, b.missing_expected_evidence)
    return b


def render_section13_markdown(b: Section13EvidenceBundle) -> str:
    """Deterministic §13 prose from VALIDATED claims only (review/rejected never rendered). An empty
    validated set yields an explicit REVIEW_REQUIRED note — never fabricated discussion."""
    order = ["OBJECTIVE_ALIGNMENT", "POPULATION", "EFFICACY", "SAFETY", "LIMITATION",
             "OVERALL_CONCLUSION"]
    by_type: dict = {}
    for c in b.validated_claims:
        by_type.setdefault(c.get("claim_type", "OTHER"), []).append(c)
    lines = []
    for t in order + [k for k in by_type if k not in order]:
        for c in by_type.get(t, []):
            lines.append(c["text"].strip())
    gaps = [g.get("reason", "") for g in (b.missing_expected_evidence or []) if g.get("reason")]
    if not lines:
        detail = " ".join(gaps) or (
            "the discussion must be authored from the validated §11/§12 findings; "
            "no conclusion is fabricated here.")
        return ("[Discussion and Overall Conclusions — REVIEW REQUIRED] No discussion claim could be "
                "validated against the study evidence graph. NOT_STATED: " + detail)
    if gaps:
        lines.append("[REVIEW REQUIRED] " + " ".join(gaps))
    if b.review_claims:
        lines.append(f"\n[{len(b.review_claims)} further point(s) require human review before "
                     "inclusion; see the §13 evidence summary.]")
    return "\n\n".join(lines)


def graph_cache_key(study_ctx, tlf_items, figures) -> str:
    ids = "|".join(sorted(str(getattr(x, "key", None) or getattr(x, "figure_id", None) or id(x))
                          for x in (list(tlf_items or []) + list(figures or []))))
    sk = getattr(study_ctx, "study_key", "") if study_ctx else ""
    return hashlib.md5((sk + "|" + ids).encode("utf-8", "ignore")).hexdigest()
