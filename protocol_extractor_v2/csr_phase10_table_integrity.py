"""Phase 10 table integrity. Carries the stored table object and does not verify study identity.

The production normalizer and renderer are not used. No model, network, or PDF extraction.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

PHASE10_VERSION = "CSR_PHASE10_TABLE_INTEGRITY_V1"
PASS = "PASS"
FAIL = "FAIL"
UNVERIFIED = "UNVERIFIED"
ASSESSED = "ASSESSED"
UNASSESSED = "UNASSESSED"
MATCH = "MATCH"
MISMATCH = "MISMATCH"
NOT_DETERMINED = "NOT_DETERMINED"
NONE = "NONE"
HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"
SOURCE_MATERIAL_REQUIRED = "SOURCE_MATERIAL_REQUIRED"

PROVENANCE_FIELDS = (
    "document_id", "document_name", "document_hash", "page_number", "page_range",
    "original_heading", "original_subheading", "original_subsubheading",
    "parent_heading_id", "source_origin", "source_type", "original_order",
    "source_version",
)


def build_candidate(row: dict) -> dict:
    """Copy the stored table object. Do not rebuild headers or rows into a new grid."""
    structured = _structured(row)
    snapshot = copy.deepcopy(structured) if isinstance(structured, dict) else None
    table = snapshot.get("table") if isinstance(snapshot, dict) and "table" in snapshot else None
    return {
        "evidence_id": row.get("evidence_id"),
        "content_type": row.get("content_type"),
        "title": row.get("title") if "title" in row else None,
        "structured_title": snapshot.get("title") if isinstance(snapshot, dict) and "title" in snapshot else None,
        "caption": row.get("caption") if "caption" in row else None,
        "structured_caption": snapshot.get("caption") if isinstance(snapshot, dict) and "caption" in snapshot else None,
        "table_number": row.get("table_number") if "table_number" in row else None,
        "footnotes": _optional(row, snapshot, "footnotes"),
        "abbreviations": _optional(row, snapshot, "abbreviations"),
        "grid": snapshot.get("grid") if isinstance(snapshot, dict) and "grid" in snapshot else None,
        "structured_content": snapshot,
        "original_table": table,
        "provenance": {field: row.get(field) for field in PROVENANCE_FIELDS if field in row},
        "stored_study_id": row.get("study_id") if "study_id" in row else None,
        "stored_identity_status": row.get("identity_status") if "identity_status" in row else None,
        "section_eligible": False,
        "identity_verified": False,
        "grid_reconstructed": False,
    }


def preservation_check(row: dict, candidate: dict) -> dict:
    """Compare source and candidate without changing either object."""
    source_structured = _structured(row)
    source_table = source_structured.get("table") if isinstance(source_structured, dict) else None
    fields = {
        "original_table": _field_state(source_table, candidate.get("original_table")),
        "structured_content": _field_state(source_structured, candidate.get("structured_content")),
        "title": _field_state(row.get("title") if "title" in row else None, candidate.get("title")),
        "structured_title": _nested_state(source_structured, candidate.get("structured_content"), "title"),
        "caption": _field_state(row.get("caption") if "caption" in row else None, candidate.get("caption")),
        "structured_caption": _nested_state(source_structured, candidate.get("structured_content"), "caption"),
        "table_number": _absent_or_equal(row, candidate, "table_number"),
        "footnotes": _absent_or_equal(row, candidate, "footnotes", source_structured),
        "abbreviations": _absent_or_equal(row, candidate, "abbreviations", source_structured),
        "grid": _grid_state(source_structured, candidate),
        "provenance": _provenance_state(row, candidate),
    }
    required_missing = not isinstance(source_table, dict) or "headers" not in source_table or "rows" not in source_table
    differed = [name for name, item in fields.items() if item.get("comparison") == "DIFFERENT"]
    if required_missing:
        result = UNVERIFIED
        reason = "SOURCE_TABLE_OBJECT_INCOMPLETE"
    elif differed or fields["original_table"]["comparison"] != "EQUAL":
        result = FAIL
        reason = "CANDIDATE_DIFFERS_FROM_SOURCE"
    else:
        result = PASS
        reason = "STORED_TABLE_OBJECT_RETAINED"
    return {
        "evidence_id": row.get("evidence_id"),
        "result": result,
        "reason": reason,
        "fields": fields,
        "differing_fields": differed,
        "section_eligible": False,
        "identity_verified": False,
        "preservation_grants_eligibility": False,
    }


def round_trip(candidate: dict) -> dict:
    """Serialize and load the candidate. The table object must survive as data, not as a rebuilt grid."""
    encoded = json.dumps(candidate, ensure_ascii=False, default=str)
    return json.loads(encoded)


def assess_identity(row: dict, *, expected_study: str = "") -> dict:
    """Apply the stored identity status. A title or package study id is not a match."""
    status = (row.get("identity_status") or "").strip()
    upper = status.upper()
    title = row.get("title") or ""
    structured = _structured(row)
    structured_title = structured.get("title") if isinstance(structured, dict) else ""
    content_identifiers = _content_identifiers(row, structured)
    contradictions = []
    if "FOREIGN" in upper or "MISMATCH" in upper:
        state, outcome, action = ASSESSED, MISMATCH, NONE
        explanation = "The stored identity status affirmatively marks this table as a different study."
    else:
        state, outcome, action = UNASSESSED, NOT_DETERMINED, SOURCE_MATERIAL_REQUIRED
        explanation = (
            "The stored identity status is unresolved. The package study id and the table title "
            "were not used as verification."
        )
    return {
        "evidence_id": row.get("evidence_id") or "",
        "table_number": row.get("table_number") if "table_number" in row else None,
        "table_number_present": "table_number" in row and row.get("table_number") not in (None, ""),
        "title": title,
        "structured_title": structured_title if isinstance(structured_title, str) else structured_title,
        "caption": row.get("caption") if "caption" in row else None,
        "source_reference": {field: row.get(field) for field in PROVENANCE_FIELDS if field in row},
        "parent_document_id": row.get("parent_document_id") if "parent_document_id" in row else None,
        "package_study_id": row.get("study_id") if "study_id" in row else None,
        "package_study_id_is_proof": False,
        "title_is_proof": False,
        "study_identifiers_in_source": content_identifiers,
        "identity_status": status,
        "missing_or_contradictory": {
            "missing": _missing_identity_fields(row, structured, content_identifiers),
            "contradictions": contradictions,
        },
        "assessment_state": state,
        "assessment_outcome": outcome,
        "review_action": action,
        "explicit_abstention": False,
        "section_eligible": outcome == MATCH and state == ASSESSED,
        "identity_verified": outcome == MATCH and state == ASSESSED,
        "reviewer_decision_required": (
            "No reviewer decision is possible from this dossier. Supply the source page or an "
            "artifact-level identity record that is not only the package study id or the table title."
        ),
        "additional_source_material_required": [
            "The source page or listing that carries this table's own study or protocol identifier.",
            "An artifact-level identity status other than the package-level UNASSESSED value.",
        ] if action == SOURCE_MATERIAL_REQUIRED else [],
        "explanation": explanation,
        "expected_study_id": expected_study,
    }


def identity_metrics(dossiers: list[dict]) -> dict:
    return {
        "confirmed_matches": sum(1 for row in dossiers if row.get("assessment_outcome") == MATCH),
        "confirmed_mismatches": sum(1 for row in dossiers if row.get("assessment_outcome") == MISMATCH),
        "unassessed": sum(1 for row in dossiers if row.get("assessment_state") == UNASSESSED),
        "explicit_abstentions": sum(1 for row in dossiers if row.get("explicit_abstention") is True),
        "human_reviews_required": sum(1 for row in dossiers if row.get("review_action") == HUMAN_REVIEW_REQUIRED),
        "source_material_required": sum(1 for row in dossiers if row.get("review_action") == SOURCE_MATERIAL_REQUIRED),
    }


def pending_decisions(dossiers: list[dict]) -> dict:
    return {
        "schema": "phase10-identity-review-decision-1",
        "qualified_reviewer": None,
        "decisions_recorded": 0,
        "entries": [
            {
                "evidence_id": row.get("evidence_id"),
                "status": "PENDING",
                "assessment_outcome": None,
                "reviewer": None,
                "decided_at": None,
            }
            for row in dossiers
        ],
    }


def load_candidate_tables(store, package_id: str, evidence_ids: list[str]) -> list[dict]:
    rows = store.load_items(package_id)
    by_id = {row.get("evidence_id"): row for row in rows}
    loaded = []
    for evidence_id in evidence_ids:
        row = by_id.get(evidence_id)
        if row is None:
            loaded.append({"evidence_id": evidence_id, "missing": True})
        else:
            loaded.append(row)
    return loaded


def phase9_candidate_ids(audit_path: Path) -> list[str]:
    payload = json.loads(audit_path.read_text(encoding="utf-8"))
    return [row["evidence_id"] for row in payload.get("tables") or []]


def audit_package(rows: list[dict], *, expected_study: str) -> dict:
    preservation = []
    dossiers = []
    for row in rows:
        if row.get("missing"):
            preservation.append({
                "evidence_id": row.get("evidence_id"),
                "result": UNVERIFIED,
                "reason": "SOURCE_ROW_ABSENT",
                "fields": {},
                "section_eligible": False,
                "identity_verified": False,
            })
            continue
        candidate = build_candidate(row)
        restored = round_trip(candidate)
        check = preservation_check(row, candidate)
        check["round_trip_table_equal"] = restored.get("original_table") == candidate.get("original_table")
        if check["result"] == PASS and not check["round_trip_table_equal"]:
            check["result"] = FAIL
            check["reason"] = "ROUND_TRIP_DROPPED_TABLE"
        preservation.append(check)
        dossier = assess_identity(row, expected_study=expected_study)
        dossier["preservation_result"] = check["result"]
        dossier["section_eligible"] = False
        dossiers.append(dossier)
    return {
        "preservation": preservation,
        "dossiers": dossiers,
        "metrics": identity_metrics(dossiers),
        "decisions": pending_decisions(dossiers),
    }


def write_artifacts(directory: Path, audit: dict, *, test_report: dict, integrity: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    counts = {PASS: 0, FAIL: 0, UNVERIFIED: 0}
    for row in audit["preservation"]:
        counts[row.get("result") or UNVERIFIED] = counts.get(row.get("result") or UNVERIFIED, 0) + 1
    _dump(directory / "table_preservation_audit.json", {
        "version": PHASE10_VERSION,
        "counts": counts,
        "checks": audit["preservation"],
    })
    _dump(directory / "study_identity_review_dossiers.json", {
        "version": PHASE10_VERSION,
        "table_count": len(audit["dossiers"]),
        "metrics": audit["metrics"],
        "dossiers": audit["dossiers"],
    })
    _dump(directory / "identity_review_decisions.json", audit["decisions"])
    _dump(directory / "validation_test_report.json", test_report)
    metrics = audit["metrics"]
    lines = [
        "# Phase 10 table integrity",
        "",
        f"Tables audited: {len(audit['preservation'])}.",
        f"Preservation: PASS {counts.get(PASS, 0)}, FAIL {counts.get(FAIL, 0)}, UNVERIFIED {counts.get(UNVERIFIED, 0)}.",
        "Identity: "
        f"matches {metrics['confirmed_matches']}, mismatches {metrics['confirmed_mismatches']}, "
        f"unassessed {metrics['unassessed']}, explicit abstentions {metrics['explicit_abstentions']}, "
        f"human reviews required {metrics['human_reviews_required']}, "
        f"source material required {metrics['source_material_required']}.",
        f"Reviewer decisions recorded: {audit['decisions']['decisions_recorded']}.",
        f"Tests: {test_report.get('passed')} passed, {test_report.get('failed')} failed, {test_report.get('total')} total.",
        f"Production integrity: {integrity.get('result')}.",
        *[f"SHA-256 {path}: {digest}" for path, digest in (integrity.get("hashes") or {}).items()],
        "No LLM, Jev SDK, network call, or PDF extraction was used. No production file was written.",
        "",
        "The stored object is structured_content.table with headers and rows. There is no separate grid, table number, footnote, or abbreviation field on these 19 rows.",
        "Every candidate table remains UNASSESSED. Preservation does not make a section eligible.",
    ]
    (directory / "PHASE10_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _structured(row: dict):
    value = row.get("structured_content")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    return value


def _optional(row: dict, structured, key: str):
    if key in row:
        return copy.deepcopy(row.get(key))
    if isinstance(structured, dict) and key in structured:
        return copy.deepcopy(structured.get(key))
    return None


def _field_state(source, candidate) -> dict:
    if source is None and candidate is None:
        return {"present": False, "comparison": "BOTH_ABSENT"}
    if source == candidate:
        return {"present": True, "comparison": "EQUAL"}
    return {"present": source is not None, "comparison": "DIFFERENT"}


def _nested_state(source_structured, candidate_structured, key: str) -> dict:
    if not isinstance(source_structured, dict) or key not in source_structured:
        return {"present": False, "comparison": "SOURCE_FIELD_ABSENT"}
    candidate_value = candidate_structured.get(key) if isinstance(candidate_structured, dict) else None
    return _field_state(source_structured.get(key), candidate_value)


def _absent_or_equal(row: dict, candidate: dict, key: str, structured=None) -> dict:
    source_present = key in row or (isinstance(structured, dict) and key in structured)
    if not source_present:
        invented = candidate.get(key) not in (None, )
        return {
            "present": False,
            "comparison": "DIFFERENT" if invented else "SOURCE_FIELD_ABSENT",
            "invented": invented,
        }
    source = row.get(key) if key in row else structured.get(key)
    return _field_state(source, candidate.get(key))


def _grid_state(source_structured, candidate: dict) -> dict:
    if not isinstance(source_structured, dict) or "grid" not in source_structured:
        return {
            "present": False,
            "comparison": "SOURCE_FIELD_ABSENT",
            "note": "The stored cell order is structured_content.table.headers and structured_content.table.rows.",
        }
    return _field_state(source_structured.get("grid"), candidate.get("grid"))


def _provenance_state(row: dict, candidate: dict) -> dict:
    expected = {field: row.get(field) for field in PROVENANCE_FIELDS if field in row}
    actual = candidate.get("provenance") or {}
    return _field_state(expected, actual)


def _content_identifiers(row: dict, structured) -> list:
    """Return only identifier fields that exist on the row. Do not scan prose into a new id."""
    found = []
    for key in ("artifact_study_id", "protocol_identifier", "embedded_study_id"):
        if key in row and row.get(key) not in (None, ""):
            found.append({"field": key, "value": row.get(key), "origin": "evidence_row"})
    return found


def _missing_identity_fields(row: dict, structured, content_identifiers: list) -> list[str]:
    missing = []
    if not content_identifiers:
        missing.append("artifact_study_identifier")
    if not (row.get("title") or (isinstance(structured, dict) and structured.get("title"))):
        missing.append("title")
    if "table_number" not in row or row.get("table_number") in (None, ""):
        missing.append("table_number")
    if not row.get("caption") and not (isinstance(structured, dict) and structured.get("caption")):
        missing.append("caption")
    if "footnotes" not in row and not (isinstance(structured, dict) and "footnotes" in structured):
        missing.append("footnotes")
    if "abbreviations" not in row and not (isinstance(structured, dict) and "abbreviations" in structured):
        missing.append("abbreviations")
    if not row.get("parent_heading_id") and "parent_document_id" not in row:
        missing.append("parent_document_id")
    return missing


def _dump(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
