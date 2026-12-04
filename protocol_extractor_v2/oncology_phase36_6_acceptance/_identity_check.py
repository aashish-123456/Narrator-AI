"""Study-package identity for the mixed CAD / TLF / SAP set. No extract_pdf."""
from __future__ import annotations

import json
from pathlib import Path

import fitz

from types import SimpleNamespace

import study_package_gate as gate

OUT = Path(__file__).resolve().parent
SOURCES = {
    "protocol": OUT / "sources" / "coronary artery disease.pdf",
    "tlf": OUT / "sources" / "Tables and figures.pdf",
    "sap": OUT / "sources" / "SAP_002(Common Warts).pdf",
}


def _result(path: Path):
    doc = fitz.open(path)
    pages = []
    for index, page in enumerate(list(doc)[:8], start=1):
        text = page.get_text() or ""
        pages.append(
            SimpleNamespace(
                number=index,
                regions=[SimpleNamespace(text=text)],
            )
        )
    return SimpleNamespace(
        document_id=path.stem,
        filename=path.name,
        status="text_layer_only",
        page_count=doc.page_count,
        pages=pages,
        pdf_bytes=path.read_bytes(),
    )


def main() -> None:
    results = {kind: _result(path) for kind, path in SOURCES.items() if path.exists()}
    proto = results["protocol"]
    canon = gate.canonical_fingerprint(proto)
    classified = []
    for kind, result in results.items():
        fp = gate.classify_document(
            canon,
            result,
            source_type=kind.upper(),
            document_id=result.document_id,
            filename=result.filename,
        )
        classified.append(
            {
                "kind": kind,
                "filename": result.filename,
                "pages": result.page_count,
                "identity_status": fp.identity_status,
                "identity_reasons": list(fp.identity_reasons),
                "mismatched_fields": list(fp.mismatched_fields),
                "study_id_candidates": list(fp.study_id_candidates)[:8],
                "indication": fp.indication,
                "product": fp.product,
                "sponsor": fp.sponsor,
            }
        )
    payload = {
        "method": "text_layer_only_not_extract_pdf",
        "canonical": {key: canon.get(key) for key in ("study_id", "protocol_number", "sponsor", "indication", "phase", "id_cores")},
        "documents": classified,
    }
    (OUT / "MIXED_PACKAGE_IDENTITY.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(json.dumps(payload, indent=2, default=str))


if __name__ == "__main__":
    main()
