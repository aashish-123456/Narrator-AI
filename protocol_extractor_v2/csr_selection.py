"""GPT-OSS evidence-selection schema.

The model may choose among retrieved evidence ids. Deterministic validation drops any
id that is not in the candidate set and refuses to treat a missing-evidence heading as
populated. This module does not call the model unless select_heading(..., use_llm=True).
"""
from __future__ import annotations

import json

PROMPT_VERSION = "CSR_SELECT_V1"

RELATIONSHIPS = {
    "DIRECT", "STRONGLY_RELATED", "CONTEXTUAL", "UNRELATED", "CONTRADICTORY",
    "WRONG_SECTION", "WRONG_SUBDOMAIN", "WRONG_FACT_STATUS", "FOREIGN_STUDY",
    "INSUFFICIENT_EVIDENCE",
}

SELECT_SYSTEM_PROMPT = (
    "You select evidence for one CSR template heading. You receive the heading, its expected "
    "content contract, source-ownership rules, and candidate evidence with immutable evidence ids. "
    "Protocol owns planned study facts. SAP owns statistical methodology. TLF owns observed results. "
    "A foreign SAP or TLF must not redefine a Protocol-owned fact. "
    "Choose only ids from the candidate list. Do not invent clinical facts, numbers, names, dates, "
    "or evidence ids. If the evidence does not answer the heading, set missing_content and do not "
    "write filler. If candidates conflict, list them under conflicting_content and set "
    "human_review_required true. "
    "Classify every rejected candidate with one relationship: "
    + ", ".join(sorted(RELATIONSHIPS)) + ". "
    "Reply with ONE JSON object using exactly these keys: "
    "target_heading_id, heading_intent, required_content_assessment, "
    "selected_narrative_evidence_ids, selected_table_evidence_ids, "
    "selected_figure_evidence_ids, selected_supporting_evidence_ids, "
    "rejected_evidence, rejection_reasons, missing_content, conflicting_content, "
    "abbreviation_dependencies, selection_rationale, confidence, "
    "human_review_required, proposed_population_actions."
)


def empty_selection(heading_id: str, *, reason: str) -> dict:
    return {
        "target_heading_id": heading_id,
        "heading_intent": "",
        "required_content_assessment": reason,
        "selected_narrative_evidence_ids": [],
        "selected_table_evidence_ids": [],
        "selected_figure_evidence_ids": [],
        "selected_supporting_evidence_ids": [],
        "rejected_evidence": [],
        "rejection_reasons": [],
        "missing_content": [reason] if reason else [],
        "conflicting_content": [],
        "abbreviation_dependencies": [],
        "selection_rationale": reason,
        "confidence": 0.0,
        "human_review_required": True,
        "proposed_population_actions": ["NOT_AVAILABLE"],
    }


def validate_selection(payload: dict, allowed_ids: set) -> dict:
    """Reject unknown evidence ids. Return a cleaned selection plus issues."""
    if not isinstance(payload, dict):
        return {"ok": False, "issues": ["selection_not_an_object"], "selection": empty_selection("", reason="invalid_payload")}
    hid = str(payload.get("target_heading_id") or "")
    issues = []
    cleaned = empty_selection(hid, reason="")
    cleaned["heading_intent"] = str(payload.get("heading_intent") or "")[:500]
    cleaned["required_content_assessment"] = str(payload.get("required_content_assessment") or "")[:500]
    cleaned["selection_rationale"] = str(payload.get("selection_rationale") or "")[:800]
    cleaned["confidence"] = _confidence(payload.get("confidence"))
    cleaned["human_review_required"] = bool(payload.get("human_review_required"))
    cleaned["missing_content"] = [str(x) for x in (payload.get("missing_content") or [])][:12]
    cleaned["conflicting_content"] = [str(x) for x in (payload.get("conflicting_content") or [])][:12]
    cleaned["abbreviation_dependencies"] = [str(x) for x in (payload.get("abbreviation_dependencies") or [])][:20]
    actions = [str(a) for a in (payload.get("proposed_population_actions") or [])][:6]
    cleaned["proposed_population_actions"] = actions or ["NOT_AVAILABLE"]

    def keep(bucket):
        kept = []
        for eid in payload.get(bucket) or []:
            eid = str(eid)
            if eid in allowed_ids:
                kept.append(eid)
            elif eid:
                issues.append(f"UNKNOWN_EVIDENCE_ID:{eid}")
        return kept

    for bucket in ("selected_narrative_evidence_ids", "selected_table_evidence_ids",
                   "selected_figure_evidence_ids", "selected_supporting_evidence_ids"):
        cleaned[bucket] = keep(bucket)
    rejected = []
    for row in payload.get("rejected_evidence") or []:
        if isinstance(row, str):
            row = {"evidence_id": row, "relationship": "UNRELATED"}
        if not isinstance(row, dict):
            continue
        eid = str(row.get("evidence_id") or "")
        rel = str(row.get("relationship") or "UNRELATED")
        if eid and eid not in allowed_ids:
            issues.append(f"UNKNOWN_EVIDENCE_ID:{eid}")
            continue
        if rel not in RELATIONSHIPS:
            issues.append(f"UNKNOWN_RELATIONSHIP:{rel}")
            rel = "UNRELATED"
        if eid:
            rejected.append({"evidence_id": eid, "relationship": rel,
                             "reason": str(row.get("reason") or "")[:200]})
    cleaned["rejected_evidence"] = rejected
    cleaned["rejection_reasons"] = [r["relationship"] + ":" + r["evidence_id"] for r in rejected]
    selected = set(cleaned["selected_narrative_evidence_ids"] + cleaned["selected_table_evidence_ids"]
                   + cleaned["selected_figure_evidence_ids"] + cleaned["selected_supporting_evidence_ids"])
    if not selected and "NOT_AVAILABLE" not in cleaned["proposed_population_actions"]:
        cleaned["proposed_population_actions"] = ["NOT_AVAILABLE"]
        cleaned["missing_content"] = cleaned["missing_content"] or ["no supported evidence selected"]
        cleaned["human_review_required"] = True
    if issues:
        cleaned["human_review_required"] = True
    return {"ok": not any(i.startswith("UNKNOWN_EVIDENCE_ID") for i in issues),
            "issues": issues, "selection": cleaned}


