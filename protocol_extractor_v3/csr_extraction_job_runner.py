"""Child entry for one supervised extract_pdf call.

The supervisor launches this file. It sets the isolated library environment
before pip_bridge is imported. It does not change extract_pdf.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> int:
    source = Path(os.environ["CSR_SOURCE_PATH"])
    result_path = Path(os.environ["CSR_JOB_RESULT"])
    library = result_path.parent.parent / "pipeline_library"
    library.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = "sqlite:///" + (library / "pip.sqlite").as_posix()
    os.environ["STORAGE_ROOT"] = str(library / "objects")
    os.environ["STORAGE_BACKEND"] = "local"
    os.environ["CSR_LLM_ROUTING"] = "local"
    os.environ.pop("OLLAMA_API_KEY", None)
    root = Path(__file__).resolve().parent
    for site in (
        root / "venv" / "Lib" / "site-packages",
        root.parent / "venv" / "Lib" / "site-packages",
    ):
        if (site / "openai").is_dir():
            sys.path.insert(0, str(site))
            break
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(root.parent / "pip-platform" / "apps" / "api"))
    payload = {
        "state": "EXTRACTION_FAILED",
        "failure_class": "worker_crash",
        "exit_code": 1,
        "coverage_pct": 0,
        "intermediate_text_regions": 0,
        "coverage_validator_ran": False,
        "validation_passed": False,
        "detail": "",
    }
    try:
        from pip_bridge import extract_pdf

        result = extract_pdf(source.read_bytes(), source.name)
        coverage = float(getattr(result, "coverage", 0) or 0)
        status = str(getattr(result, "status", "") or "")
        llm_calls = int((getattr(result, "llm", {}) or {}).get("calls") or 0)
        payload.update({
            "exit_code": 0,
            "coverage_pct": coverage,
            "coverage_validator_ran": status in {"complete", "needs_review"},
            "validation_passed": status == "complete" and coverage > 0,
            "llm_calls": llm_calls,
            "pipeline_status": status,
            "page_count": getattr(result, "page_count", None),
        })
        if status == "complete" and coverage > 0:
            payload["state"] = "COMPLETED"
            payload["failure_class"] = None
        elif status in {"complete", "needs_review"}:
            payload["state"] = "VALIDATION_FAILED"
            payload["failure_class"] = None
            payload["detail"] = "The pipeline finished without complete validated coverage."
        else:
            payload["state"] = "EXTRACTION_FAILED"
            payload["failure_class"] = "worker_crash"
            payload["detail"] = f"Pipeline status {status} is not a completed document."
    except Exception as exc:
        payload["detail"] = f"{type(exc).__name__}: {exc}"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return 0 if payload["state"] == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
