"""Operation trace for one extract_pdf run.

Records whether a stage ran. It does not store prompts, credentials, or
document text.
"""
from __future__ import annotations

import time

_records: list[dict] = []
_started = 0.0
_counts = {
    "gemma_attempted": 0,
    "gemma_completed": 0,
    "gemma_validated": 0,
    "ocr_attempted": 0,
    "ocr_completed": 0,
    "deterministic_json": 0,
    "hosted_refused": 0,
}


def reset() -> None:
    global _started
    _records.clear()
    _started = time.perf_counter()
    for key in _counts:
        _counts[key] = 0


def note(operation: str, status: str, **fields) -> None:
    blocked = {"text", "prompt", "content", "api_key", "password", "secret", "markdown"}
    safe = {key: value for key, value in fields.items() if key not in blocked and not any(part in key.lower() for part in blocked)}
    _records.append({
        "operation": operation,
        "status": status,
        "elapsed_ms": round((time.perf_counter() - _started) * 1000, 1),
        **safe,
    })


def count(name: str, amount: int = 1) -> None:
    if name in _counts:
        _counts[name] += amount


def snapshot() -> dict:
    return {"operations": list(_records), "counts": dict(_counts)}
