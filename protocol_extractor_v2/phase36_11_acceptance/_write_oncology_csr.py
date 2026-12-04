"""Draft CSR for MED1-202201 from the text layer. No model and no extract_pdf."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
os.environ["CSR_USE_POPULATION_MAP"] = "0"
os.environ["CSR_POST_EXTRACTION_USE_LLM"] = "0"
os.environ["CSR_LLM_ROUTING"] = "local"
os.environ.pop("OLLAMA_API_KEY", None)

import fitz

import csr_assembly
import csr_builder
import csr_export
import csr_sections_56
import csr_synopsis
import study_package_gate as gate

PROTOCOL = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
TABLES = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
OUT = Path(__file__).resolve().parent / "oncology_csr"
OUT.mkdir(parents=True, exist_ok=True)


def result_for(path: Path, document_id: str, raw: bytes | None = None):
    data = path.read_bytes() if raw is None else raw
    return types.SimpleNamespace(
        pdf_bytes=data, pages=[], filename=path.name, document_id=document_id, text="",
    )


def sap_slice(protocol: Path) -> bytes:
    source = fitz.open(protocol)
    piece = fitz.open()
    piece.insert_pdf(source, from_page=51, to_page=64)
    raw = piece.tobytes()
    source.close()
    piece.close()
    return raw


def _markdown(rows: list) -> str:
    cleaned = []
    width = 0
    for row in rows or []:
        cells = [str(cell or "").replace("|", "/").replace("\n", " ").strip() for cell in row]
        if any(cells):
            cleaned.append(cells)
            width = max(width, len(cells))
    if len(cleaned) < 2 or width < 2:
        return ""
    cleaned = [row + [""] * (width - len(row)) for row in cleaned]
    header = "| " + " | ".join(cleaned[0]) + " |"
    rule = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = ["| " + " | ".join(row) + " |" for row in cleaned[1:]]
    return "\n".join([header, rule, *body])


def table_items(path: Path) -> list:
    document = fitz.open(path)
    items = []
    for number, page in enumerate(document, start=1):
        try:
            found = list(page.find_tables().tables)
        except Exception:
            continue
        for index, table in enumerate(found, start=1):
            markdown = _markdown(table.extract() or [])
            if not markdown:
                continue
            items.append(csr_assembly.CSRItem(
                key=f"onc-tlf-p{number}-{index}",
                source="tlf",
                section="14",
                section_name="Tables, Figures and Graphs",
                name=f"Table from {path.name} page {number}",
                markdown=markdown,
                summary="",
                footnote=(
                    "Draft, not approved. Source: "
                    f"{path.name} page {number}. "
                    "No study identifier was printed on this table. "
                    "The file matched the protocol only by the shared supplement DOI."
                ),
            ))
    document.close()
    return items


def main() -> None:
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = template.read_bytes()
    protocol = result_for(PROTOCOL, "oncology-protocol")
    tables = result_for(TABLES, "oncology-tables")
    sap = result_for(PROTOCOL, "oncology-sap", sap_slice(PROTOCOL))
    sap.filename = "embedded-sap-pages-52-65.pdf"
    notes = []
    page = csr_builder.build_csr_title_page(protocol, use_llm=False)
    notes.append("title-page")
    synopsis = csr_synopsis.build_csr_synopsis(protocol, title_page=page, sap_result=sap, use_llm=False)
    notes.append("synopsis")
    objectives = csr_assembly.objectives_content(protocol)
    if objectives is not None and "Draft, not approved." not in (objectives.markdown or ""):
        objectives.markdown = "Draft, not approved.\n\n" + (objectives.markdown or "")
    notes.append("objectives" if objectives is not None else "objectives-absent")
    try:
        soa = csr_assembly.schedule_of_assessments(protocol)
        notes.append("soa" if soa is not None else "soa-absent")
    except Exception as exc:
        soa = None
        notes.append(f"soa-failed:{type(exc).__name__}")
    abbreviations = csr_assembly.abbreviations_table([protocol, sap, tables], use_llm=False)
    notes.append(f"abbreviations:{len(abbreviations)}")
    sap_items = csr_assembly.sap_analysis_items(sap)
    notes.append(f"sap-items:{len(sap_items)}")
    session: dict = {}
    csr_sections_56.populate_sec56_session(session, protocol, page, doc_id=protocol.document_id)
    personnel = {
        key[len("csr_pers_"):]: value
        for key, value in session.items()
        if key.startswith("csr_pers_") and not key.endswith("_in") and isinstance(value, str)
    }
    tlf = table_items(TABLES)
    notes.append(f"tables:{len(tlf)}")
    docs = [
        {"kind": "protocol", "name": PROTOCOL.name, "result": protocol},
        {"kind": "tlf", "name": TABLES.name, "result": tables},
    ]
    assessment = gate.assess_package(docs, required_types=("sap", "tlf"))
    result = csr_export.fill_template(
        str(template), page, tlf, "MED1-202201_draft_csr", str(OUT),
        sap_951=sap_items, sap_doc=sap, abbr_rows=abbreviations, synopsis=synopsis,
        objectives=objectives, soa=soa, sec5_subs=session.get("csr_sec5_subs"),
        personnel=personnel, package_docs=docs,
    )
    after = template.read_bytes()
    pdf = fitz.open(result["pdf"])
    text = "\n".join(item.get_text("text") for item in pdf)
    payload = {
        "study_id": "MED1-202201",
        "package_status": assessment.package_status,
        "can_generate": assessment.can_generate()[0],
        "docx": result.get("docx"),
        "pdf": result.get("pdf"),
        "placed": result.get("placed"),
        "missing": result.get("missing"),
        "build_notes": notes,
        "pdf_pages": pdf.page_count,
        "contains_study_id": "MED1-202201" in text,
        "contains_draft_label": "Draft, not approved." in text,
        "table_count_inserted": len(tlf),
        "page3_chars": 0,
        "page3_included": False,
        "template_unchanged": before == after,
        "template_sha256": hashlib.sha256(after).hexdigest(),
        "model_call": False,
        "extract_pdf": False,
        "accepted_for_population": False,
        "populated": False,
    }
    pdf.close()
    (OUT / "generation.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(json.dumps({
        "pdf": payload["pdf"],
        "pages": payload["pdf_pages"],
        "placed": payload["placed"],
        "notes": notes,
        "study": payload["contains_study_id"],
        "draft": payload["contains_draft_label"],
        "template_unchanged": payload["template_unchanged"],
    }, indent=2))


if __name__ == "__main__":
    main()