def select_heading(contract: dict, candidates: list, *, use_llm: bool = False) -> dict:
    """Return a validated selection. Default path does not call GPT-OSS."""
    allowed = {str(c.get("evidence_id")) for c in candidates or [] if c.get("evidence_id")}
    hid = str((contract or {}).get("heading_id") or (contract or {}).get("legacy_heading_key") or "")
    if not use_llm:
        return {"ok": True, "issues": [], "selection": empty_selection(hid, reason="llm_population_disabled"),
                "llm_called": False}
    try:
        import csr_reasoning
        rc = csr_reasoning.client()
    except Exception:
        return {"ok": False, "issues": ["CSR_REASONING_UNAVAILABLE"],
                "selection": empty_selection(hid, reason="CSR_REASONING_UNAVAILABLE"), "llm_called": False}
    if not rc.available():
        return {"ok": False, "issues": ["CSR_REASONING_UNAVAILABLE"],
                "selection": empty_selection(hid, reason="CSR_REASONING_UNAVAILABLE"), "llm_called": False}
    user = json.dumps({"contract": contract, "candidates": candidates}, default=str)[:16000]
    raw = rc.select_evidence(SELECT_SYSTEM_PROMPT, user, prompt_version=PROMPT_VERSION)
    if not isinstance(raw, dict):
        return {"ok": False, "issues": ["no_model_json"],
                "selection": empty_selection(hid, reason="no_model_json"), "llm_called": True}
    checked = validate_selection(raw, allowed)
    checked["llm_called"] = True
    return checked


def _confidence(value) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return 0.0
    if n < 0:
        return 0.0
    if n > 1:
        return 1.0
    return n


def population_record(selection: dict, *, package_id: str, template_version: str,
                      contract_version: str, model_version: str, prompt_version: str) -> dict:
    """Authoritative population-map row. Narrative claims stay empty until a validated narrative exists."""
    import time
    sel = selection or {}
    selected = (sel.get("selected_narrative_evidence_ids") or []) + (sel.get("selected_table_evidence_ids") or []) \
        + (sel.get("selected_figure_evidence_ids") or []) + (sel.get("selected_supporting_evidence_ids") or [])
    rejected = [r.get("evidence_id") for r in (sel.get("rejected_evidence") or []) if r.get("evidence_id")]
    types = []
    if sel.get("selected_narrative_evidence_ids"):
        types.append("PARAGRAPH")
    if sel.get("selected_table_evidence_ids"):
        types.append("TABLE")
    if sel.get("selected_figure_evidence_ids"):
        types.append("FIGURE")
    status = "NOT_GENERATED"
    if not selected:
        status = "NOT_AVAILABLE"
    return {
        "population_decision_id": f"{package_id}:{sel.get('target_heading_id')}:{prompt_version}",
        "package_id": package_id,
        "template_version": template_version,
        "heading_id": sel.get("target_heading_id") or "",
        "contract_version": contract_version,
        "selected_evidence_ids": selected,
        "rejected_evidence_ids": rejected,
        "selected_content_types": types,
        "artifact_placement": sel.get("proposed_population_actions") or [],
        "abbreviation_ids": sel.get("abbreviation_dependencies") or [],
        "narrative_generation_status": status,
        "selection_rationale": sel.get("selection_rationale") or "",
        "confidence": sel.get("confidence") or 0.0,
        "review_status": "REVIEW_REQUIRED" if sel.get("human_review_required") else "UNREVIEWED",
        "validation_status": "PASS" if selected or status == "NOT_AVAILABLE" else "REVIEW_REQUIRED",
        "model_version": model_version,
        "prompt_version": prompt_version,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "claims": [],
    }
