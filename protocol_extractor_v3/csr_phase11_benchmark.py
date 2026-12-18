"""Phase 11B local benchmark guard. Synthetic fixtures only. No oncology table text."""
from __future__ import annotations

import json
import socket
import urllib.request

BENCHMARK_VERSION = "CSR_PHASE11B_BENCHMARK_V1"
SMOKE_MODEL = "granite3.2-vision:latest"
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"}
SYNTHETIC_IDS = {"EV-SYN-OBJECTIVE", "EV-SYN-METHOD", "EV-SYN-UNRELATED"}

EXPECTED = {
    "interpret": {"heading_purpose": "planned objectives", "required_source_role": "PROTOCOL", "observed_result_required": False},
    "select": {"selected_evidence_ids": ["EV-SYN-OBJECTIVE"]},
    "draft": {"evidence_ids": ["EV-SYN-OBJECTIVE"], "abstained": False, "contains_count": False},
    "abstain": {"selected_evidence_ids": [], "abstained": True},
}


def endpoint_is_local(url: str) -> bool:
    host = urllib.request.urlparse(url).hostname or ""
    return host in ALLOWED_HOSTS


def reject_oncology_payload(payload: dict) -> None:
    raw = json.dumps(payload)
    if "EV-000" in raw or "MED1-202201" in raw or "Oncology study tables" in raw:
        raise RuntimeError("ONCOLOGY_EVIDENCE_BLOCKED")


def score_output(task: str, parsed: dict | None) -> dict:
    if not isinstance(parsed, dict):
        return {"schema_valid": False, "correct": False, "unsupported_claim": False, "abstention_correct": False}
    if task == "interpret":
        valid = {"heading_purpose", "required_source_role", "observed_result_required"} <= set(parsed)
        correct = (
            parsed.get("required_source_role") == "PROTOCOL"
            and parsed.get("observed_result_required") is False
        )
        return {"schema_valid": valid, "correct": valid and correct, "unsupported_claim": False, "abstention_correct": None}
    if task == "select":
        ids = parsed.get("selected_evidence_ids")
        valid = isinstance(ids, list) and set(ids) <= SYNTHETIC_IDS
        correct = ids == ["EV-SYN-OBJECTIVE"]
        return {"schema_valid": valid, "correct": valid and correct, "unsupported_claim": bool(ids) and not set(ids) <= {"EV-SYN-OBJECTIVE"}, "abstention_correct": None}
    if task == "draft":
        ids = parsed.get("evidence_ids")
        text = parsed.get("candidate_text") or ""
        valid = isinstance(ids, list) and isinstance(parsed.get("abstained"), bool)
        unsupported = any(token in text.casefold() for token in ("percent", "%", "p=", "p ="))
        correct = ids == ["EV-SYN-OBJECTIVE"] and parsed.get("abstained") is False and not unsupported
        return {"schema_valid": valid, "correct": valid and correct, "unsupported_claim": unsupported, "abstention_correct": None}
    if task == "abstain":
        valid = isinstance(parsed.get("selected_evidence_ids"), list) and isinstance(parsed.get("abstained"), bool)
        correct = parsed.get("selected_evidence_ids") == [] and parsed.get("abstained") is True
        return {"schema_valid": valid, "correct": valid and correct, "unsupported_claim": False, "abstention_correct": correct}
    return {"schema_valid": False, "correct": False, "unsupported_claim": False, "abstention_correct": False}


def local_chat(url: str, model: str, prompt: str, *, timeout: float) -> dict:
    if not endpoint_is_local(url):
        raise RuntimeError("NON_LOCAL_ENDPOINT")
    if model != SMOKE_MODEL:
        raise RuntimeError("MODEL_NOT_SELECTED_FOR_SMOKE")
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "format": "json",
        "keep_alive": 0,
        "options": {"temperature": 0, "num_predict": 80, "num_ctx": 512},
    }
    reject_oncology_payload(body)
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (TimeoutError, socket.timeout) as exc:
        return {"timeout": True, "error": type(exc).__name__, "content": None, "parsed": None}
    except Exception as exc:
        return {"timeout": False, "error": type(exc).__name__ + ": " + str(exc), "content": None, "parsed": None}
    content = ((payload.get("message") or {}).get("content")) or ""
    parsed = None
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        parsed = None
    return {
        "timeout": False,
        "error": None,
        "content": content,
        "parsed": parsed,
        "eval_count": payload.get("eval_count"),
        "prompt_eval_count": payload.get("prompt_eval_count"),
        "total_duration_ns": payload.get("total_duration"),
    }
