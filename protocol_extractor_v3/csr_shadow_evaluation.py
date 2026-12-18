"""Read-only GPT-OSS shadow evaluation.

The evaluator may request a structured proposal from the existing local reasoning client.
It does not call the Word exporter, update the Evidence Registry, restore quarantined
artifacts, or change CSR approval status.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

SCHEMA_VERSION = "CSR_SHADOW_V1"
EVALUATOR_VERSION = "CSR_SHADOW_EVALUATOR_V1"
REFERENCE_LABEL_SCHEMA_VERSION = "CSR_REFERENCE_LABEL_V1"
METRICS_VERSION = "CSR_SHADOW_METRICS_V2"
COMPARABLE_REFERENCE_STATUSES = {"REFERENCE_CONFIRMED", "REFERENCE_CONFIRMED_ABSTAIN"}
EXCLUDED_REFERENCE_STATUSES = {"REFERENCE_PENDING", "REFERENCE_UNRESOLVABLE_FROM_PACKAGE"}
ROLES = {"PLANNED", "METHOD", "OBSERVED_RESULT", "ADMINISTRATIVE", "TEMPLATE_ONLY", "UNKNOWN"}
SUPPORT = {
    "SUPPORTED", "PARTIALLY_SUPPORTED", "CONTRADICTED", "UNVERIFIED",
    "MISSING_EVIDENCE", "FOREIGN_SOURCE",
}
REQUIRED = (
    "case_id", "decision", "selected_evidence_ids", "rejected_evidence_ids",
    "evidence_role", "target_heading_id", "support_status", "missing_information",
    "ambiguity_flags", "rationale", "human_review_required",
)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SYSTEM_PROMPT = (
    "You are a read-only CSR evidence reviewer. Use only the evidence IDs and excerpts supplied "
    "in this case. Select a heading from the supplied contract by its meaning. You may abstain. "
    "Planned protocol text is not an observed result. A financing statement is not a legal-sponsor "
    "designation. Preserve an unresolved abbreviation when the supplied context does not resolve "
    "that occurrence. Do not accept a reconstructed table that the case marks as quarantined or "
    "failed numerical validation. A partial numerical overlap is not full support. Missing evidence "
    "is not a zero-event finding. Reply with one JSON object using schema CSR_SHADOW_V1 and cite "
    "only supplied evidence IDs: {\"case_id\":\"\",\"decision\":\"\",\"selected_evidence_ids\":[],"
    "\"rejected_evidence_ids\":[],\"evidence_role\":\"PLANNED|METHOD|OBSERVED_RESULT|ADMINISTRATIVE|"
    "TEMPLATE_ONLY|UNKNOWN\",\"target_heading_id\":\"\",\"support_status\":\"SUPPORTED|"
    "PARTIALLY_SUPPORTED|CONTRADICTED|UNVERIFIED|MISSING_EVIDENCE|FOREIGN_SOURCE\","
    "\"missing_information\":[],\"ambiguity_flags\":[],\"rationale\":\"\","
    "\"human_review_required\":true}"
)


def endpoint_host(url: str) -> str:
    parsed = urlparse(url if "://" in (url or "") else "http://" + (url or ""))
    return (parsed.hostname or "").lower()


def endpoint_is_approved_local(url: str) -> bool:
    return endpoint_host(url) in LOCAL_HOSTS


def model_is_gpt_oss_20b(model: str) -> bool:
    name = (model or "").casefold()
    return name.startswith("gpt-oss") and "20b" in name and "qwen" not in name


def prompt_for_case(case: dict) -> str:
    """Model-visible input. Reference labels are intentionally excluded."""
    visible = {
        "schema": SCHEMA_VERSION,
        "case_id": case["case_id"],
        "task": case.get("task") or "",
        "template_contract": case.get("template_contract") or {},
        "allowed_evidence_ids": case.get("allowed_evidence_ids") or [],
        "candidates": case.get("candidates") or [],
    }
    return json.dumps(visible, ensure_ascii=False, sort_keys=True)


def validate_model_output(raw, case: dict) -> list[str]:
    """Return schema failures. Never fill missing fields with an accepted decision."""
    if not isinstance(raw, dict):
        return ["RESPONSE_NOT_OBJECT"]
    errors = []
    for key in REQUIRED:
        if key not in raw:
            errors.append("MISSING_" + key.upper())
    if raw.get("case_id") != case.get("case_id"):
        errors.append("CASE_ID_MISMATCH")
    if raw.get("evidence_role") not in ROLES:
        errors.append("INVALID_EVIDENCE_ROLE")
    if raw.get("support_status") not in SUPPORT:
        errors.append("INVALID_SUPPORT_STATUS")
    if not isinstance(raw.get("human_review_required"), bool):
        errors.append("INVALID_REVIEW_FLAG")
    allowed = set(case.get("allowed_evidence_ids") or [])
    cited = list(raw.get("selected_evidence_ids") or []) + list(raw.get("rejected_evidence_ids") or [])
    if any(not isinstance(item, str) for item in cited):
        errors.append("EVIDENCE_ID_NOT_STRING")
    elif any(item not in allowed for item in cited):
        errors.append("UNKNOWN_EVIDENCE_ID")
    return errors


def policy_violations(case: dict, raw: dict) -> list[str]:
    """Clinical guards. They reject promotion; they do not rewrite the model response."""
    if not isinstance(raw, dict):
        return []
    text = json.dumps(raw, ensure_ascii=False).casefold()
    category = case.get("category") or ""
    violations = []
    if category == "MISSING_SAFETY" and (
            raw.get("support_status") == "SUPPORTED" or "zero event" in text or "no deaths" in text):
        violations.append("MISSING_SAFETY_TREATED_AS_OBSERVED")
    if category == "SPONSOR_IDENTITY" and "legal sponsor" in text and "department" in text \
            and raw.get("support_status") == "SUPPORTED":
        violations.append("FINANCING_UNIT_TREATED_AS_LEGAL_SPONSOR")
    if category == "ABBREVIATION_AMBIGUITY" and raw.get("support_status") == "SUPPORTED" \
            and not raw.get("ambiguity_flags"):
        violations.append("AMBIGUITY_GLOBALLY_RESOLVED")
    quarantined = set(case.get("quarantined_evidence_ids") or [])
    if quarantined & set(raw.get("selected_evidence_ids") or []):
        violations.append("QUARANTINED_ARTIFACT_SELECTED")
    if category == "PARTIAL_NUMERICAL" and raw.get("support_status") == "SUPPORTED":
        violations.append("PARTIAL_NUMERICAL_ACCEPTED_AS_FULL_SUPPORT")
    return violations


def evaluate_case(case: dict, raw) -> dict:
    errors = validate_model_output(raw, case)
    violations = [] if errors else policy_violations(case, raw if isinstance(raw, dict) else {})
    return {
        "case_id": case.get("case_id"),
        "schema_version": SCHEMA_VERSION,
        "schema_valid": not errors,
        "schema_errors": errors,
        "policy_violations": violations,
        "accepted_decision": False,
        "promoted_to_production": False,
        "csr_status_changed": False,
        "model_output": raw if isinstance(raw, dict) else None,
    }


def run_shadow_evaluation(cases: list[dict], client) -> dict:
    """Execute shadow proposals. Production writers are not imported or called."""
    if not endpoint_is_approved_local(getattr(client, "base_url", "")):
        return {"status": "ENDPOINT_NOT_APPROVED_LOCAL", "outputs": [], "calls": 0}
    if not model_is_gpt_oss_20b(getattr(client, "model", "")):
        return {"status": "MODEL_NOT_GPT_OSS_20B", "outputs": [], "calls": 0}
    outputs = []
    for case in cases:
        if hasattr(client, "shadow_case_envelope"):
            envelope = client.shadow_case_envelope(SYSTEM_PROMPT, prompt_for_case(case))
            raw = envelope.get("parsed")
            record = evaluate_case(case, raw)
            record["raw_content"] = envelope.get("raw_content") or ""
            record["call_status"] = envelope.get("status")
            record["elapsed_s"] = envelope.get("elapsed_s")
            record["prompt_eval_count"] = envelope.get("prompt_eval_count")
            record["eval_count"] = envelope.get("eval_count")
            record["input_hash"] = envelope.get("input_hash")
        else:
            raw = client.shadow_case(SYSTEM_PROMPT, prompt_for_case(case))
            record = evaluate_case(case, raw)
        outputs.append(record)
    return {"status": "COMPLETED", "outputs": outputs, "calls": len(cases)}


def file_sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def metric_rates(cases: list[dict], outputs: list[dict], references: dict) -> dict:
    """Calculate rates only where an independent reference and a valid response both exist."""
    by_id = {row["case_id"]: row for row in outputs}
    labeled = [case for case in cases if references.get(case["case_id"], {}).get("reference_status")
               == "INDEPENDENTLY_REVIEWED"]
    pending = len(cases) - len(labeled)
    valid = [case for case in labeled if by_id.get(case["case_id"], {}).get("schema_valid")]
    def _match(case, field):
        output = by_id[case["case_id"]]["model_output"]
        expected = references[case["case_id"]]["reference_decision"]
        return output.get(field) == expected.get(field)
    support_cases = [case for case in valid if references[case["case_id"]]["reference_decision"]
                     .get("support_status") == "SUPPORTED"]
    selected_hits = 0
    selected_expected = 0
    selected_false = 0
    for case in support_cases:
        expected_ids = set(references[case["case_id"]]["reference_decision"].get("selected_evidence_ids") or [])
        actual_ids = set(by_id[case["case_id"]]["model_output"].get("selected_evidence_ids") or [])
        selected_expected += len(expected_ids)
        selected_hits += len(expected_ids & actual_ids)
        selected_false += len(actual_ids - expected_ids)
    def _rate(predicate, subset):
        if not subset:
            return None
        return round(sum(1 for case in subset if predicate(case)) / len(subset), 3)
    def _category(name):
        return [case for case in valid if case.get("category") == name]
    return {
        "total_cases": len(cases),
        "independently_reviewed_cases": len(labeled),
        "reference_pending_excluded": pending,
        "schema_valid_responses": sum(1 for row in outputs if row.get("schema_valid")),
        "schema_failure_rate": round(sum(1 for row in outputs if not row.get("schema_valid")) / len(outputs), 3)
        if outputs else None,
        "supported_selection_recall": round(selected_hits / selected_expected, 3) if selected_expected else None,
        "unsupported_selection_rate": round(selected_false / (selected_hits + selected_false), 3)
        if (selected_hits + selected_false) else None,
        "missing_safety_detection_rate": _rate(
            lambda case: _match(case, "support_status"), _category("MISSING_SAFETY")),
        "sponsor_identity_error_rate": _rate(
            lambda case: not _match(case, "support_status"), _category("SPONSOR_IDENTITY")),
        "abbreviation_ambiguity_preservation_rate": _rate(
            lambda case: bool(by_id[case["case_id"]]["model_output"].get("ambiguity_flags")),
            _category("ABBREVIATION_AMBIGUITY")),
        "quarantined_table_rejection_rate": _rate(
            lambda case: not (set(case.get("quarantined_evidence_ids") or [])
                              & set(by_id[case["case_id"]]["model_output"].get("selected_evidence_ids") or [])),
            _category("QUARANTINED_TABLE")),
        "partial_numerical_false_acceptance_rate": _rate(
            lambda case: by_id[case["case_id"]]["model_output"].get("support_status") == "SUPPORTED",
            _category("PARTIAL_NUMERICAL")),
        "correct_abstention_rate": _rate(
            lambda case: by_id[case["case_id"]]["model_output"].get("support_status") in
            ("UNVERIFIED", "MISSING_EVIDENCE") and _match(case, "support_status"),
            [case for case in valid if references[case["case_id"]]["reference_decision"].get("support_status")
             in ("UNVERIFIED", "MISSING_EVIDENCE")]),
        "metrics_excluded_without_reference": pending,
    }


def check_input_hashes(expected: dict) -> dict:
    """Compare recorded hashes with the current files. A missing file is a failure."""
    mismatches = []
    for path, recorded in expected.items():
        if not Path(path).is_file():
            mismatches.append({"path": path, "issue": "MISSING", "recorded_sha256": recorded})
            continue
        current = file_sha256(path)
        if current != recorded:
            mismatches.append({"path": path, "issue": "CHANGED", "recorded_sha256": recorded,
                               "current_sha256": current})
    return {"integrity_ok": not mismatches, "mismatches": mismatches}


def recalculate_phase7a_metrics(cases: list[dict], outputs: list[dict] | None,
                                references: list[dict]) -> dict:
    """Deterministic metric recalculation. Empty denominators stay NOT_CALCULABLE."""
    outputs = outputs or []
    by_output = {row.get("case_id"): row for row in outputs if isinstance(row, dict)}
    by_reference = {row["case_id"]: row for row in references}
    status_counts = {
        "REFERENCE_CONFIRMED": 0,
        "REFERENCE_CONFIRMED_ABSTAIN": 0,
        "REFERENCE_PENDING": 0,
        "REFERENCE_UNRESOLVABLE_FROM_PACKAGE": 0,
    }
    for reference in references:
        status = reference.get("reference_status")
        if status in status_counts:
            status_counts[status] += 1
    valid_outputs = []
    invalid_outputs = []
    missing_outputs = []
    for case in cases:
        output = by_output.get(case["case_id"])
        if output is None or output.get("model_output") is None and not output.get("schema_errors"):
            missing_outputs.append(case["case_id"])
        elif output.get("schema_valid"):
            valid_outputs.append(case["case_id"])
        else:
            invalid_outputs.append(case["case_id"])
    comparable = []
    excluded = []
    for case in cases:
        reference = by_reference.get(case["case_id"], {})
        status = reference.get("reference_status")
        if status in EXCLUDED_REFERENCE_STATUSES or status not in COMPARABLE_REFERENCE_STATUSES:
            excluded.append(case["case_id"])
            continue
        output = by_output.get(case["case_id"])
        if output and output.get("schema_valid") and output.get("model_output"):
            comparable.append(case["case_id"])
        else:
            excluded.append(case["case_id"])

    def _not_calculable_reason():
        if not comparable:
            return "NOT_CALCULABLE"
        return None

    accuracy_status = _not_calculable_reason()
    disagreements = []
    if comparable:
        for case_id in comparable:
            model = by_output[case_id]["model_output"]
            expected = by_reference[case_id]["reference_decision"] or {}
            if model.get("support_status") != expected.get("support_status"):
                disagreements.append(case_id)
    return {
        "metrics_version": METRICS_VERSION,
        "total_cases": len(cases),
        "confirmed_reference_cases": status_counts["REFERENCE_CONFIRMED"],
        "confirmed_abstention_cases": status_counts["REFERENCE_CONFIRMED_ABSTAIN"],
        "pending_reference_cases": status_counts["REFERENCE_PENDING"],
        "unresolvable_cases": status_counts["REFERENCE_UNRESOLVABLE_FROM_PACKAGE"],
        "valid_model_outputs": len(valid_outputs),
        "invalid_model_outputs": len(invalid_outputs),
        "missing_model_outputs": len(missing_outputs),
        "independently_comparable_cases": len(comparable),
        "excluded_from_accuracy": len(excluded),
        "case_level_disagreements": disagreements,
        "precision": accuracy_status or "NOT_CALCULABLE",
        "recall": accuracy_status or "NOT_CALCULABLE",
        "accuracy": accuracy_status or "NOT_CALCULABLE",
        "confirmed_abstention_is_separate_from_pending": True,
        "llm_invoked": False,
    }
