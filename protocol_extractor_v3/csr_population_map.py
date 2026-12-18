"""Phase-A CSR Population Map (Master Build Prompt — the next semantic decision layer).

For every CSR heading, decide WHICH evidence belongs and WHAT ACTION to take — a single cached
routing pass, NOT per-section prose generation (hardware-feasible on this CPU box). It composes the
layers already built:

    evidence_registry (normalized EV items)  +  csr_content_contracts (per-heading contract)
        -> deterministic candidate retrieval (evidence_router: domain/overlap/identity-gate)
        -> [optional] GPT-OSS semantic decision (csr_reasoning.populate_heading), cached
        -> deterministic post-validation (identity / source-type / §9.7.1 / planned-vs-actual)
        -> PopulationDecision per heading  ->  csr_population_map.json + a review report

Two-stage (§27/§28): Python retrieves candidates; GPT-OSS is the final semantic judge. With GPT-OSS
unavailable, a deterministic decision runs (contract-driven) and the heading is flagged
REVIEW_REQUIRED (never silently trusted). Study-agnostic: no table numbers / study ids / drug or
disease names. Does NOT write CSR prose and does NOT replace the validated §5-§14 builders — the map
is an INPUT to them.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

# content actions (must match csr_content_contracts / csr_reasoning)
USE_DIRECT_SOURCE = "USE_DIRECT_SOURCE"       # use Protocol + SAP content (both)
USE_DIRECT_PROTOCOL = "USE_DIRECT_PROTOCOL"   # use Protocol content only
USE_DIRECT_SAP = "USE_DIRECT_SAP"             # use SAP content only
USE_DIRECT_TLF = "USE_DIRECT_TLF"
USE_SOURCE_PLUS_TLF = "USE_SOURCE_PLUS_TLF"
SUMMARIZE_RELATED = "SUMMARIZE_RELATED_EVIDENCE"
INSERT_ARTIFACT_ONLY = "INSERT_ARTIFACT_ONLY"
NOT_AVAILABLE = "NOT_AVAILABLE"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
_ACTIONS = {USE_DIRECT_SOURCE, USE_DIRECT_PROTOCOL, USE_DIRECT_SAP, USE_DIRECT_TLF,
            USE_SOURCE_PLUS_TLF, SUMMARIZE_RELATED, INSERT_ARTIFACT_ONLY,
            NOT_AVAILABLE, REVIEW_REQUIRED}


# Versioning for the population-map cache key (§3). RETRIEVAL_VERSION is bumped whenever the
# candidate-retrieval or evidence representation changes materially — v2 = the _flatten_grid fix
# (TLF/LISTING evidence now exposes caption + footnotes + flattened grid, not just the title), so a
# population map generated before that fix hashes differently and is NEVER reused.
POPULATION_ENGINE_VERSION = "popmap1"
RETRIEVAL_VERSION = "retrieval2_gridflatten"
REGISTRY_VERSION = "registry2_gridcontent"
TEMPLATE_VERSION = "contract1"

DIRECT, STRONGLY_RELATED, CONTEXTUAL, UNRELATED = ("DIRECT", "STRONGLY_RELATED",
                                                  "CONTEXTUAL", "UNRELATED")
# precise safety subdomains: a candidate must be domain-matched to land here (a domain-less result
# table cannot be confirmed as this subdomain by the deterministic baseline).
_SPECIFIC_SUBDOMAINS = {"vitals", "labs", "ae", "sae", "death", "exposure"}
# statistical RESULT signatures — a table carrying these is an actual-result table (n/N, %, CI,
# p-value, effect estimate, descriptive stats), not a characteristics/appendix/method table. Used to
# surface real result tables for ACTUAL-result headings regardless of title wording. Study-agnostic.
import re as _re
from csr_exc import swallow
_RESULT_SIG_RE = _re.compile(
    r"\d+\s*/\s*\d+|\d+(?:[.·]\d+)?\s*%|\bp\s*[=<>]\s*0?[.·]\d|95\s*%?\s*ci|"
    r"\b(?:or|hr|rr)\b\s*[0-9(]|\bmean\b|\bmedian\b|\bsd\b|\(\d+[.·]\d+\s*[–,-]", _re.I)


@dataclass
class PopulationDecision:
    heading_id: str
    heading_title: str
    content_action: str = NOT_AVAILABLE
    confidence: float = 0.0
    direct_protocol: list = field(default_factory=list)
    direct_sap: list = field(default_factory=list)
    direct_tlf: list = field(default_factory=list)
    related_evidence: list = field(default_factory=list)
    rejected_evidence: list = field(default_factory=list)
    expected_output: dict = field(default_factory=dict)
    primary_evidence_status: str = ""
    candidate_count: int = 0
    reasoning_available: bool = False
    review_required: bool = False
    reason: str = ""
    validation: dict = field(default_factory=dict)

    def selected_ids(self) -> list:
        return ([e["evidence_id"] for e in self.direct_protocol]
                + [e["evidence_id"] for e in self.direct_sap]
                + [e["evidence_id"] for e in self.direct_tlf]
                + [e["evidence_id"] for e in self.related_evidence])

    def to_dict(self) -> dict:
        return {"heading_id": self.heading_id, "heading_title": self.heading_title,
                "content_action": self.content_action, "confidence": round(self.confidence, 3),
                "direct_protocol": self.direct_protocol, "direct_sap": self.direct_sap,
                "direct_tlf": self.direct_tlf, "related_evidence": self.related_evidence,
                "rejected_evidence": self.rejected_evidence[:10],
                "expected_output": self.expected_output,
                "primary_evidence_status": self.primary_evidence_status,
                "candidate_count": self.candidate_count,
                "reasoning_available": self.reasoning_available,
                "review_required": self.review_required, "reason": self.reason,
                "validation": self.validation}


def _item_profile(it) -> dict:
    """Lightweight candidate view of an EvidenceItem for GPT-OSS + scoring."""
    txt = (it.title or "") + " " + (it.content or "")
    return {"evidence_id": it.evidence_id, "source_type": it.source_type,
            "source_origin": it.source_origin, "content_type": it.content_type,
            "evidence_status": it.evidence_status, "domain": it.domain,
            "title": (it.title or "")[:120], "snippet": (it.content or "")[:240],
            "_text": txt, "_obj": it}


def _retrieve(contract, items, study_ctx, top_k=18, min_score=0.06):
    """Deterministic candidate retrieval for ONE heading (stage 1). Scores registry items by domain
    + token overlap + source-type preference + evidence-status match; identity-gates confirmed
    foreign items out. Returns [(score, profile)] descending."""
    import evidence_router as _er
    req = _er._tokens(" ".join(contract.domain and [contract.domain] or [])
                      + " " + contract.heading_title)
    want_sources = set(contract.expected_source_types or [])
    allowed = {contract.domain} if contract.domain else set()
    scored = []
    for it in items:
        prof = _item_profile(it)
        # identity gate (confirmed-foreign only)
        if study_ctx is not None and getattr(study_ctx, "known", False):
            try:
                import study_context as _sc
                if getattr(_sc.validate_source_identity(prof["_text"], study_ctx),
                           "study_match", None) is False:
                    continue
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_population_map")
        toks = _er._tokens(prof["_text"])
        overlap = (len(req & toks) / max(1, len(req))) if req else 0.0
        dom_match = 0.25 if (allowed and it.domain in allowed) else 0.0
        src_pref = 0.2 if (it.source_type in want_sources) else 0.0
        status_match = 0.1 if (it.evidence_status == contract.primary_evidence_status) else 0.0
        # result-signature boost: for an ACTUAL-result heading, a TLF table that actually carries
        # statistics (n/N, %, CI, p=, OR/HR/RR, mean/median) outranks characteristics/appendix/method
        # tables — so a domain-less real result table (e.g. an ADR table) reaches the candidate set.
        result_boost = 0.0
        if (contract.primary_evidence_status == "ACTUAL" and it.source_type == "TLF"
                and it.content_type in ("TABLE", "FIGURE", "LISTING")
                and _RESULT_SIG_RE.search(prof["_text"])):
            result_boost = 0.4
        score = overlap + dom_match + src_pref + status_match + result_boost
        if score >= min_score:
            scored.append((round(score, 3), prof))
    scored.sort(key=lambda x: -x[0])
    return scored[:top_k]


# demographic/baseline content signature — a §11.2-type (demographics domain) heading must carry
# a TLF whose ACTUAL content describes demographics/baseline, not merely a treatment-arm table.
_DEMO_RE = _re.compile(
    r"\b(age|sex|gender|male|female|race|ethnic|ethnicity|baseline\s+characteristic|"
    r"demograph|body\s*mass|\bbmi\b|\bweight\b|\bheight\b|median\s*\(iqr\)|years)\b", _re.I)


def _postprocess(decision: "PopulationDecision", contract, prof_of) -> "PopulationDecision":
    """Study-agnostic, contract-driven guards applied to BOTH the deterministic and GPT decisions.
    `prof_of(eid)` returns the candidate profile dict ({'_text','evidence_status','source_type',...})
    or {} — so guards can see content AND fact-status."""
    def _text(eid): return (prof_of(eid) or {}).get("_text", "") or ""
    def _status(eid): return (prof_of(eid) or {}).get("evidence_status", "") or ""
    dom = (getattr(contract, "domain", "") or "").lower()

    # (1) artifact-registry section: action fixed to INSERT_ARTIFACT_ONLY regardless of decider.
    if getattr(contract, "default_action", "") == INSERT_ARTIFACT_ONLY \
            and decision.content_action not in (INSERT_ARTIFACT_ONLY, NOT_AVAILABLE):
        decision.content_action = INSERT_ARTIFACT_ONLY
        decision.reason = ("[artifact-registry section: action fixed to INSERT_ARTIFACT_ONLY] "
                           + (decision.reason or ""))[:300]
    # (2) content-gated subdomain guard (Table Intelligence §13-§15): a selected TLF must match the
    #     domain's accept signature; a non-matching table is a wrong-subdomain pick and is rejected.
    if dom in _CONTENT_GATED:
        acc = None
        try:
            import csr_content_contracts as _cc
            sig = _cc.concept_signature(dom)
            acc = _re.compile(sig["accept"], _re.I) if sig.get("accept") else None
        except Exception:
            acc = None
        if acc is not None:
            kept = []
            for rec in decision.direct_tlf:
                if acc.search(_text(rec.get("evidence_id"))):
                    kept.append(rec)
                else:
                    decision.rejected_evidence.append(
                        {**rec, "reason": f"WRONG_SUBDOMAIN:{dom}:content_signature_mismatch"})
            decision.direct_tlf = kept
    # (3) ACTUAL-only result subdomains (labs/vitals/exposure, §12.5/§12.6/§12.1): these report
    #     OBSERVED results — a PLANNED Protocol statement ("labs will be measured…") is methodology,
    #     not a result, and must not populate the section (spec §12.5). Drop PLANNED items from the
    #     direct buckets as WRONG_FACT_STATUS; actual TLF / SAP-method supporting evidence remains.
    if dom in _ACTUAL_ONLY_SUBDOMAINS:
        for bucket in ("direct_protocol", "direct_sap", "direct_tlf"):
            keep = []
            for rec in getattr(decision, bucket):
                if _status(rec.get("evidence_id")) == "PLANNED":
                    decision.rejected_evidence.append(
                        {**rec, "reason": f"WRONG_FACT_STATUS:{dom}:planned_not_actual_result"})
                else:
                    keep.append(rec)
            setattr(decision, bucket, keep)

    if dom in _CONTENT_GATED and not (decision.direct_protocol or decision.direct_sap
                                      or decision.direct_tlf or decision.related_evidence):
        decision.content_action = NOT_AVAILABLE
    return decision


# precise subdomains whose SELECTED TLF content is signature-gated (efficacy/ae stay lenient: broad
# domains where GPT is the finer judge and the result-boost already surfaces the right table).
_CONTENT_GATED = {"demographics", "disposition", "exposure", "labs", "vitals", "death", "sae",
                  "compliance", "deviations",
                  # §5-§9 administrative/planned body tables: gate a stray TLF table out of these
                  # headings (Protocol narrative in direct_protocol is not affected).
                  "ethics", "administrative", "location", "timing", "amendments"}

# result subdomains that report OBSERVED values only — a PLANNED Protocol statement is methodology,
# not a result, so it must not populate the section (spec §12.5 labs / §12.6 vitals / §12.1 exposure).
_ACTUAL_ONLY_SUBDOMAINS = {"labs", "vitals", "exposure"}


def _deterministic_decision(contract, scored) -> PopulationDecision:
    """Fallback / baseline decision without GPT-OSS. Forbidden-domain candidates are rejected;
    source-type + domain-aligned candidates become 'direct' by source; the rest 'related'."""
    import evidence_router as _er
    d = PopulationDecision(heading_id=contract.heading_id, heading_title=contract.heading_title,
                           expected_output={"text": contract.expected_text,
                                            "tables": contract.expected_tables,
                                            "figures": contract.expected_figures,
                                            "listings": contract.expected_listings},
                           primary_evidence_status=contract.primary_evidence_status,
                           candidate_count=len(scored))
    forbidden = set(contract.forbidden_domains or [])
    want_sources = set(contract.expected_source_types or [])
    any_direct = False
    for score, p in scored:
        doms = _er.classify_domains(p["_obj"])
        rec = {"evidence_id": p["evidence_id"], "source_type": p["source_type"],
               "content_type": p["content_type"], "score": score,
               "reason": ""}
        if doms & forbidden:
            rec["reason"] = "WRONG_DOMAIN:" + ",".join(sorted(doms & forbidden))
            d.rejected_evidence.append(rec); continue
        it_dom = getattr(p["_obj"], "domain", "")
        # specific SAFETY subdomains (vitals/labs/ae/sae/death/exposure) are precise: a candidate is
        # only acceptable there if its domain MATCHES — a different specific domain, OR a domain-less
        # table we cannot confirm as that subdomain, is rejected. (Efficacy/population/plan headings
        # stay permissive for domain-less result tables; GPT-OSS is the finer judge.) Study-agnostic.
        if contract.domain in _SPECIFIC_SUBDOMAINS:
            if it_dom != contract.domain:
                rec["reason"] = ("WRONG_SUBDOMAIN:" + it_dom) if it_dom else "UNCONFIRMED_SUBDOMAIN"
                d.rejected_evidence.append(rec); continue
        elif contract.domain and it_dom and it_dom != contract.domain:
            rec["reason"] = "WRONG_SUBDOMAIN:" + it_dom
            d.rejected_evidence.append(rec); continue
        if p["source_type"] in want_sources and (score >= 0.3):
            any_direct = True
            if p["source_type"] == "PROTOCOL":
                d.direct_protocol.append(rec)
            elif p["source_type"] == "SAP":
                d.direct_sap.append(rec)
            else:
                d.direct_tlf.append(rec)
        elif score >= 0.15:
            d.related_evidence.append(rec)
        else:
            rec["reason"] = "LOW_RELEVANCE"
            d.rejected_evidence.append(rec)
    if any_direct:
        d.content_action = contract.default_action
        d.confidence = 0.6
    elif d.related_evidence:
        d.content_action = SUMMARIZE_RELATED
        d.confidence = 0.4
    else:
        d.content_action = NOT_AVAILABLE
        d.confidence = 0.5
    d.reason = "deterministic candidate decision (GPT-OSS not applied)"
    d.review_required = True              # deterministic-only => flag for human/LLM confirmation
    _pm = {p["evidence_id"]: p for _s, p in scored}
    return _postprocess(d, contract, lambda eid: _pm.get(eid, {}))


def _apply_llm(contract, scored, decision: PopulationDecision, study_context: dict, rc) -> None:
    """Refine the decision with GPT-OSS (stage 2). Only ids present in the candidate set are kept
    (the model cannot introduce evidence). Overwrites the deterministic buckets on success."""
    cand = [{k: p[k] for k in ("evidence_id", "source_type", "content_type", "evidence_status",
                               "domain", "title", "snippet")} for _s, p in scored]
    cmap = {p["evidence_id"]: p for _s, p in scored}
    try:
        res = rc.populate_heading(contract.to_dict(), study_context, cand)
    except Exception:
        res = None
    if not res or not isinstance(res, dict):
        return
    # action key is `action` (CSR_POPULATE_V2) or `content_action` (V1); SUMMARIZE alias tolerated.
    action = (res.get("action") or res.get("content_action") or "").strip()
    if action == "SUMMARIZE_RELATED":
        action = SUMMARIZE_RELATED
    if action not in _ACTIONS:
        return
    decision.reasoning_available = True
    decision.content_action = action
    decision.confidence = float(res.get("confidence") or 0.0)
    decision.reason = (res.get("reason", "") or "")[:300]
    if res.get("artifact_action"):
        setattr(decision, "artifact_action", str(res.get("artifact_action"))[:60])
    decision.direct_protocol, decision.direct_sap, decision.direct_tlf = [], [], []
    decision.related_evidence, decision.rejected_evidence = [], []

    def _bucket(eid, relationship="DIRECT", reason=""):
        if eid not in cmap:
            return
        rec = {"evidence_id": eid, "source_type": cmap[eid]["source_type"],
               "content_type": cmap[eid]["content_type"],
               "relationship": relationship, "reason": (reason or "")[:160]}
        (decision.direct_protocol if rec["source_type"] == "PROTOCOL"
         else decision.direct_sap if rec["source_type"] == "SAP"
         else decision.direct_tlf).append(rec)

    if any(k in res for k in ("selected_protocol_ids", "selected_sap_ids", "selected_tlf_ids",
                              "selected_figure_ids")):
        # CSR_POPULATE_V2: id lists per source + figures (figures are TLF-origin artifacts)
        for eid in (res.get("selected_protocol_ids") or []):
            _bucket(eid, "DIRECT")
        for eid in (res.get("selected_sap_ids") or []):
            _bucket(eid, "DIRECT")
        for eid in ((res.get("selected_tlf_ids") or []) + (res.get("selected_figure_ids") or [])):
            _bucket(eid, "DIRECT")
    else:
        # CSR_POPULATE_V1: direct[] with embedded source_type/relationship + related[]
        for e in (res.get("direct") or []):
            _bucket(e.get("evidence_id"), e.get("relationship", DIRECT), e.get("reason", ""))
        for e in (res.get("related") or []):
            if e.get("evidence_id") in cmap:
                decision.related_evidence.append({"evidence_id": e["evidence_id"],
                                                  "reason": (e.get("reason", "") or "")[:160]})
    # rejected: V2 `rejected_candidates` (typed relationship) or V1 `rejected`
    for e in (res.get("rejected_candidates") or res.get("rejected") or []):
        eid = e.get("evidence_id") or e.get("id")
        if eid in cmap:
            rel = e.get("relationship", "")
            reason = e.get("reason", "")
            decision.rejected_evidence.append(
                {"evidence_id": eid, "relationship": rel,
                 "reason": ((rel + ": " if rel else "") + (reason or ""))[:160]})
    decision.review_required = action == REVIEW_REQUIRED or decision.confidence < 0.6
    _postprocess(decision, contract, lambda eid: cmap.get(eid, {}) or {})
    if not (decision.direct_protocol or decision.direct_sap or decision.direct_tlf
            or decision.related_evidence) and decision.content_action not in (NOT_AVAILABLE,
            INSERT_ARTIFACT_ONLY):
        decision.review_required = True


def _validate(decision: PopulationDecision, registry, contract) -> dict:
    """Deterministic post-validation of one decision (spec §29): selected ids exist; source types
    match; §9.7.1 carries NO actual TLF result; no forbidden-domain item slipped into 'direct'."""
    import evidence_router as _er
    idx = {e.evidence_id: e for e in registry.items}
    issues = []
    for eid in decision.selected_ids():
        if eid not in idx:
            issues.append(f"MISSING_EVIDENCE:{eid}")
    # §9.7.1 (statistics methodology) must not hold actual TLF results
    if contract.heading_id == "9.7.1" or contract.domain == "statistics":
        for rec in decision.direct_tlf:
            e = idx.get(rec["evidence_id"])
            if e is not None and e.evidence_status == "ACTUAL":
                issues.append(f"RESULT_IN_9_7_1:{rec['evidence_id']}")
    forbidden = set(contract.forbidden_domains or [])
    for rec in (decision.direct_protocol + decision.direct_sap + decision.direct_tlf):
        e = idx.get(rec["evidence_id"])
        if e is not None and (_er.classify_domains(e) & forbidden):
            issues.append(f"FORBIDDEN_DOMAIN_SELECTED:{rec['evidence_id']}")
    return {"status": "PASS" if not issues else "REVIEW_REQUIRED", "issues": issues}


def _package_hash(registry, docs) -> str:
    import csr_reasoning
    base = (registry.study_id or "") + "|" + "|".join(sorted(e.evidence_id for e in registry.items))
    ver = "|".join([getattr(csr_reasoning, "PROMPT_VERSIONS", {}).get("populate", "v1"),
                    TEMPLATE_VERSION, "router1", POPULATION_ENGINE_VERSION,
                    REGISTRY_VERSION, RETRIEVAL_VERSION,
                    getattr(csr_reasoning, "MODEL", getattr(csr_reasoning, "DEFAULT_MODEL", "gpt-oss"))])
    return hashlib.md5((base + "|" + ver).encode("utf-8", "ignore")).hexdigest()


def build_population_map(docs, *, rc=None, use_llm=True, headings=None, out_path=None,
                         progress=None) -> dict:
    """Build the Phase-A population map for a study package. Returns
    {"package_hash","study_id","generated_at","headings":{id: decision_dict}, "review":[...]}.
    Deterministic candidate retrieval always runs; GPT-OSS refines when available (cached by caller
    via package_hash). Persists csr_population_map.json when out_path is given."""
    import time
    import evidence_registry as _ereg
    import csr_content_contracts as _cc
    registry = _ereg.build_registry(docs)
    study_ctx = None
    proto = next((d for d in docs if d.get("kind") == "protocol"), None)
    if proto is not None:
        try:
            import study_context as _sc
            study_ctx = _sc.extract_study_context(proto["result"])
        except Exception:
            study_ctx = None
    study_context = {"study_id": registry.study_id, "canonical": registry.canonical}

    if rc is None and use_llm:
        try:
            import csr_reasoning
            rc = csr_reasoning.client()
        except Exception:
            rc = None
    live = bool(rc) and use_llm and getattr(rc, "available", lambda: False)()

    contracts = _cc.build_all_contracts(headings)
    out = {"package_hash": _package_hash(registry, docs), "study_id": registry.study_id,
           "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "headings": {}, "review": [], "registry_size": len(registry.items)}
    n = len(contracts)
    for i, (sec, contract) in enumerate(contracts.items()):
        scored = _retrieve(contract, registry.items, study_ctx)
        decision = _deterministic_decision(contract, scored)
        if live:
            _apply_llm(contract, scored, decision, study_context, rc)
        decision.validation = _validate(decision, registry, contract)
        if decision.validation["status"] != "PASS" or decision.review_required:
            out["review"].append({"heading_id": sec, "action": decision.content_action,
                                   "confidence": round(decision.confidence, 2),
                                   "issues": decision.validation["issues"],
                                   "review_required": decision.review_required})
        out["headings"][sec] = decision.to_dict()
        if progress:
            progress((i + 1) / max(1, n), f"Routing {sec} ({i + 1}/{n})…")
    out["reasoning_available"] = live
    if out_path:
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(out, f, indent=1, default=str)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_population_map")
    return out


def review_report(pmap: dict) -> str:
    """Reviewer-friendly one-liner summary (spec §38)."""
    lines = [f"CSR Population Routing — study {pmap.get('study_id') or '(unknown)'} · "
             f"{len(pmap.get('headings', {}))} headings · reasoning="
             f"{'GPT-OSS' if pmap.get('reasoning_available') else 'deterministic'}"]
    for sec, d in pmap.get("headings", {}).items():
        n = len(d["direct_protocol"]) + len(d["direct_sap"]) + len(d["direct_tlf"])
        flag = " ⚠REVIEW" if d.get("review_required") else ""
        lines.append(f"  {sec:7} {d['content_action']:26} direct={n} rel={len(d['related_evidence'])} "
                     f"conf={d['confidence']}{flag}")
    return "\n".join(lines)
