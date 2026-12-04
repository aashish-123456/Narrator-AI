"""Text-layer identity check for the oncology pair. No extract_pdf and no model."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_package_readiness as readiness
import study_package_gate as gate

PROTOCOL = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
TABLES = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")


def profile(path: Path) -> dict:
    document = fitz.open(path)
    pages = []
    for number, page in enumerate(document, start=1):
        text = page.get_text("text") or ""
        chars = len(text.strip())
        images = len(page.get_images())
        if chars > 100 and images == 0:
            kind = "native"
        elif chars > 100:
            kind = "hybrid"
        elif chars < 60:
            kind = "scanned_or_blank"
        else:
            kind = "thin_text"
        pages.append({"page": number, "chars": chars, "images": images, "kind": kind})
    sample = "\n".join(page.get_text("text") or "" for page in document)
    document.close()
    counts = {}
    for page in pages:
        counts[page["kind"]] = counts.get(page["kind"], 0) + 1
    return {"file": path.name, "pages": len(pages), "kinds": counts, "text_chars": len(sample), "sample": sample, "page_rows": pages}


def doc(kind: str, path: Path, text: str) -> dict:
    import tests_regression as regression
    # Keep the original bytes so the gate reads the real file, not a rebuilt page.
    import types
    return {
        "kind": kind,
        "name": path.name,
        "result": types.SimpleNamespace(pdf_bytes=path.read_bytes(), pages=[], filename=path.name, text=text),
    }


def main() -> None:
    protocol = profile(PROTOCOL)
    tables = profile(TABLES)
    docs = [doc("protocol", PROTOCOL, protocol["sample"]), doc("tlf", TABLES, tables["sample"])]
    assessment = gate.assess_package(docs, required_types=("sap", "tlf"))
    advisory = gate.assess_package(docs, required_types=("sap",))
    report = readiness.dependency_report(assessment)
    logical = [
        {
            "role": source.logical_role,
            "origin": source.source_origin,
            "pages": [source.page_start, source.page_end],
            "confidence": source.confidence,
            "signals": list(source.signals),
            "study_id": source.study_id,
        }
        for source in assessment.logical_sources
    ]
    documents = [
        {
            "filename": item.filename,
            "source_type": item.source_type,
            "identity_status": item.identity_status,
            "candidates": list(item.study_id_candidates),
            "reasons": list(item.identity_reasons),
        }
        for item in assessment.documents
    ]
    payload = {
        "protocol_pages": protocol["pages"],
        "protocol_kinds": protocol["kinds"],
        "protocol_chars": protocol["text_chars"],
        "tables_pages": tables["pages"],
        "tables_kinds": tables["kinds"],
        "tables_chars": tables["text_chars"],
        "scanned_protocol_pages": [row["page"] for row in protocol["page_rows"] if row["kind"] == "scanned_or_blank"],
        "scanned_table_pages": [row["page"] for row in tables["page_rows"] if row["kind"] == "scanned_or_blank"],
        "canonical_study_id": (assessment.canonical or {}).get("study_id"),
        "canonical_protocol_number": (assessment.canonical or {}).get("protocol_number"),
        "strict_status": assessment.package_status,
        "strict_can_generate": assessment.can_generate()[0],
        "strict_reason": assessment.can_generate()[1],
        "advisory_status": advisory.package_status,
        "advisory_can_generate": advisory.can_generate()[0],
        "dependency": report,
        "logical_sources": logical,
        "documents": documents,
        "quarantine": assessment.quarantine,
        "model_call": False,
        "extract_pdf": False,
        "accepted_for_population": False,
    }
    out = Path(__file__).resolve().parent / "oncology_try.json"
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in payload if key != "dependency"}, indent=2, default=str))
    print("DEPENDENCY", json.dumps(report, default=str))


if __name__ == "__main__":
    main()
