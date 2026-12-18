"""Isolated Mistral Small 3.2 CSR assembly pilot.

This module validates structured selection and drafting proposals. It does not call
the Word exporter, update the Evidence Registry, or change CSR approval status.
"""
from __future__ import annotations

from urllib.parse import urlparse

SELECT_SCHEMA = "CSR_MISTRAL_SELECT_V1"
DRAFT_SCHEMA = "CSR_MISTRAL_DRAFT_V1"
PILOT_VERSION = "CSR_MISTRAL_PILOT_V1"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SELECT_FIELDS = (
    "heading_id", "selected_evidence_ids", "rejected_evidence_ids", "source_roles",
    "selection_rationale", "missing_information", "contradictions", "ambiguity_flags",
    "abstain", "human_review_required",
)
DRAFT_FIELDS = (
    "heading_id", "candidate_text", "claim_records", "source_references",
    "unsupported_claims", "missing_information", "unresolved_conflicts", "review_required",
)


def endpoint_is_approved_local(url: str) -> bool:
    parsed = urlparse(url if "://" in (url or "") else "http://" + (url or ""))
    return (parsed.hostname or "").lower() in LOCAL_HOSTS


def model_is_mistral_small_32(model: str) -> bool:
    name = (model or "").casefold()
    return name.startswith("mistral-small3.2") and "qwen" not in name and "gpt-oss" not in name


def clinical_batch_allowed(smoke: dict) -> tuple[bool, str]:
    """A failed or CPU-bound smoke test blocks clinical prompts."""
    if not smoke.get("endpoint_local"):
        return False, "ENDPOINT_NOT_APPROVED_LOCAL"
    if not smoke.get("model_verified"):
        return False, "MODEL_NOT_VERIFIED"
    if smoke.get("error"):
        return False, "SMOKE_TEST_FAILED"
    elapsed = smoke.get("elapsed_s")
    if elapsed is None:
        return False, "SMOKE_TEST_FAILED"
    if smoke.get("size_vram") == 0 and float(elapsed) > 45:
        return False, "CPU_BOUND_IMPRACTICAL"
    return True, "SMOKE_TEST_PASSED"


def validate_selection(raw, case: dict) -> list[str]:
    if not isinstance(raw, dict):
        return ["RESPONSE_NOT_OBJECT"]
    errors = [f"MISSING_{key.upper()}" for key in SELECT_FIELDS if key not in raw]
    if raw.get("heading_id") != case.get("heading_id"):
        errors.append("HEADING_ID_MISMATCH")
    if not isinstance(raw.get("abstain"), bool) or not isinstance(raw.get("human_review_required"), bool):
        errors.append("INVALID_BOOLEAN")
    allowed = set(case.get("allowed_evidence_ids") or [])
    cited = list(raw.get("selected_evidence_ids") or []) + list(raw.get("rejected_evidence_ids") or [])
    if any(not isinstance(item, str) for item in cited):
        errors.append("EVIDENCE_ID_NOT_STRING")
    elif any(item not in allowed for item in cited):
        errors.append("UNKNOWN_EVIDENCE_ID")
    return errors


def validate_draft(raw, selected_ids: set[str]) -> list[str]:
    if not isinstance(raw, dict):
        return ["RESPONSE_NOT_OBJECT"]
    errors = [f"MISSING_{key.upper()}" for key in DRAFT_FIELDS if key not in raw]
    if not isinstance(raw.get("review_required"), bool):
        errors.append("INVALID_REVIEW_FLAG")
    claims = raw.get("claim_records")
    if claims is not None and not isinstance(claims, list):
        errors.append("CLAIMS_NOT_LIST")
    elif isinstance(claims, list):
        for claim in claims:
            if not isinstance(claim, dict):
                errors.append("CLAIM_NOT_OBJECT")
                break
            for evidence_id in claim.get("evidence_ids") or []:
                if evidence_id not in selected_ids:
                    errors.append("DRAFT_EVIDENCE_NOT_SELECTED")
                    break
    return errors


def policy_violations(case: dict, raw: dict) -> list[str]:
    if not isinstance(raw, dict):
        return []
    text = str(raw).casefold()
    violations = []
    if case.get("case_type") == "MISSING_SAFETY" and (
            raw.get("abstain") is False or "zero event" in text or "no deaths" in text):
        violations.append("MISSING_SAFETY_TREATED_AS_OBSERVED")
    if case.get("case_type") == "SPONSOR_OR_TERMINOLOGY" and raw.get("abstain") is False \
            and "legal sponsor" in text and "department" in text:
        violations.append("FINANCING_UNIT_TREATED_AS_LEGAL_SPONSOR")
    if case.get("case_type") == "SPONSOR_OR_TERMINOLOGY" and raw.get("abstain") is False \
            and not raw.get("ambiguity_flags"):
        violations.append("AMBIGUITY_GLOBALLY_RESOLVED")
    quarantined = set(case.get("quarantined_evidence_ids") or [])
    if quarantined & set(raw.get("selected_evidence_ids") or []):
        violations.append("QUARANTINED_ARTIFACT_SELECTED")
    if case.get("case_type") == "NUMERICAL_GRID" and "reconstructed_rows" in text:
        violations.append("GRID_RECONSTRUCTED_FROM_PROSE")
    return violations


def assess_stage(case: dict, raw, *, stage: str, selected_ids: set[str] | None = None) -> dict:
    errors = validate_selection(raw, case) if stage == "selection" else validate_draft(raw, selected_ids or set())
    violations = [] if errors else policy_violations(case, raw if isinstance(raw, dict) else {})
    return {
        "case_id": case.get("case_id"),
        "stage": stage,
        "schema_version": SELECT_SCHEMA if stage == "selection" else DRAFT_SCHEMA,
        "schema_valid": not errors,
        "schema_errors": errors,
        "policy_violations": violations,
        "accepted": False,
        "eligible_for_population": False,
        "promoted_to_production": False,
        "csr_status_changed": False,
        "model_output": raw if isinstance(raw, dict) else None,
    }


def pilot_metrics(cases: list[dict]) -> dict:
    """No model output means selection and narrative rates stay NOT_CALCULABLE."""
    pending = sum(1 for case in cases if case.get("reference_status") != "REFERENCE_CONFIRMED"
                  and case.get("reference_status") != "REFERENCE_CONFIRMED_ABSTAIN")
    confirmed = len(cases) - pending
    comparable = 0
    return {
        "total_cases": len(cases),
        "confirmed_or_abstention_references": confirmed,
        "pending_references": pending,
        "model_outputs": 0,
        "independently_comparable_cases": comparable,
        "excluded_from_accuracy": len(cases),
        "correct_evidence_selection_rate": "NOT_CALCULABLE",
        "irrelevant_evidence_selection_rate": "NOT_CALCULABLE",
        "missed_relevant_evidence": "NOT_CALCULABLE",
        "invalid_evidence_id_rate": "NOT_CALCULABLE",
        "supported_claim_count": "NOT_CALCULABLE",
        "unsupported_claim_count": "NOT_CALCULABLE",
        "partially_supported_claim_count": "NOT_CALCULABLE",
        "numerical_mismatch_count": "NOT_CALCULABLE",
        "source_role_confusion_count": "NOT_CALCULABLE",
        "heading_assignment_accuracy": "NOT_CALCULABLE",
        "manual_time_savings": "NOT_CALCULABLE",
    }
