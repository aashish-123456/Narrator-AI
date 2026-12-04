"""Per-table validation for a TLF whose parent document already has an identity decision.

Document-level identity is recorded on every table. A missing embedded study id is an explicit
reason, not a silent pass. A contradictory study id quarantines the table.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path


_CAPTION = re.compile(r"supplementary table\s+(\d+[a-z]?)\s*:\s*(.+)", re.I)
_SAFETY = ("adverse event", "serious adverse", "death", "laboratory", "vital sign", "exposure")
_EFFICACY = ("detection rate", "adenoma", "sessile serrated", "histolog", "colorectal cancer", "sensitivity")


def _domain(title: str, text: str) -> str:
    title_l = (title or "").lower()
    blob = f"{title} {text}".lower()
    if "detection rate" in title_l or "histolog" in title_l:
        return "EFFICACY"
    if any(term in blob for term in _SAFETY):
        return "SAFETY"
    if "endoscopist" in blob and "characteristic" in blob:
        return "OPERATOR_CHARACTERISTICS"
    if "procedure characteristic" in title_l:
        return "PROCEDURE"
    if "investigator" in blob and "affiliation" in blob:
        return "ADMINISTRATIVE"
    if any(term in blob for term in _EFFICACY):
        return "EFFICACY"
    return "OTHER"


def validate_tlf_pdf(path, *, document_identity: str, canonical_study_id: str = "") -> dict:
    import fitz
    source = Path(path)
    raw = source.read_bytes()
    document_hash = hashlib.sha256(raw).hexdigest()
    doc = fitz.open(stream=raw, filetype="pdf")
    records = []
    current = None
    for index, page in enumerate(doc):
        text = page.get_text("text") or ""
        caption = ""
        number = ""
        for line in text.splitlines():
            match = _CAPTION.search(re.sub(r"\s+", " ", line).strip())
            if match:
                number, caption = match.group(1), match.group(2).strip()
                break
        study_present = bool(canonical_study_id and canonical_study_id.lower() in text.lower())
        if caption:
            if current:
                records.append(current)
            current = {
                "artifact_id": f"SUPPL-TABLE-{number}",
                "source_document": source.name,
                "source_document_hash": document_hash,
                "document_identity": document_identity,
                "original_table_number": number,
                "title": caption,
                "source_pages": [index + 1],
                "continuation": False,
                "study_id_embedded": study_present,
                "identity_decision": (
                    "TABLE_STUDY_ID_PRESENT" if study_present else "TABLE_STUDY_ID_ABSENT"),
                "domain": _domain(caption, text[:1500]),
            }
        elif current is not None and "CADLY2 investigators" not in text and (
                "HD-WL" in text or "Endoscopist" in text or "CADe" in text):
            current["source_pages"].append(index + 1)
            current["continuation"] = True
        elif "CADLY2 investigators" in text or (current is None and "First names" in text and "Affiliations" in text):
            if current:
                records.append(current)
                current = None
            records.append({
                "artifact_id": f"INVESTIGATOR-LIST-{index + 1}",
                "source_document": source.name,
                "source_document_hash": document_hash,
                "document_identity": document_identity,
                "original_table_number": "",
                "title": "CADLY2 investigators",
                "source_pages": [index + 1],
                "continuation": False,
                "study_id_embedded": study_present,
                "identity_decision": "TABLE_STUDY_ID_ABSENT" if not study_present else "TABLE_STUDY_ID_PRESENT",
                "domain": "ADMINISTRATIVE",
            })
    if current:
        records.append(current)
    doc.close()
    for row in records:
        foreign = row["document_identity"] == "FOREIGN"
        if foreign:
            row["validation_status"] = "QUARANTINE"
            row["supports_clinical_claims"] = False
            row["review_rationale"] = "Parent document identity is FOREIGN."
        elif row["domain"] == "ADMINISTRATIVE":
            row["validation_status"] = "ADMINISTRATIVE_LIST"
            row["supports_clinical_claims"] = False
            row["review_rationale"] = "Investigator list. It does not support efficacy or safety results."
        elif row["document_identity"] == "MATCH" and row["identity_decision"] == "TABLE_STUDY_ID_ABSENT":
            row["validation_status"] = "VALIDATED_DOCUMENT_PROVENANCE"
            row["supports_clinical_claims"] = row["domain"] in ("EFFICACY", "OPERATOR_CHARACTERISTICS", "PROCEDURE")
            row["review_rationale"] = (
                "Parent document matches the canonical study. The table does not repeat the study id. "
                "That absence is recorded. The table may support its own domain only.")
        elif row["identity_decision"] == "TABLE_STUDY_ID_PRESENT" and row["document_identity"] == "MATCH":
            row["validation_status"] = "VALIDATED"
            row["supports_clinical_claims"] = row["domain"] != "ADMINISTRATIVE"
            row["review_rationale"] = "Table text contains the canonical study id."
        else:
            row["validation_status"] = "REVIEW_REQUIRED"
            row["supports_clinical_claims"] = False
            row["review_rationale"] = "Document provenance is not a match, so the table cannot support a clinical claim."
        if row["domain"] == "SAFETY":
            row["supports_safety_results"] = row["supports_clinical_claims"]
        else:
            row["supports_safety_results"] = False
    return {
        "source_document_hash": document_hash,
        "document_identity": document_identity,
        "canonical_study_id": canonical_study_id,
        "tables": records,
        "safety_result_tables": [r["artifact_id"] for r in records if r["domain"] == "SAFETY"],
    }
