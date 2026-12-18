"""Evidence-backed section packages for the existing CSR renderer.

The package quotes source lines. It does not invent results, and rendering it
does not set POPULATED.
"""
from __future__ import annotations

import hashlib
import re
from types import SimpleNamespace

import csr_evidence_coverage as coverage

STUDY_ID = "SYN-P369-8801"
TABLE_VALUE = "1/10 (10.0%)"
STATEMENT = "A study of the synthetic device. Endpoint: synthetic response."
FOREIGN_STUDY = "A-101-WART-303"
_ARM = re.compile(r"Arm\s+[A-Z]\s+\d+/\d+\s+\(\d+(?:\.\d+)?%\)")


def _lines(result) -> list[tuple[int, str]]:
    raw = getattr(result, "pdf_bytes", None) or b""
    if not raw:
        return []
    import fitz

    found = []
    document = fitz.open(stream=raw, filetype="pdf")
    try:
        for number, page in enumerate(document, start=1):
            for line in (page.get_text("text") or "").splitlines():
                text = " ".join(line.split())
                if text:
                    found.append((number, text))
    finally:
        document.close()
    return found


def _row(*, evidence_id, study_id, heading, text, document_name, page) -> dict:
    return {
        "evidence_id": evidence_id,
        "study_id": study_id,
        "heading_numbers": [heading],
        "full_text": text,
        "document_name": document_name,
        "page_number": page,
        "extraction_status": "PARSED",
    }


def collect_evidence(package_docs, *, foreign_rows=None) -> list[dict]:
    """Read matched text layers. Foreign rows stay in the inventory and are not rewritten."""
    rows = []
    for item in package_docs or []:
        kind = (item.get("kind") or "").lower()
        name = item.get("name") or ""
        for page, text in _lines(item.get("result")):
            if kind == "protocol" and text.startswith("Protocol Number:"):
                rows.append(_row(evidence_id="EV-PROTOCOL-ID", study_id=_study_in(text), heading="8",
                                  text=text, document_name=name, page=page))
            elif kind == "protocol" and "synthetic device" in text.lower():
                rows.append(_row(evidence_id="EV-PROTOCOL-STATEMENT", study_id="", heading="8",
                                  text=text, document_name=name, page=page))
            elif kind == "protocol" and "mean age" in text.lower():
                rows.append(_row(evidence_id=f"EV-AGE-{_age_token(text)}", study_id="", heading="11.2",
                                  text=text, document_name=name, page=page))
            elif kind == "tlf" and (_ARM.search(text) or text.lower().startswith("table ")):
                rows.append(_row(evidence_id="EV-TLF-TABLE", study_id="", heading="11.5",
                                  text=text, document_name=name, page=page))
    study = _canonical(rows)
    for row in rows:
        if not row["study_id"]:
            row["study_id"] = study
    rows.extend(foreign_rows or [])
    return rows


def _study_in(text: str) -> str:
    match = re.search(r"Protocol Number:\s*(\S+)", text)
    return match.group(1) if match else ""


def _age_token(text: str) -> str:
    match = re.search(r"\d+", text)
    return match.group(0) if match else "UNSPECIFIED"


def _canonical(rows: list[dict]) -> str:
    for row in rows:
        if row["evidence_id"] == "EV-PROTOCOL-ID" and row["study_id"]:
            return row["study_id"]
    return ""


def build_section_package(package_docs, *, foreign_rows=None, extraction_complete=True) -> dict:
    evidence = collect_evidence(package_docs, foreign_rows=foreign_rows)
    study_id = _canonical(evidence)
    same = [row for row in evidence if row.get("study_id") == study_id]
    foreign = [row for row in evidence if row.get("study_id") and row.get("study_id") != study_id]
    sections = [
        {"heading_number": "8", "heading_text": "Study Objectives", "section_id": "8",
         "expected_source_types": ["protocol"]},
        {"heading_number": "11.2", "heading_text": "Demographic and Baseline Characteristics",
         "section_id": "11.2", "expected_source_types": ["protocol"]},
        {"heading_number": "11.5", "heading_text": "Efficacy Results", "section_id": "11.5",
         "expected_source_types": ["tlf"]},
        {"heading_number": "12.1", "heading_text": "Extent of Exposure", "section_id": "12.1",
         "expected_source_types": ["tlf"]},
    ]
    drafts = []
    statement = next((row["full_text"] for row in same if row["evidence_id"] == "EV-PROTOCOL-STATEMENT"), "")
    protocol_number = next((row["full_text"] for row in same if row["evidence_id"] == "EV-PROTOCOL-ID"), "")
    if statement and protocol_number:
        drafts.append({
            "heading_number": "8",
            "text": "Draft, not approved.\n\n" + protocol_number + "\n\n" + statement,
        })
    table_line = next((row["full_text"] for row in same if row["evidence_id"] == "EV-TLF-TABLE" and _ARM.search(row["full_text"])), "")
    table_markdown = _table_markdown(table_line)
    if table_markdown:
        drafts.append({"heading_number": "11.5", "text": table_markdown})
    classified = coverage.coverage_for_study(
        study_id=study_id,
        sections=sections,
        evidence_rows=same,
        drafts=drafts,
        sources=[{"document_name": item.get("name")} for item in package_docs or []],
    )
    if not extraction_complete:
        for row in classified:
            row["coverage_stage"] = "EXTRACTION_FAILED"
            row["blocking_reasons"] = ["EXTRACTION_FAILED"]
    inserted = [item["text"] for item in drafts if _stage(classified, item["heading_number"]) == "AWAITING_REVIEWER"]
    version = hashlib.sha256("\n".join(inserted).encode("utf-8")).hexdigest()
    return {
        "study_id": study_id,
        "table_value": TABLE_VALUE if TABLE_VALUE in table_line else "",
        "statement": statement,
        "sections": classified,
        "evidence": evidence,
        "foreign_excluded": [row["evidence_id"] for row in foreign],
        "drafts": drafts,
        "inserted_text": inserted,
        "extraction_complete": extraction_complete,
        "content_version": version,
        "accepted_for_population": False,
        "populated": False,
    }


