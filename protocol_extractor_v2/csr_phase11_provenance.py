"""Phase 11A provenance trace. Reads stored rows and does not extract PDFs or call a model."""
from __future__ import annotations

import json
from pathlib import Path

import csr_post_extraction as post

PHASE11A_VERSION = "CSR_PHASE11A_PROVENANCE_V1"
NOT_IN_EXTRACTION = "NOT_IN_EXTRACTION"
DROPPED = "DROPPED_DURING_NORMALIZATION"
AMBIGUOUS = "PRESENT_BUT_AMBIGUOUS"
NOT_INSPECTABLE = "NOT_INSPECTABLE"
PRESENT = "PRESENT_IN_STORED_RECORD"
UNASSESSED = "UNASSESSED"

ROW_FIELDS_DROPPED = (
    "document_hash", "document_name", "source_version", "original_heading",
    "original_subheading", "original_subsubheading", "parent_heading_id",
    "page_range", "original_order", "extraction_confidence", "created_at",
    "schema_version", "source_origin", "package_id",
)


def trace_tables(rows: list[dict], inventory: list[dict], package: dict) -> dict:
    pages: dict[int, list[str]] = {}
    for row in rows:
        pages.setdefault(row.get("page_number"), []).append(row.get("evidence_id"))
    traces = [trace_one(row, rows_on_page=pages.get(row.get("page_number"), []), inventory=inventory, package=package) for row in rows]
    return {
        "version": PHASE11A_VERSION,
        "table_count": len(traces),
        "identity_policy": (
            "Document MATCH establishes package provenance. TABLE_STUDY_ID_ABSENT remains explicit "
            "and is not represented as a table-level id match."
        ),
        "tables_meeting_identity_policy": [],
        "traces": traces,
    }


def trace_one(row: dict, *, rows_on_page: list[str], inventory: list[dict], package: dict) -> dict:
    normalized = post.normalize_evidence([row])[0]
    structured = row.get("structured_content") if isinstance(row.get("structured_content"), dict) else {}
    page_link = _page_link(row.get("page_number"), rows_on_page, inventory)
    gaps = _gaps(row, normalized, structured, package, page_link)
    return {
        "evidence_id": row.get("evidence_id"),
        "source_reference": {
            "package_id": row.get("package_id"),
            "document_id": row.get("document_id"),
            "document_name": row.get("document_name"),
            "document_content_hash": row.get("document_hash"),
            "page_number": row.get("page_number"),
            "page_range": row.get("page_range"),
            "original_order": row.get("original_order"),
            "original_heading": row.get("original_heading"),
            "original_subheading": row.get("original_subheading"),
            "original_subsubheading": row.get("original_subsubheading"),
            "parent_heading_id": row.get("parent_heading_id"),
            "source_origin": row.get("source_origin"),
            "source_type": row.get("source_type"),
            "source_version": row.get("source_version"),
            "extraction_method": row.get("extraction_method"),
            "extraction_confidence": row.get("extraction_confidence"),
            "created_at": row.get("created_at"),
            "schema_version": row.get("schema_version"),
            "validation_status": row.get("validation_status"),
            "fact_status": row.get("fact_status"),
        },
        "package_record": {
            "package_id": package.get("package_id"),
            "template_version": package.get("template_version"),
            "extraction_schema_version": package.get("extraction_schema_version"),
            "prompt_version": package.get("prompt_version"),
            "config_fingerprint": package.get("config_fingerprint"),
            "cache_key": package.get("cache_key"),
            "created_at": package.get("created_at"),
            "stored_document_content_hash": _package_hash(package, row.get("document_name")),
        },
        "stored_title": row.get("title"),
        "stored_caption": row.get("caption"),
        "structured_content_keys": sorted(structured.keys()) if isinstance(structured, dict) else [],
        "table_object_keys": sorted((structured.get("table") or {}).keys()) if isinstance(structured.get("table"), dict) else [],
        "page_inventory_link": page_link,
        "normalizer_grid_is_none": normalized.get("grid") is None,
        "identity": {
            "stored_identity_status": row.get("identity_status"),
            "assessment_state": UNASSESSED,
            "assessment_outcome": "NOT_DETERMINED",
            "review_action": "SOURCE_MATERIAL_REQUIRED",
            "explicit_abstention": False,
            "meets_table_identity_policy": False,
            "reason": "No artifact-level study identifier is stored. The package study id and document-level DOI match are not table identity.",
        },
        "additional_source_material_required": [
            "The source page for this evidence id showing a study or protocol identifier printed for this table.",
            "A reviewer decision that does not rely only on the package study id, the filename, or the supplement DOI.",
        ],
        "gaps": gaps,
    }


