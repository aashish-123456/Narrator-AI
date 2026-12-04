"""§13 Discussion & Overall Conclusions — independent, DETERMINISTIC claim validator.

§13 is a synthesis section: it reasons over evidence ALREADY validated by §7-§12, it never searches
raw PDFs and never invents interpretation. This module is the guard core — separate from any
generation prompt (spec §17) — that every candidate claim (deterministic OR gpt-oss-proposed) must
pass before it can enter the §13 narrative.

Checks (spec §16/§17/§18/§24):
  * provenance        — a factual claim with no evidence_ids is unsupported
  * identity          — every cited evidence node is same-study (study-identity gate upstream)
  * planned_vs_observed — a PLANNED source can't assert an OBSERVED result
  * numeric fidelity  — every number/percent in the claim text must appear in a cited node
  * benefit_risk      — "favourable/well tolerated/safe/superior/effective/no new concerns" are
                        rejected unless an evidence node explicitly carries that supported verdict
  * unsupported_inference / overstatement — vague quantifiers that change validated meaning
Numbers are never judged by an LLM here; Python is the numeric authority (spec §18).
"""
from __future__ import annotations

import re

PASS = "PASS"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
FAIL = "FAIL"
NOT_STATED = "NOT_STATED"

# positive/overall verdict language that must never be auto-generated (spec §11/§8/§24.2/§24.8/§37)
_BENEFIT_RISK_RE = re.compile(
    r"\b(favou?rable|well[-\s]tolerated|acceptable\s+safety|benefit[-\s]risk|no\s+new\s+safety\s+"
    r"concern|superior(ity)?|clinically\s+(meaningful|significant)\s+benefit|demonstrated\s+"
    r"(benefit|efficacy|superiority)|was\s+effective|safe\s+and\s+effective|safer|more\s+effective|"
    r"positive\s+benefit)\b", re.I)
# vague quantifiers that distort validated numeric evidence (spec §19)
_VAGUE_QUANT_RE = re.compile(
    r"\b(approximately\s+(half|one[-\s]third|two[-\s]thirds|a\s+quarter)|most\s+patients|"
    r"nearly\s+all|almost\s+all|few\s+patients|the\s+majority|a\s+minority)\b", re.I)
# planned-language markers (spec §9)
_PLANNED_RE = re.compile(r"\b(planned|will\s+be|to\s+be|is\s+to|were\s+to|intended\s+to|should\s+be)\b", re.I)
# observed-assertion markers
_OBSERVED_RE = re.compile(r"\b(were\s+(enrolled|randomi[sz]ed|treated|analy[sz]ed|observed)|"
                          r"was\s+observed|results?\s+showed|demonstrated|occurred|reported)\b", re.I)
_NUM_RE = re.compile(r"\d+(?:\.\d+)?%?")
# CSR cross-references ("Section 12", "§11.5", "Sections 11 and 12") are navigation, not data —
# they must not be treated as numeric findings by the fidelity guard.
_SECTION_REF_RE = re.compile(r"(?:§|\bsections?\b)\s*\d+(?:\.\d+)*(?:\s*(?:,|and|&|to|-)\s*\d+(?:\.\d+)*)*",
                             re.I)


def _nums(text: str) -> list[str]:
    return _NUM_RE.findall(_SECTION_REF_RE.sub(" ", text or ""))


def _node_text(node: dict) -> str:
    parts = [str(node.get(k, "")) for k in ("title", "text", "summary", "snippet", "value")]
    return " ".join(p for p in parts if p)