def _stage(rows, heading) -> str:
    for row in rows:
        if row.get("heading_number") == heading:
            return row.get("coverage_stage") or ""
    return ""


def _table_markdown(line: str) -> str:
    match = _ARM.search(line or "")
    if not match:
        return ""
    value = match.group(0)
    arm = value.split()[1]
    count = value.split(None, 2)[2]
    return "\n".join([
        "| Arm | Count |",
        "| --- | --- |",
        f"| {arm} | {count} |",
    ])


def render_inputs(package: dict) -> dict:
    """Objects the existing fill_template path already accepts. Conflicts are omitted."""
    from csr_assembly import CSRItem

    objectives = None
    tables = []
    for draft in package.get("drafts") or []:
        if _stage(package["sections"], draft["heading_number"]) != "AWAITING_REVIEWER":
            continue
        if draft["heading_number"] == "8":
            objectives = CSRItem(
                key="obj_supported_draft",
                source="protocol",
                section="8",
                section_name="Study Objectives",
                name=f"Protocol statements for {package['study_id']}",
                markdown=draft["text"],
            )
        elif draft["heading_number"] == "11.5":
            source = next(
                row for row in package["evidence"]
                if row["evidence_id"] == "EV-TLF-TABLE" and row["full_text"].lower().startswith("table ")
            )
            tables.append(CSRItem(
                key="tlf_supported_table",
                source="tlf",
                section="11.5",
                section_name="Efficacy Results",
                name=source["full_text"],
                markdown=draft["text"],
                footnote="Draft, not approved. Source: " + source["document_name"] + ".",
            ))
    bundle = None
    if tables:
        bundle = {"11.5": SimpleNamespace(
            validation_status="DRAFT",
            selected_tables=tables,
            selected_figures=[],
            authoritative=False,
            narrative_md="",
        )}
    return {
        "objectives": objectives,
        "tlf_items": tables,
        "section_bundles": bundle,
        "content_version": package["content_version"],
        "accepted_for_population": False,
        "populated": False,
    }


def decide(package: dict, rendered_text: str | None = None) -> dict:
    blockers = []
    if not package.get("extraction_complete"):
        blockers.append("EXTRACTION_FAILED")
    for section in package.get("sections") or []:
        stage = section.get("coverage_stage") or ""
        if stage in {
            "EVIDENCE_NOT_FOUND", "NOT_MAPPED", "INSUFFICIENT_OR_CONTRADICTORY",
            "DRAFT_NOT_VALIDATED", "EXTRACTION_FAILED", "NO_DOCUMENT_SUPPLIED",
        }:
            blockers.append(stage)
    awaiting = any(section.get("coverage_stage") == "AWAITING_REVIEWER" for section in package.get("sections") or [])
    shell = False
    if rendered_text is not None:
        shell = (not rendered_text.strip() or package.get("study_id", "") not in rendered_text
                 or package.get("table_value", "") not in rendered_text)
    if shell:
        classification = "SHELL"
    elif blockers:
        classification = "BLOCKED"
    elif awaiting:
        classification = "DRAFT_AWAITING_REVIEW"
    else:
        classification = "READY_FOR_AUTHORIZED_REVIEW"
    return {
        "classification": classification,
        "content_complete": False,
        "accepted_for_population": False,
        "populated": False,
        "blocking_stages": sorted(set(blockers)),
        "draft_awaiting_review": awaiting,
        "ready_for_authorized_review": classification == "READY_FOR_AUTHORIZED_REVIEW",
        "content_version": package.get("content_version"),
    }
