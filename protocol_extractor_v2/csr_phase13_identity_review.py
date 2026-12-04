"""Phase 13 source-page identity review. Observations stay separate from decisions.

No model call, no identity promotion, and no write to the evidence store or the CSR.
"""
from __future__ import annotations

import re
from pathlib import Path

import csr_phase12_provenance as phase12

PHASE13_VERSION = "CSR_PHASE13_IDENTITY_REVIEW_V1"
UNASSESSED = "UNASSESSED"
PENDING = "PENDING"
UNRESOLVED_AMBIGUITY = "UNRESOLVED_AMBIGUITY"
INSUFFICIENT_SOURCE_EVIDENCE = "INSUFFICIENT_SOURCE_EVIDENCE"
_IDENTITY_TOKEN = re.compile(r"NCT\d+|MED\d+-\d+|10\.\d{4,}/\S+|CADLY\d*", re.IGNORECASE)


def verify_pdf(pdf_path: Path) -> dict:
    """Stop when the registered file is missing or its hash differs."""
    if not pdf_path.exists():
        return {"ok": False, "reason": "SOURCE_PDF_NOT_FOUND", "path": str(pdf_path), "sha256": None}
    actual = phase12.file_sha256(pdf_path)
    if actual != phase12.REGISTERED_PDF_SHA256:
        return {
            "ok": False,
            "reason": "PDF_HASH_DOES_NOT_MATCH_REGISTER",
            "path": str(pdf_path),
            "sha256": actual,
            "expected_sha256": phase12.REGISTERED_PDF_SHA256,
        }
    return {"ok": True, "reason": "HASH_MATCHED", "path": str(pdf_path), "sha256": actual}


def read_page_text(pdf_path: Path, page_numbers: list[int]) -> dict[int, str]:
    """Read the PDF text layer for quotation. This does not rebuild a table grid."""
    import fitz
    document = fitz.open(pdf_path)
    texts: dict[int, str] = {}
    try:
        for number in page_numbers:
            if not isinstance(number, int) or number < 1 or number > document.page_count:
                texts[number] = ""
            else:
                texts[number] = document[number - 1].get_text("text")
    finally:
        document.close()
    return texts


def _fold(value: str) -> str:
    return " ".join(value.replace("·", "-").replace("–", "-").replace("—", "-").split()).lower()


def _titles(text: str) -> list[str]:
    lines = text.splitlines()
    found = []
    for index, line in enumerate(lines):
        collapsed = " ".join(line.split())
        if not collapsed.lower().startswith("supplementary table"):
            continue
        if index + 1 < len(lines):
            nxt = " ".join(lines[index + 1].split())
            if nxt.startswith("(") or (nxt[:1].islower()):
                collapsed = f"{collapsed} {nxt}"
        found.append(collapsed)
    return found


def _title_blocks(text: str) -> list[tuple[str, str]]:
    titles = _titles(text)
    if not titles:
        return []
    blocks = []
    remaining = text
    for index, title in enumerate(titles):
        start = remaining.lower().find(title.split(" (")[0].lower())
        if start < 0:
            start = 0
        end = len(remaining)
        if index + 1 < len(titles):
            nxt = titles[index + 1].split(" (")[0]
            found = remaining.lower().find(nxt.lower(), start + 1)
            if found >= 0:
                end = found
        blocks.append((title, remaining[start:end]))
        remaining = remaining[end:]
    return blocks


def _cells(row: dict) -> list[str]:
    structured = row.get("structured_content")
    table = structured.get("table") if isinstance(structured, dict) else None
    cells = []
    if isinstance(table, dict):
        for grid_row in table.get("rows") or []:
            if not isinstance(grid_row, list):
                continue
            for cell in grid_row:
                if isinstance(cell, str):
                    collapsed = " ".join(cell.split())
                    if len(collapsed) >= 4:
                        cells.append(collapsed)
    return cells


def _identity_lines(text: str) -> list[str]:
    quotes = []
    for line in text.splitlines():
        collapsed = " ".join(line.split())
        if collapsed and _IDENTITY_TOKEN.search(collapsed):
            quotes.append(collapsed[:240])
    unique = []
    for quote in quotes:
        if quote not in unique:
            unique.append(quote)
    return unique


def _cell_on_page(cell: str, text: str) -> bool:
    return _fold(cell) in _fold(text)


