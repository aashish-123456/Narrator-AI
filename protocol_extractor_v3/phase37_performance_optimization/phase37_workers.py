"""Phase 37 — resource-aware worker caps (opt-in; does not change default parallel build)."""
from __future__ import annotations

import os

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _truthy(name: str, default: str = "0") -> bool:
    return (os.environ.get(name, default) or "").strip().lower() in _TRUTHY


def apply_resource_caps() -> dict[str, str]:
    """Conservative caps for 16 GB CPU-only hosts. Enable with ``CSR_RESOURCE_SAFE=1``."""
    if not _truthy("CSR_RESOURCE_SAFE"):
        return {}
    caps = {
        "MAX_PDF_WORKERS": os.environ.get("MAX_PDF_WORKERS", "2"),
        "MAX_OCR_WORKERS": os.environ.get("MAX_OCR_WORKERS", "1"),
        "MAX_EMBEDDING_WORKERS": os.environ.get("MAX_EMBEDDING_WORKERS", "1"),
        "MAX_METADATA_WORKERS": os.environ.get("MAX_METADATA_WORKERS", "2"),
        "MAX_LOCAL_LLM_CONCURRENCY": os.environ.get("MAX_LOCAL_LLM_CONCURRENCY", "1"),
        "MAX_RENDER_WORKERS": os.environ.get("MAX_RENDER_WORKERS", "1"),
    }
    # Map to existing CSR env knobs (no new execution path).
    try:
        tw = int(caps["MAX_METADATA_WORKERS"])
        if not os.environ.get("CSR_TABLE_WORKERS") or int(os.environ.get("CSR_TABLE_WORKERS", "99")) > tw * 6:
            os.environ["CSR_TABLE_WORKERS"] = str(min(12, max(4, tw * 4)))
    except ValueError:
        pass
    try:
        llm_cap = int(caps["MAX_LOCAL_LLM_CONCURRENCY"])
        cur = int(os.environ.get("CSR_LLM_CONCURRENCY", "24") or "24")
        if cur > llm_cap:
            os.environ["CSR_LLM_CONCURRENCY"] = str(llm_cap)
    except ValueError:
        os.environ["CSR_LLM_CONCURRENCY"] = "1"
    return caps


def apply_provider_rate_guard() -> str | None:
    """Lower LLM concurrency when hosted pool 429s are likely (short config win).

    Set ``CSR_PROVIDER_RATE_SAFE=0`` to disable. Does not override an explicit
    ``CSR_LLM_CONCURRENCY`` if it is already <= cap.
    """
    if not _truthy("CSR_PROVIDER_RATE_SAFE", "1"):
        return None
    try:
        cap = int(os.environ.get("CSR_LLM_CONCURRENCY_CAP", "4"))
        cur = int(os.environ.get("CSR_LLM_CONCURRENCY", "24") or "24")
    except ValueError:
        return None
    if cur <= cap:
        return None
    os.environ["CSR_LLM_CONCURRENCY"] = str(cap)
    return str(cap)