def gap_summary(traces: list[dict]) -> dict:
    counts = {}
    for trace in traces:
        for gap in trace["gaps"]:
            counts[gap["state"]] = counts.get(gap["state"], 0) + 1
    return {"version": PHASE11A_VERSION, "gap_state_counts": counts, "tables": [
        {"evidence_id": trace["evidence_id"], "gaps": trace["gaps"], "identity": trace["identity"]}
        for trace in traces
    ]}


def load_inventory(path: Path) -> tuple[dict, list[dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload.get("document_identity") or {}, list(payload.get("source_table_inventory") or [])


def _gaps(row: dict, normalized: dict, structured: dict, package: dict, page_link: dict) -> list[dict]:
    gaps = []
    for field in ROW_FIELDS_DROPPED:
        value = row.get(field)
        gaps.append({
            "field": field,
            "state": DROPPED if value not in (None, "") else NOT_IN_EXTRACTION,
            "stored_value_present": value not in (None, ""),
            "in_normalized_object": False,
        })
    gaps.append({
        "field": "structured_content.table",
        "state": DROPPED,
        "stored_value_present": isinstance(structured.get("table"), dict),
        "in_normalized_object": False,
        "note": "The normalizer reads grid, table_grid, or rows. This record stores headers and rows under table.",
    })
    gaps.append({
        "field": "study_id",
        "state": AMBIGUOUS,
        "stored_value_present": True,
        "in_normalized_object": True,
        "note": "The column equals the package id. It is package membership, not an identifier found inside the table.",
    })
    gaps.append({
        "field": "identity_status",
        "state": PRESENT,
        "stored_value_present": True,
        "stored_value": row.get("identity_status"),
        "in_normalized_object": True,
    })
    gaps.append({
        "field": "evidence_row_table_number",
        "state": NOT_IN_EXTRACTION,
        "stored_value_present": False,
        "in_normalized_object": False,
        "note": "evidence_items has no table-number column.",
    })
    gaps.append({
        "field": "inventory_table_number_by_page",
        "state": page_link.get("state") or NOT_IN_EXTRACTION,
        "stored_value_present": bool(page_link.get("original_table_number")),
        "in_normalized_object": False,
        "value": page_link.get("original_table_number"),
        "note": page_link.get("note"),
    })
    for field in ("footnotes", "abbreviations", "artifact_study_id", "parent_document_id"):
        gaps.append({"field": field, "state": NOT_IN_EXTRACTION, "stored_value_present": False, "in_normalized_object": False})
    gaps.append({
        "field": "pdf_file_sha256",
        "state": NOT_INSPECTABLE,
        "stored_value_present": False,
        "in_normalized_object": False,
        "note": "The evidence row stores a content hash from evidence_store.document_hash. The PDF file was not opened in this phase.",
    })
    gaps.append({
        "field": "document_identity_doi",
        "state": AMBIGUOUS,
        "stored_value_present": True,
        "in_normalized_object": False,
        "note": "artifact_identity_register document_identity is MATCH on SHARED_SUPPLEMENT_DOI. The identity rule says this is package provenance, not a table-level id.",
    })
    return gaps


def _page_link(page, rows_on_page: list[str], inventory: list[dict]) -> dict:
    matches = [item for item in inventory if page in (item.get("source_pages") or [])]
    if not matches:
        return {"state": NOT_IN_EXTRACTION, "note": "No inventory entry lists this page."}
    artifact = matches[0]
    ambiguous = len(matches) > 1 or len(rows_on_page) > 1
    return {
        "state": AMBIGUOUS if ambiguous else PRESENT,
        "artifact_id": None if ambiguous else artifact.get("artifact_id"),
        "candidate_artifact_ids": [item.get("artifact_id") for item in matches],
        "original_table_number": None if ambiguous or not artifact.get("original_table_number") else artifact.get("original_table_number"),
        "inventory_title": None if ambiguous else artifact.get("title"),
        "study_id_embedded": artifact.get("study_id_embedded"),
        "inventory_identity_decision": artifact.get("identity_decision"),
        "evidence_ids_on_page": list(rows_on_page),
        "note": "Several stored tables share this page, so one inventory number is not assigned." if len(rows_on_page) > 1
        else "The inventory page list contains this page. That link is not a study identifier.",
    }


def _package_hash(package: dict, document_name: str):
    raw = package.get("document_hashes")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return None
    if isinstance(raw, dict):
        return raw.get(document_name)
    return None
