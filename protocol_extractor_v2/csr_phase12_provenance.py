"""Phase 12 provenance audit and source-page review package. No model and no re-extraction."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import csr_post_extraction as post

PHASE12_VERSION = "CSR_PHASE12_PROVENANCE_V1"
REGISTERED_PDF_SHA256 = "c38ac71525454e81ca85abf31dfab4ecf84a9c58f57f3ebd70497cd047e529f8"
PROVENANCE_FIELDS = (
    "document_name", "document_hash", "page_number", "page_range",
    "original_heading", "original_order", "source_origin", "identity_status",
)


def normalize_copy(row: dict) -> dict:
    """Return one normalized record. The source row is not modified."""
    return post.normalize_evidence([row])[0]


def compare_row(row: dict) -> dict:
    normalized = normalize_copy(row)
    restored = json.loads(json.dumps(normalized, default=str))
    source_table = (row.get("structured_content") or {}).get("table") if isinstance(row.get("structured_content"), dict) else None
    fields = []
    for field in PROVENANCE_FIELDS:
        if field not in row:
            state = "ABSENT_AT_SOURCE"
            preserved = False
        else:
            state = "PRESERVED" if normalized.get(field) == row.get(field) else "DROPPED"
            preserved = state == "PRESERVED"
        fields.append({
            "field": field,
            "state": state,
            "preserved": preserved,
            "source_value": row.get(field) if field in row else None,
            "normalized_value": normalized.get(field) if field in normalized else None,
        })
    table_equal = normalized.get("original_table") == source_table and normalized.get("table_preservation_status") == "PRESERVED"
    round_trip_equal = restored.get("original_table") == source_table
    for field in PROVENANCE_FIELDS:
        if field in row and restored.get(field) != row.get(field):
            round_trip_equal = False
    absent = [name for name in ("footnotes", "abbreviations", "table_number", "parent_document_id", "artifact_study_id") if name not in row and name not in ((row.get("structured_content") or {}) if isinstance(row.get("structured_content"), dict) else {})]
    return {
        "evidence_id": row.get("evidence_id"),
        "source_fields_found": [field for field in PROVENANCE_FIELDS if field in row],
        "fields": fields,
        "fields_absent_at_source": absent,
        "table_object_equal": table_equal if source_table is not None else None,
        "table_object_state": normalized.get("table_preservation_status"),
        "headers_equal": (normalized.get("original_table") or {}).get("headers") == (source_table or {}).get("headers") if isinstance(source_table, dict) else None,
        "rows_equal": (normalized.get("original_table") or {}).get("rows") == (source_table or {}).get("rows") if isinstance(source_table, dict) else None,
        "grid_was_not_rebuilt_from_table": normalized.get("grid") is None or "grid" in (row.get("structured_content") or {}),
        "round_trip_equal": round_trip_equal if source_table is not None else restored.get("original_table") is None,
        "identity_status_before": row.get("identity_status") if "identity_status" in row else None,
        "identity_status_after": normalized.get("identity_status"),
        "identity_status_changed": normalized.get("identity_status") != (row.get("identity_status") or ""),
        "section_eligible": False,
    }


def page_groups(rows: list[dict]) -> list[dict]:
    grouped: dict[object, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row.get("page_number"), []).append(row)
    pages = []
    for page_number, items in sorted(grouped.items(), key=lambda pair: (pair[0] is None, pair[0])):
        ids = [item.get("evidence_id") for item in items]
        pages.append({
            "page_number": page_number,
            "page_range": items[0].get("page_range") if "page_range" in items[0] else None,
            "evidence_ids": ids,
            "original_orders": [item.get("original_order") if "original_order" in item else None for item in items],
            "multiple_tables": len(items) > 1,
            "table_boundary": "AMBIGUOUS" if len(items) > 1 or page_number in (None, "") else "ONE_STORED_TABLE",
            "visual_boundary_in_metadata": False,
            "identity_shared_by_page": False,
        })
    return pages


def review_candidates(rows: list[dict], pages: list[dict], *, pdf_path: str, pdf_sha256: str | None) -> list[dict]:
    by_page = {page.get("page_number"): page for page in pages}
    candidates = []
    for row in rows:
        page = by_page.get(row.get("page_number"), {})
        multiple = bool(page.get("multiple_tables"))
        label = row.get("title") if row.get("title") else None
        candidates.append({
            "evidence_id": row.get("evidence_id"),
            "table_label": label,
            "original_heading": row.get("original_heading") if "original_heading" in row else None,
            "source_pdf": pdf_path,
            "source_pdf_sha256": pdf_sha256,
            "page_number": row.get("page_number"),
            "page_range": row.get("page_range") if "page_range" in row else None,
            "original_order": row.get("original_order") if "original_order" in row else None,
            "multiple_candidate_tables_on_page": multiple,
            "uniquely_identified_on_page": not multiple and row.get("page_number") not in (None, ""),
            "mapping": "AMBIGUOUS" if multiple else "SINGLE_STORED_TABLE_ON_PAGE",
            "visual_table_boundary_known": False,
            "identity_evidence_visibly_available": None,
            "identity_evidence_note": "PAGE_TEXT_NOT_EXTRACTED",
            "unresolved_provenance_gaps": ["artifact_study_identifier", "visual_table_boundary"],
            "reviewer_decision": "PENDING",
            "identity_status": row.get("identity_status") if "identity_status" in row else None,
        })
    return candidates


def pending_decisions(rows: list[dict]) -> dict:
    return {
        "schema": "phase12-identity-review-decision-1",
        "qualified_reviewer": None,
        "decisions_recorded": 0,
        "entries": [
            {
                "evidence_id": row.get("evidence_id"),
                "status": "PENDING",
                "assessment_outcome": None,
                "identity_status": row.get("identity_status") if "identity_status" in row else None,
                "page_number": row.get("page_number"),
                "document_name": row.get("document_name") if "document_name" in row else None,
                "reviewer": None,
                "decided_at": None,
                "evidence_needed": "A table-level study or protocol identifier for this evidence id. Package id, filename, page number, and supplement DOI are not sufficient.",
            }
            for row in rows
        ],
    }


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_source_pages(pdf_path: Path, pages: list[dict], directory: Path) -> dict:
    """Rasterize stored pages for review. Do not read page text into an identity decision."""
    if not pdf_path.exists():
        return {"available": False, "reason": "SOURCE_PDF_NOT_FOUND", "path": str(pdf_path), "images": []}
    actual = file_sha256(pdf_path)
    if actual != REGISTERED_PDF_SHA256:
        return {"available": False, "reason": "PDF_HASH_DOES_NOT_MATCH_REGISTER", "path": str(pdf_path), "actual_sha256": actual, "images": []}
    import fitz
    directory.mkdir(parents=True, exist_ok=True)
    source = fitz.open(pdf_path)
    images = []
    try:
        for page in pages:
            number = page.get("page_number")
            if not isinstance(number, int) or number < 1 or number > source.page_count:
                images.append({"page_number": number, "available": False, "reason": "PAGE_REFERENCE_NOT_IN_PDF", "evidence_ids": page.get("evidence_ids")})
                continue
            src = source[number - 1]
            sheet = fitz.open()
            banner = 42
            canvas = sheet.new_page(width=src.rect.width, height=src.rect.height + banner)
            label = f"source page {number}; evidence {', '.join(page.get('evidence_ids') or [])}"
            if page.get("multiple_tables"):
                label += "; multiple stored tables; identity is not shared"
            canvas.insert_text((12, 24), label, fontsize=8)
            canvas.show_pdf_page(fitz.Rect(0, banner, src.rect.width, src.rect.height + banner), source, number - 1)
            image_path = directory / f"page_{number:02d}.png"
            canvas.get_pixmap(matrix=fitz.Matrix(1.4, 1.4)).save(str(image_path))
            sheet.close()
            images.append({
                "page_number": number,
                "available": True,
                "image": str(image_path),
                "evidence_ids": page.get("evidence_ids"),
                "multiple_tables": page.get("multiple_tables"),
                "labeled_with_study_identity": False,
                "labeled_with_table_number": False,
            })
    finally:
        source.close()
    return {"available": True, "reason": "REGISTERED_PDF_RASTERIZED", "path": str(pdf_path), "sha256": actual, "images": images}
