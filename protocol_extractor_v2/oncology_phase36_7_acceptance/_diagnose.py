"""Read-only Phase 36.7 diagnosis. Does not call extract_pdf or a model."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
SRC36 = ROOT / "oncology_phase36_6_acceptance"
sys.path.insert(0, str(ROOT))

from study_package_gate import assess_package, canonical_fingerprint, classify_document
from types import SimpleNamespace


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "MISSING"


def _page_kind(page) -> dict:
    text = (page.get_text() or "").strip()
    w, h = page.rect.width, page.rect.height
    img_area = 0.0
    for img in page.get_images(full=True):
        for rect in page.get_image_rects(img[0]):
            img_area += max(0.0, rect.width * rect.height) / max(1.0, w * h)
    img_area = min(1.0, img_area)
    drawings = len(page.get_drawings())
    if not text and img_area < 0.02 and drawings < 3:
        kind = "blank"
    elif img_area > 0.55 and len(text) < 100:
        kind = "scanned"
    elif img_area > 0.10 and len(text) > 100:
        kind = "hybrid"
    elif len(text) > 60:
        kind = "native"
    else:
        kind = "hybrid" if drawings > 8 else "scanned"
    return {"chars": len(text), "image_area": round(img_area, 3), "drawings": drawings, "kind": kind}


def _hits(path: Path, needles: tuple[str, ...]) -> list[dict]:
    doc = fitz.open(path)
    found = []
    for index, page in enumerate(doc, start=1):
        text = page.get_text() or ""
        low = text.casefold()
        matched = [item for item in needles if item.casefold() in low]
        if matched:
            line = next((ln.strip() for ln in text.splitlines() if any(n.casefold() in ln.casefold() for n in matched)), "")
            found.append({"page": index, "matched": matched, "line": line[:180]})
    doc.close()
    return found


def _result(path: Path):
    data = path.read_bytes()
    doc = fitz.open(stream=data, filetype="pdf")
    pages = []
    for index, page in enumerate(doc, start=1):
        pages.append(SimpleNamespace(number=index, regions=[SimpleNamespace(text=page.get_text() or "")]))
    doc.close()
    return SimpleNamespace(document_id=path.name, filename=path.name, pages=pages, pdf_bytes=data, page_count=len(pages))


def main() -> None:
    files = {
        "protocol": SRC36 / "sources" / "coronary artery disease.pdf",
        "tlf": SRC36 / "sources" / "Tables and figures.pdf",
        "sap": SRC36 / "sources" / "SAP_002(Common Warts).pdf",
    }
    db = SRC36 / "pipeline_library" / "pip.sqlite"
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    docs = [dict(zip(["id", "filename", "status", "pages", "coverage", "dtype"], row)) for row in con.execute(
        "select id, filename, status, page_count, coverage_pct, document_type from documents")]
    kinds = [dict(zip(["page", "kind", "detail"], row)) for row in con.execute(
        "select page_number, kind, coverage_detail from pages order by page_number")]
    agents = [list(row) for row in con.execute(
        "select extracting_agent, status, count(*) from regions group by extracting_agent, status")]
    ocr = [dict(zip(["page", "status", "notes"], row)) for row in con.execute(
        "select p.page_number, r.status, r.notes from regions r join pages p on p.id=r.page_id where r.extracting_agent='OCRConsensus'")]
    con.close()

    profile = []
    for kind, path in files.items():
        doc = fitz.open(path)
        classified = [_page_kind(page) for page in doc]
        counts = {}
        for item in classified:
            counts[item["kind"]] = counts.get(item["kind"], 0) + 1
        profile.append({
            "role": kind,
            "filename": path.name,
            "sha256": _sha(path),
            "bytes": path.stat().st_size,
            "pages": doc.page_count,
            "text_layer_kinds": counts,
            "non_native_pages": [
                {"page": i + 1, **item} for i, item in enumerate(classified) if item["kind"] != "native"
            ],
        })
        doc.close()

    results = {role: _result(path) for role, path in files.items()}
    docs_pkg = [
        {"kind": "protocol", "name": files["protocol"].name, "result": results["protocol"]},
        {"kind": "tlf", "name": files["tlf"].name, "result": results["tlf"]},
        {"kind": "sap", "name": files["sap"].name, "result": results["sap"]},
    ]
    assessment = assess_package(docs_pkg, required_types=("sap", "tlf"))
    canon = canonical_fingerprint(results["protocol"])
    identity_hits = {
        "protocol_elca": _hits(files["protocol"], ("ELCA-1016", "ELCA - 1016", "Spectranetics", "Study Protocol Number")),
        "tlf_identity": _hits(files["tlf"], ("ELCA", "Moraleda", "supplement", "doi", "warts")),
        "sap_identity": _hits(files["sap"], ("ELCA", "A-101", "wart", "protocol number", "study number")),
    }
    payload = {
        "pip_bridge_sha256": _sha(ROOT / "pip_bridge.py"),
        "documents_in_partial_db": docs,
        "stored_page_kinds": kinds,
        "stored_agents": agents,
        "ocr_regions": ocr,
        "source_profile": profile,
        "canonical_study_id": canon.get("study_id"),
        "canonical_sponsor_field": canon.get("sponsor"),
        "package_status": assessment.package_status,
        "can_generate": assessment.can_generate(),
        "quarantine": assessment.quarantine,
        "classified": [item.row() for item in assessment.documents],
        "identity_hits": {key: value[:12] for key, value in identity_hits.items()},
        "identity_hit_counts": {key: len(value) for key, value in identity_hits.items()},
    }
    (OUT / "_diagnosis.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(json.dumps({
        "pip": payload["pip_bridge_sha256"],
        "db": docs,
        "ocr": ocr,
        "package": assessment.package_status,
        "can_generate": assessment.can_generate(),
        "classified": [(d.filename, d.identity_status, d.identity_reasons) for d in assessment.documents],
        "non_native": [(item["filename"], item["non_native_pages"]) for item in profile],
        "hits": payload["identity_hit_counts"],
        "sponsor_field": canon.get("sponsor"),
        "protocol_hits": identity_hits["protocol_elca"][:4],
        "tlf_hits": identity_hits["tlf_identity"][:4],
        "sap_hits": identity_hits["sap_identity"][:6],
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
