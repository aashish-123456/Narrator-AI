"""Isolated shadow-section batches. Nothing here is written to the production CSR."""
from __future__ import annotations

import json
from pathlib import Path

REQUIRED_OUTPUT_KEYS = {"status", "candidate_text", "claims"}


def shadow_draft(packet: dict, client) -> dict:
    """Call an injected client. A timeout or bad payload is a failure, not an empty success."""
    try:
        raw = client.draft_packet(packet)
    except TimeoutError as exc:
        return {
            "status": "MODEL_TIMEOUT",
            "candidate_text": "",
            "claims": [],
            "detail": type(exc).__name__,
            "model_invoked": True,
            "accepted_for_population": False,
            "retryable": True,
        }
    if not isinstance(raw, dict) or not REQUIRED_OUTPUT_KEYS.issubset(raw):
        return {
            "status": "MODEL_INVALID",
            "candidate_text": "",
            "claims": [],
            "model_output_type": type(raw).__name__,
            "model_invoked": True,
            "accepted_for_population": False,
            "retryable": True,
        }
    import csr_post_extraction as post
    validation = post.validate_candidate(packet, raw)
    status = "REJECTED" if validation["findings"] else raw.get("status") or "CANDIDATE"
    return {
        "status": status,
        "candidate_text": raw.get("candidate_text") or "",
        "claims": raw.get("claims") or [],
        "table_blocks": raw.get("table_blocks") or [],
        "validation": validation,
        "model_invoked": True,
        "accepted_for_population": False,
        "retryable": False,
    }


def run_batch(sections: list[dict], client, checkpoint_path: Path, *, batch_size: int = 2) -> dict:
    """Resume from a checkpoint. Completed section numbers are not drafted again."""
    completed = {}
    if checkpoint_path.exists():
        completed = {item["heading_number"]: item for item in json.loads(checkpoint_path.read_text(encoding="utf-8")).get("sections") or []}
    calls = 0
    ordered = []
    for section in sections:
        number = section["heading_number"]
        if number in completed:
            ordered.append(completed[number])
            continue
        if calls >= batch_size:
            ordered.append({"heading_number": number, "status": "NOT_STARTED", "accepted_for_population": False})
            continue
        calls += 1
        draft = shadow_draft(section["packet"], client)
        record = {
            "heading_number": number,
            "status": draft["status"],
            "evidence_ids": section.get("evidence_ids") or [],
            "model_name": "injected-shadow-client",
            "model_version": "not-a-production-model",
            "prompt_version": "phase20-shadow-1",
            "accepted_for_population": False,
            "retryable": draft.get("retryable", False),
            "validation_findings": (draft.get("validation") or {}).get("findings") or [],
        }
        if draft["status"] not in {"MODEL_TIMEOUT", "MODEL_INVALID", "REJECTED"}:
            completed[number] = record
        ordered.append(record)
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_path.write_text(json.dumps({"sections": list(completed.values())}, indent=2), encoding="utf-8")
    return {"calls": calls, "sections": ordered, "checkpoint": str(checkpoint_path), "production_csr_updated": False}
