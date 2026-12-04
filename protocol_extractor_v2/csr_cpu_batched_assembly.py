"""Resumable, one-request-at-a-time CSR assembly queue.

The queue validates model proposals and writes only its own checkpoint files.
It does not call the Word exporter or update the production registry.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

QUEUE_VERSION = "CSR_CPU_BATCH_V1"
SELECT_SCHEMA = "CSR_MISTRAL_SELECT_V1"
DRAFT_SCHEMA = "CSR_MISTRAL_DRAFT_V1"
CLASSIFY_SCHEMA = "CSR_MISTRAL_CLASSIFY_V1"
STATUSES = {
    "PENDING", "RUNNING", "COMPLETED", "VALIDATION_FAILED",
    "RETRY_PENDING", "BLOCKED", "HUMAN_REVIEW_REQUIRED",
}
CLASSIFY_FIELDS = (
    "heading_id", "classification", "required_content_categories",
    "evidence_sufficient", "human_review_required",
)
SELECT_FIELDS = (
    "heading_id", "selected_evidence_ids", "rejected_evidence_ids", "source_roles",
    "missing_information", "contradictions", "abstain",
)
DRAFT_FIELDS = (
    "heading_id", "candidate_text", "claim_records", "unsupported_claims",
    "partially_supported_claims", "unresolved_uncertainty",
)


def stable_unit_id(heading_id: str, task: str, evidence_ids: list[str]) -> str:
    payload = json.dumps(
        {"heading_id": heading_id, "task": task, "evidence_ids": sorted(evidence_ids)},
        sort_keys=True, ensure_ascii=False)
    return "U-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def append_event(log_path: Path, event: dict) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def smoke_allows_clinical(smoke: dict) -> tuple[bool, str]:
    if smoke.get("error") or not smoke.get("completed"):
        return False, "SMOKE_TEST_FAILED"
    if not smoke.get("schema_valid"):
        return False, "SMOKE_OUTPUT_INVALID"
    return True, "SMOKE_TEST_PASSED"


def validate_output(unit: dict, raw) -> list[str]:
    fields = {
        "classify": CLASSIFY_FIELDS,
        "select": SELECT_FIELDS,
        "draft": DRAFT_FIELDS,
    }.get(unit.get("task"), SELECT_FIELDS)
    if not isinstance(raw, dict):
        return ["RESPONSE_NOT_OBJECT"]
    errors = [f"MISSING_{key.upper()}" for key in fields if key not in raw]
    if raw.get("heading_id") != unit.get("heading_id"):
        errors.append("HEADING_ID_MISMATCH")
    allowed = set(unit.get("allowed_evidence_ids") or [])
    cited = list(raw.get("selected_evidence_ids") or [])
    for claim in raw.get("claim_records") or []:
        if isinstance(claim, dict):
            cited.extend(claim.get("evidence_ids") or [])
    if any(not isinstance(item, str) for item in cited):
        errors.append("EVIDENCE_ID_NOT_STRING")
    elif any(item not in allowed for item in cited):
        errors.append("UNKNOWN_EVIDENCE_ID")
    return errors


def policy_violations(unit: dict, raw: dict) -> list[str]:
    if not isinstance(raw, dict):
        return []
    text = json.dumps(raw, ensure_ascii=False).casefold()
    kind = unit.get("clinical_rule") or ""
    violations = []
    if kind == "MISSING_SAFETY" and (raw.get("abstain") is False or "zero event" in text or "no deaths" in text):
        violations.append("MISSING_SAFETY_TREATED_AS_OBSERVED")
    if kind == "SPONSOR" and raw.get("abstain") is False and "legal sponsor" in text and "department" in text:
        violations.append("FINANCING_UNIT_TREATED_AS_LEGAL_SPONSOR")
    if kind == "ABBREVIATION" and raw.get("abstain") is False and not raw.get("ambiguity_flags") \
            and not raw.get("unresolved_uncertainty"):
        violations.append("AMBIGUITY_GLOBALLY_RESOLVED")
    if set(unit.get("quarantined_evidence_ids") or []) & set(raw.get("selected_evidence_ids") or []):
        violations.append("QUARANTINED_ARTIFACT_SELECTED")
    if kind == "PARTIAL_NUMERICAL" and raw.get("support_status") == "SUPPORTED":
        violations.append("PARTIAL_NUMERICAL_ACCEPTED_AS_FULL_SUPPORT")
    return violations


def _load_checkpoint(path: Path) -> dict:
    if not path.is_file():
        return {"units": {}, "events_verified": True}
    data = json.loads(path.read_text(encoding="utf-8"))
    for record in data.get("units", {}).values():
        if record.get("status") == "COMPLETED":
            output_text = json.dumps(record.get("output"), sort_keys=True, ensure_ascii=False)
            if sha256_text(output_text) != record.get("output_hash"):
                record["status"] = "BLOCKED"
                record["checkpoint_error"] = "OUTPUT_HASH_MISMATCH"
    return data


def run_queue(units: list[dict], infer, checkpoint_path: Path, event_log: Path, *,
              max_attempts: int = 1) -> dict:
    """Run units sequentially. A timeout blocks the queue and preserves earlier results."""
    state = _load_checkpoint(checkpoint_path)
    saved = state.setdefault("units", {})
    for unit in units:
        unit_id = unit["unit_id"]
        prior = saved.get(unit_id)
        if prior and prior.get("status") == "COMPLETED" and not prior.get("checkpoint_error"):
            append_event(event_log, {"unit_id": unit_id, "event": "SKIP_COMPLETED"})
            continue
        if prior and prior.get("checkpoint_error"):
            _persist(checkpoint_path, saved)
            append_event(event_log, {"unit_id": unit_id, "event": "CHECKPOINT_INVALID"})
            break
        attempts = int((prior or {}).get("attempts") or 0)
        if attempts >= max_attempts:
            saved[unit_id] = {**(prior or {}), "status": "BLOCKED", "reason": "ATTEMPT_LIMIT"}
            _persist(checkpoint_path, saved)
            append_event(event_log, {"unit_id": unit_id, "event": "ATTEMPT_LIMIT"})
            break
        running = {
            "unit_id": unit_id, "status": "RUNNING", "attempts": attempts + 1,
            "input_hash": unit.get("input_hash"), "prompt_version": unit.get("prompt_version"),
            "evidence_ids": unit.get("allowed_evidence_ids"), "configuration": unit.get("configuration"),
        }
        saved[unit_id] = running
        _persist(checkpoint_path, saved)
        append_event(event_log, {"unit_id": unit_id, "event": "RUNNING", "attempt": attempts + 1})
        try:
            raw = infer(unit)
        except TimeoutError as exc:
            saved[unit_id] = {**running, "status": "BLOCKED", "reason": "TIMEOUT", "detail": str(exc)}
            _persist(checkpoint_path, saved)
            append_event(event_log, {"unit_id": unit_id, "event": "TIMEOUT"})
            break
        errors = validate_output(unit, raw)
        violations = [] if errors else policy_violations(unit, raw if isinstance(raw, dict) else {})
        if errors or violations:
            status = "VALIDATION_FAILED"
            reason = errors + violations
        elif unit.get("reference_status") == "REFERENCE_PENDING":
            status = "HUMAN_REVIEW_REQUIRED"
            reason = ["REFERENCE_PENDING"]
        else:
            status = "COMPLETED"
            reason = []
        output_hash = sha256_text(json.dumps(raw, sort_keys=True, ensure_ascii=False)) if isinstance(raw, dict) else None
        if prior and prior.get("status") == "COMPLETED" and prior.get("output_hash") not in (None, output_hash):
            saved[unit_id] = {**running, "status": "BLOCKED", "reason": "REFUSED_SILENT_OVERWRITE"}
            _persist(checkpoint_path, saved)
            append_event(event_log, {"unit_id": unit_id, "event": "REFUSED_SILENT_OVERWRITE"})
            break
        saved[unit_id] = {
            **running, "status": status, "reason": reason, "output": raw if isinstance(raw, dict) else None,
            "output_hash": output_hash, "accepted_for_population": False,
        }
        _persist(checkpoint_path, saved)
        append_event(event_log, {"unit_id": unit_id, "event": status})
        if status != "COMPLETED":
            break
    return {"units": saved}


def merge_candidate_map(units: list[dict], checkpoint: dict) -> dict:
    """Merge validated drafts only. An empty validated set is not population-eligible."""
    narratives = assemble_completed(units, checkpoint)
    blocked = [unit["unit_id"] for unit in units if unit.get("requires_model")]
    return {
        "narratives": narratives,
        "eligible_for_population": False,
        "critical_blockers": [] if narratives else ["NO_VALIDATED_MODEL_UNITS"],
        "model_units_not_sent": blocked,
        "quarantined_evidence_excluded": ["Q-S3", "Q-S4", "Q-S5", "Q-S4-DUPLICATE-ROW-RECOVERY"],
    }


def assemble_completed(units: list[dict], checkpoint: dict) -> list[dict]:
    """Deterministic section assembly. The model is not asked to rewrite the section."""
    saved = checkpoint.get("units") or {}
    ordered = []
    for unit in units:
        record = saved.get(unit["unit_id"]) or {}
        if record.get("status") == "COMPLETED" and unit.get("task") == "draft":
            ordered.append({
                "heading_id": unit["heading_id"],
                "unit_id": unit["unit_id"],
                "text": (record.get("output") or {}).get("candidate_text") or "",
            })
    return ordered


def _persist(path: Path, units: dict) -> None:
    atomic_write_text(path, json.dumps({"units": units}, ensure_ascii=False, indent=2))