def validate_claim(claim: dict, evidence_index: dict) -> dict:
    """Validate ONE §13 candidate claim against the evidence graph. `evidence_index` maps
    evidence_id -> evidence node. Returns {status, reasons, checks} without mutating the claim.
    Deterministic — no model call."""
    text = (claim.get("text") or "").strip()
    eids = list(claim.get("evidence_ids") or [])
    reasons: list[str] = []
    checks = {"provenance": PASS, "identity": PASS, "planned_vs_observed": PASS,
              "numeric": PASS, "benefit_risk": PASS, "overstatement": PASS}
    cited = [evidence_index[e] for e in eids if e in evidence_index]

    # (1) provenance
    if not text:
        return {"status": FAIL, "reasons": ["EMPTY_CLAIM"], "checks": checks}
    if not eids:
        checks["provenance"] = FAIL
        reasons.append("NO_PROVENANCE")
    elif len(cited) < len(eids):
        checks["provenance"] = REVIEW_REQUIRED
        reasons.append("MISSING_EVIDENCE_NODE")

    # (2) identity — a cited FOREIGN node hard-fails the claim (contamination guard). UNKNOWN is
    # non-blocking: foreign artifacts are already dropped at the §13 graph, so a node that merely
    # lacks a repeated study id (common in single-study TLF packages) is noted, not downgraded.
    for n in cited:
        ident = (n.get("study_identity") or "").upper()
        if ident == "FOREIGN":
            checks["identity"] = FAIL
            reasons.append("IDENTITY_MISMATCH")
        elif ident == "UNKNOWN" and "IDENTITY_UNVERIFIED" not in reasons:
            reasons.append("IDENTITY_UNVERIFIED")      # informational, not a REVIEW trigger

    # (3) benefit-risk / overall-verdict guard (spec §11)
    if _BENEFIT_RISK_RE.search(text):
        supported = any(n.get("supports_verdict") for n in cited)
        if not supported:
            checks["benefit_risk"] = FAIL
            reasons.append("UNSUPPORTED_BENEFIT_RISK_CONCLUSION")

    # (4) vague quantifier / overstatement guard (spec §19)
    if _VAGUE_QUANT_RE.search(text):
        checks["overstatement"] = REVIEW_REQUIRED
        reasons.append("VAGUE_QUANTIFIER")

    # (5) planned-vs-observed guard (spec §9): an OBSERVED assertion grounded ONLY in PLANNED nodes
    if _OBSERVED_RE.search(text) and cited:
        states = {(n.get("evidence_state") or "").upper() for n in cited}
        if states and states <= {"PLANNED", "DEFINED"}:
            checks["planned_vs_observed"] = FAIL
            reasons.append("PLANNED_STATED_AS_OBSERVED")

    # (6) numeric fidelity (spec §18/§7): every number in the claim must appear in a cited node
    claim_nums = _nums(text)
    if claim_nums:
        pool = " ".join(_node_text(n) for n in cited)
        pool_nums = set(_nums(pool))
        missing = [x for x in claim_nums if x not in pool_nums]
        if not cited:
            checks["numeric"] = FAIL
            reasons.append("NUMERIC_NO_SOURCE")
        elif missing:
            checks["numeric"] = FAIL
            reasons.append("NUMERIC_MISMATCH:" + ",".join(missing[:4]))

    # aggregate
    if any(v == FAIL for v in checks.values()):
        status = FAIL
    elif any(v == REVIEW_REQUIRED for v in checks.values()):
        status = REVIEW_REQUIRED
    else:
        status = PASS
    return {"status": status, "reasons": reasons, "checks": checks}


def validate_claims(claims: list, evidence_index: dict) -> dict:
    """Validate every candidate claim; partition into validated / review / rejected (spec §16/§29)."""
    validated, review, rejected = [], [], []
    for c in claims or []:
        res = validate_claim(c, evidence_index)
        rec = dict(c)
        rec["validation"] = res
        rec["status"] = res["status"]
        if res["status"] == PASS:
            validated.append(rec)
        elif res["status"] == REVIEW_REQUIRED:
            review.append(rec)
        else:
            rejected.append(rec)
    return {"validated": validated, "review_required": review, "rejected": rejected}


def aggregate_status(parts: dict, conflicts=None, missing=None) -> str:
    """Deterministic §13 roll-up: any unresolved HIGH conflict or only-rejected claims => FAIL/REVIEW;
    review claims or missing expected evidence => REVIEW_REQUIRED; else PASS."""
    if any((c.get("severity") == "HIGH" and c.get("resolution_status") != "RESOLVED")
           for c in (conflicts or [])):
        return REVIEW_REQUIRED
    if parts.get("review_required") or missing:
        return REVIEW_REQUIRED
    if parts.get("validated"):
        return PASS
    return REVIEW_REQUIRED      # nothing validated -> a human must confirm, never fabricate
