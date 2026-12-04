"""Isolated intake + extract_pdf for the mixed CAD / TLF / SAP set."""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
PIPE = OUT / "pipeline_library"
LOGS = OUT / "logs"
PIPE.mkdir(parents=True, exist_ok=True)
LOGS.mkdir(parents=True, exist_ok=True)

os.environ["DATABASE_URL"] = "sqlite:///" + (PIPE / "pip.sqlite").as_posix()
os.environ["STORAGE_ROOT"] = str(PIPE / "objects")
os.environ["STORAGE_BACKEND"] = "local"
os.environ["CSR_LLM_ROUTING"] = "local"
os.environ["OLLAMA_LOCAL_URL"] = "http://127.0.0.1:11434"
os.environ.pop("OLLAMA_API_KEY", None)

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

from csr_upload_service import process_upload, public_ingestion, upload_disposition
from pip_bridge import extract_pdf, list_library


JOBS = [
    ("protocol", OUT / "sources" / "coronary artery disease.pdf"),
    ("tlf", OUT / "sources" / "Tables and figures.pdf"),
    ("sap", OUT / "sources" / "SAP_002(Common Warts).pdf"),
]


def _progress(stage: str, frac: float, records: list) -> None:
    records.append({"t": round(time.perf_counter(), 3), "stage": stage, "frac": frac})
    print(f"PROGRESS {stage} {frac:.3f}", flush=True)


def run_one(kind: str, path: Path) -> dict:
    print(f"START {kind} {path.name}", flush=True)
    data = path.read_bytes()
    t0 = time.perf_counter()
    ingested = process_upload(data, path.name, source_type=kind.upper())
    ingest_ms = round((time.perf_counter() - t0) * 1000, 1)
    public = public_ingestion(ingested)
    disposition = upload_disposition(ingested, path.name)
    record = {
        "kind": kind,
        "filename": path.name,
        "bytes": len(data),
        "ingest_ms": ingest_ms,
        "ingestion": public,
        "disposition": disposition,
        "extract_status": "NOT_RUN",
    }
    if disposition != "legacy_extract":
        record["extract_status"] = f"SKIPPED_{disposition}"
        return record
    stages = []
    trace_path = LOGS / f"extract_trace_{kind}.json"
    os.environ["CSR_EXTRACTION_TRACE_PATH"] = str(trace_path)
    t1 = time.perf_counter()
    try:
        result = extract_pdf(data, path.name, lambda stage, frac: _progress(stage, frac, stages))
        record["extract_ms"] = round((time.perf_counter() - t1) * 1000, 1)
        record["extract_status"] = result.status
        record["document_id"] = result.document_id
        record["page_count"] = result.page_count
        record["coverage"] = result.coverage
        record["confidence"] = result.confidence
        record["review_count"] = result.review_count
        record["document_type"] = result.document_type
        record["llm"] = result.llm
        record["cache_reused"] = bool(stages and stages[0].get("stage") == "complete" and len(stages) <= 1)
        record["progress_events"] = stages
        texts = []
        for page in result.pages:
            page_text = "\n".join((r.text or r.description or "") for r in page.regions)
            texts.append({"page": page.number, "kind": page.kind, "chars": len(page_text), "regions": len(page.regions)})
        record["pages"] = texts
        record["extracted_chars"] = sum(item["chars"] for item in texts)
    except Exception as exc:
        record["extract_ms"] = round((time.perf_counter() - t1) * 1000, 1)
        record["extract_status"] = "FAILED"
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["traceback"] = traceback.format_exc()
        record["progress_events"] = stages
    if trace_path.exists():
        record["trace_path"] = str(trace_path)
    return record


def main() -> None:
    reports = []
    for kind, path in JOBS:
        if not path.exists():
            reports.append({"kind": kind, "filename": path.name, "extract_status": "MISSING_SOURCE"})
            continue
        reports.append(run_one(kind, path))
        (OUT / "MIXED_PIPELINE_PARTIAL.json").write_text(json.dumps(reports, indent=2, default=str), encoding="utf-8")
    try:
        library = list_library()
    except Exception as exc:
        library = [{"error": f"{type(exc).__name__}: {exc}"}]
    payload = {
        "library": library,
        "runs": reports,
    }
    (OUT / "MIXED_PIPELINE_RUN.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print("DONE", json.dumps([{"kind": r.get("kind"), "status": r.get("extract_status"), "pages": r.get("page_count"), "ms": r.get("extract_ms")} for r in reports]), flush=True)


if __name__ == "__main__":
    main()