def review_rows(rows: list[dict], page_text: dict, *, pdf_sha256: str | None, image_for_page: dict | None = None) -> list[dict]:
    """Build one observation per stored candidate. Identity status is not promoted."""
    image_for_page = image_for_page or {}
    by_page: dict[object, list[dict]] = {}
    for row in rows:
        by_page.setdefault(row.get("page_number"), []).append(row)
    observations = []
    for row in rows:
        page_number = row.get("page_number")
        text = page_text.get(page_number) or ""
        companions = by_page.get(page_number) or [row]
        titles = _titles(text)
        identity_lines = _identity_lines(text)
        cells = _cells(row)
        present = [cell for cell in cells if _cell_on_page(cell, text)]
        multiple_candidates = len(companions) > 1
        mapped_title = None
        if not text.strip():
            unique = False
            mapping_result = UNRESOLVED_AMBIGUITY
            mapping_evidence = "The page text layer is empty, so no visible label was available."
            ambiguity = "The source page did not yield readable text for this evidence id."
        elif multiple_candidates:
            unique = False
            mapping_result = UNRESOLVED_AMBIGUITY
            mapping_evidence = (
                f"The page has {len(companions)} stored candidates and {len(titles)} visible supplementary title(s). "
                "Stored row order was not used to assign them."
            )
            ambiguity = "Multiple stored candidates share this page, and no separate visible table label identifies each evidence id."
        elif len(titles) > 1:
            owners = []
            for cell in cells:
                folded = _fold(cell)
                if len(folded) < 6:
                    continue
                matched = [title for title, body in _title_blocks(text) if folded in _fold(body)]
                if len(matched) == 1:
                    owners.append(matched[0])
            distinct = list(dict.fromkeys(owners))
            if len(distinct) == 1:
                unique = True
                mapped_title = distinct[0]
                mapping_result = "UNIQUE"
                mapping_evidence = "A stored cell appears under one visible supplementary title and not under the other title on this page."
                ambiguity = "Other visible tables on this page are not this evidence record."
            else:
                unique = False
                mapping_result = UNRESOLVED_AMBIGUITY
                mapping_evidence = "More than one supplementary title is visible, and no stored cell belongs to only one of them."
                ambiguity = "The stored record could not be tied to one visible table without using order or proximity."
        elif present:
            unique = True
            mapped_title = titles[0] if len(titles) == 1 else None
            mapping_result = "UNIQUE"
            mapping_evidence = "This page has one stored candidate, and stored cell text appears in the page text."
            ambiguity = "" if titles else "This page has no supplementary-table title line. The visible header and row text were used only to confirm the single stored candidate."
        else:
            unique = False
            mapping_result = UNRESOLVED_AMBIGUITY
            mapping_evidence = "Stored cell text was not found in the page text."
            ambiguity = "The stored record could not be confirmed from the visible page text."
        identity_result = INSUFFICIENT_SOURCE_EVIDENCE
        if identity_lines:
            identity_note = "Visible identifier text was quoted and was not accepted as a table-level match."
        else:
            identity_note = "No study, protocol, registry, or DOI token is visible on this source page."
        review_outcome = mapping_result if mapping_result == UNRESOLVED_AMBIGUITY else identity_result
        image = image_for_page.get(page_number)
        observations.append({
            "evidence_id": row.get("evidence_id"),
            "source_pdf_sha256": pdf_sha256,
            "source_page": page_number,
            "source_page_image": image,
            "source_page_image_reused": bool(image),
            "observed_text": {
                "table_titles": titles,
                "mapped_table_title": mapped_title,
                "identity_lines": identity_lines,
                "stored_cell_found_in_page_text": bool(present),
            },
            "visible_identity_text": identity_lines,
            "unique_table_mapping": unique,
            "mapping_evidence": mapping_evidence,
            "ambiguity_or_missing_evidence": " ".join(part for part in (ambiguity, identity_note) if part),
            "mapping_result": mapping_result,
            "identity_evidence_result": identity_result,
            "review_outcome": review_outcome,
            "reviewer_decision": PENDING,
            "reviewer_rationale": "No authorized reviewer decision is on record. Page text was not used to promote identity.",
            "reviewer": None,
            "authorized_reviewer_reference": None,
            "review_timestamp": None,
            "identity_status": UNASSESSED,
            "package_study_id_used": False,
        })
    return observations


def pending_decisions(observations: list[dict]) -> dict:
    return {
        "schema": "phase13-identity-review-decision-1",
        "version": PHASE13_VERSION,
        "qualified_reviewer": None,
        "decisions_recorded": 0,
        "promotions": 0,
        "entries": [
            {
                "evidence_id": item.get("evidence_id"),
                "source_pdf_sha256": item.get("source_pdf_sha256"),
                "source_page": item.get("source_page"),
                "visible_identity_text": item.get("visible_identity_text"),
                "unique_table_mapping": item.get("unique_table_mapping"),
                "mapping_evidence": item.get("mapping_evidence"),
                "ambiguity_or_missing_evidence": item.get("ambiguity_or_missing_evidence"),
                "review_outcome": item.get("review_outcome"),
                "identity_evidence_result": item.get("identity_evidence_result"),
                "status": PENDING,
                "assessment_outcome": None,
                "identity_status": UNASSESSED,
                "reviewer_decision": PENDING,
                "reviewer_rationale": item.get("reviewer_rationale"),
                "reviewer": None,
                "authorized_reviewer_reference": None,
                "review_timestamp": None,
            }
            for item in observations
        ],
    }


def review_guide(observations: list[dict], *, pdf_path: str, pdf_sha256: str | None) -> str:
    lines = [
        "# Phase 13 table identity review guide",
        "",
        f"Registered PDF: {pdf_path}",
        f"Verified SHA-256: {pdf_sha256}",
        "",
        "Each section names the evidence id and source page. Quotations are from the PDF text layer. Reviewer interpretation is labeled separately. No identity status was promoted.",
        "",
    ]
    for item in observations:
        observed = item["observed_text"]
        titles = observed["table_titles"] or ["none on this page"]
        identity = item["visible_identity_text"] or ["none on this page"]
        lines.extend([
            f"## {item['evidence_id']}",
            "",
            f"Source page {item['source_page']}. Image: {item.get('source_page_image') or 'not available'}.",
            f"Observed table title: {'; '.join(titles)}.",
            f"Observed identity text: {'; '.join(identity)}.",
            f"Unique table mapping: {'yes' if item['unique_table_mapping'] else 'no'}.",
            f"Mapping evidence: {item['mapping_evidence']}",
            f"Ambiguity or missing evidence: {item['ambiguity_or_missing_evidence']}",
            f"Review outcome: {item['review_outcome']}. Reviewer decision: {item['reviewer_decision']}. Identity status: {item['identity_status']}.",
            "",
        ])
    lines.append("A human reviewer has not recorded a decision. Do not treat this guide as approval.")
    return "\n".join(lines) + "\n"
