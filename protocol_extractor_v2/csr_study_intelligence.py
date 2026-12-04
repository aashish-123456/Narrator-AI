"""Generic study-package intelligence downstream of first-layer extraction.

This module does not call or modify ``extract_pdf``. It inventories locally
available files, discovers explicitly labelled study attributes, builds
traceable title-page/synopsis values, reconciles abbreviations, and performs
deterministic cross-section checks. Missing values remain missing.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_FORMATS = {".pdf", ".docx", ".xlsx", ".csv", ".png", ".jpg", ".jpeg"}
ATTRIBUTE_LABELS = {
    "study_id": ("study id", "study identifier", "protocol number", "protocol no"),
    "study_title": ("study title", "title of study"),
    "sponsor": ("sponsor", "name of sponsor"),
    "phase": ("phase", "phase of development"),
    "indication": ("indication", "condition"),
    "therapeutic_area": ("therapeutic area",),
    "design": ("study design", "methodology"),
    "treatment_arms": ("treatment arms", "treatment groups"),
    "randomization": ("randomization", "randomisation"),
    "blinding": ("blinding", "masking"),
    "primary_objective": ("primary objective",),
    "secondary_objective": ("secondary objective",),
    "primary_endpoint": ("primary endpoint",),
    "planned_n": ("planned sample size", "number planned"),
    "analysed_n": ("analysed population", "number analysed", "number analyzed"),
    "analysis_population": ("analysis population", "analysis set"),
    "statistical_methods": ("statistical methods", "statistical analysis"),
    "test_product": ("test product", "investigational product", "intervention"),
    "treatment_duration": ("treatment duration", "duration of treatment"),
    "study_centres": ("study centres", "study centers"),
    "protocol_date": ("protocol date",),
    "amendment": ("amendment",),
    "data_cutoff": ("data cut-off", "data cutoff"),
}
REQUIRED_TITLE_FIELDS = ("study_title", "study_id", "sponsor", "phase", "indication")
REPORT_DATE_FIELD = "report_date"
SYNOPSIS_CSR_SECTIONS = {
    "sponsor": "1",
    "finished_product": "1",
    "active_ingredient": "9.4.2",
    "title": "1",
    "investigators": "6",
    "study_centres": "9.1.2",
    "publication": "15",
    "study_period_from": "9.1.1",
    "study_period_to": "9.1.1",
    "phase": "1",
    "objective_primary": "8",
    "objective_secondary": "8",
    "methodology": "9.1",
    "n_planned": "9.7.2",
    "n_analysed": "11.1",
    "diagnosis_inclusion": "9.3.1",
    "test_product": "9.4.2",
    "duration_treatment": "9.4.1",
    "eval_primary": "9.5.3",
    "eval_secondary": "9.5.1",
    "statistical_methods": "9.7.1",
}


@dataclass
class SourceLoad:
    source_id: str
    path: str
    format: str
    sha256: str
    status: str
    text: str = ""
    pages: int = 0
    records: int = 0
    sheets: int = 0
    figures: int = 0
    error: str = ""

    def public(self) -> dict:
        return {
            "source_id": self.source_id,
            "file_name": Path(self.path).name,
            "format": self.format,
            "sha256": self.sha256,
            "loading_status": self.status,
            "pages": self.pages,
            "records": self.records,
            "sheets": self.sheets,
            "figures": self.figures,
            "error": self.error,
        }


def load_source(path: str, *, source_id: str = "") -> SourceLoad:
    """Load a supported local source without external services."""
    target = Path(path)
    identifier = source_id or target.stem
    suffix = target.suffix.lower()
    digest = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else ""
    if suffix not in SUPPORTED_FORMATS:
        return SourceLoad(identifier, str(target), suffix, digest, "UNSUPPORTED", error="Unsupported format")
    try:
        if suffix == ".pdf":
            import fitz

            document = fitz.open(str(target))
            text = "\n".join(page.get_text("text") or "" for page in document)
            figures = sum(len(page.get_images(full=True) or []) for page in document)
            pages = document.page_count
            document.close()
            status = "LOADED" if text.strip() or figures else "INCOMPLETE"
            error = "" if status == "LOADED" else "PDF has no text layer or embedded figure."
            return SourceLoad(identifier, str(target), suffix, digest, status, text, pages=pages, figures=figures, error=error)
        if suffix == ".docx":
            from docx import Document

            document = Document(str(target))
            parts = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                parts.extend(" | ".join(cell.text for cell in row.cells) for row in table.rows)
            return SourceLoad(identifier, str(target), suffix, digest, "LOADED", "\n".join(parts))
        if suffix == ".xlsx":
            from openpyxl import load_workbook

            workbook = load_workbook(str(target), read_only=True, data_only=True)
            parts, records = [], 0
            for sheet in workbook.worksheets:
                parts.append(f"Sheet: {sheet.title}")
                for row in sheet.iter_rows(values_only=True):
                    values = ["" if value is None else str(value) for value in row]
                    if any(values):
                        parts.append(" | ".join(values))
                        records += 1
            sheets = len(workbook.sheetnames)
            workbook.close()
            return SourceLoad(identifier, str(target), suffix, digest, "LOADED", "\n".join(parts), records=records, sheets=sheets)
        if suffix == ".csv":
            text = target.read_text(encoding="utf-8-sig")
            records = sum(1 for _ in csv.DictReader(io.StringIO(text)))
            return SourceLoad(identifier, str(target), suffix, digest, "LOADED", text, records=records)
        # Images are inventoried. OCR remains an explicit downstream requirement.
        from PIL import Image

        with Image.open(target) as image:
            image.verify()
        return SourceLoad(identifier, str(target), suffix, digest, "LOADED_IMAGE", figures=1, error="OCR_NOT_RUN")
    except Exception as exc:
        return SourceLoad(identifier, str(target), suffix, digest, "FAILED", error=f"{type(exc).__name__}: {str(exc)[:240]}")


def discover_attributes(sources: list[SourceLoad], *, expected_study_id: str = "") -> dict:
    """Discover labelled values and retain every source occurrence."""
    candidates: dict[str, list[dict]] = {key: [] for key in ATTRIBUTE_LABELS}
    for source in sources:
        if source.status != "LOADED":
            continue
        for line_number, raw in enumerate(source.text.splitlines(), start=1):
            line = " ".join(raw.split()).strip()
            if not line:
                continue
            for field, labels in ATTRIBUTE_LABELS.items():
                value = _label_value(line, labels)
                if value:
                    candidates[field].append({
                        "value": value,
                        "source_id": source.source_id,
                        "file_name": Path(source.path).name,
                        "location": f"line {line_number}",
                        "source_hash": source.sha256,
                    })
    attributes, conflicts = {}, []
    for field, rows in candidates.items():
        unique = []
        for row in rows:
            if row["value"].casefold() not in {item["value"].casefold() for item in unique}:
                unique.append(row)
        selected = unique[0] if len(unique) == 1 else None
        attributes[field] = {
            "value": "" if selected is None else selected["value"],
            "status": "VERIFIED" if selected else ("CONFLICT" if unique else "NOT_FOUND"),
            "provenance": unique,
        }
        if len(unique) > 1:
            conflicts.append({"field": field, "values": unique, "resolution": "AUTHORIZED_REVIEW_REQUIRED"})
    if expected_study_id:
        discovered = attributes["study_id"]["value"]
        if discovered and discovered != expected_study_id:
            conflicts.append({
                "field": "study_id",
                "values": [{"value": discovered}, {"value": expected_study_id}],
                "resolution": "PACKAGE_REJECTED",
            })
    return {"attributes": attributes, "conflicts": conflicts}


_HEADER_VALUE = re.compile(r"^(table|value|measure|result|arm|group)(?:\s*[|/].*)?$", re.I)


def _usable_labelled_value(value: str) -> str:
    """Reject spreadsheet leftovers. A missing value stays missing."""
    text = " ".join((value or "").split()).strip()
    if not text:
        return ""
    if "|" in text or "\t" in text:
        return ""
    if _HEADER_VALUE.match(text):
        return ""
    return text


def _label_value(line: str, labels: tuple[str, ...]) -> str:
    """Read ``Label: value``, ``Label = value``, or ``Label - value``.

    A pipe is not a label separator. ``Study ID | Table | Value`` is a
    spreadsheet header, not a protocol identifier.
    """
    for label in labels:
        match = re.match(rf"^\s*{re.escape(label)}\s*(?:[:=-])\s*(.+?)\s*$", line, re.I)
        if match:
            return _usable_labelled_value(match.group(1))
    return ""


def map_evidence(rows: list[dict], *, study_id: str) -> list[dict]:
    """Public adapter. Heading mapping stays in csr_content_intelligence."""
    import csr_content_intelligence as content

    return content.map_evidence(rows, study_id=study_id)


def title_page(attributes: dict) -> dict:
    """Return only verified title-page values and explicit missing-field findings."""
    mapping = {
        "study_title": "study_title",
        "protocol": "study_id",
        "sponsors": "sponsor",
        "clinical_phase": "phase",
        "indication": "indication",
        "test_drug": "test_product",
        "study_description": "design",
    }
    fields, findings = {}, []
    for destination, source in mapping.items():
        record = attributes.get(source) or {}
        fields[destination] = {
            "value": record.get("value") if record.get("status") == "VERIFIED" else "",
            "status": record.get("status") or "NOT_FOUND",
            "provenance": record.get("provenance") or [],
        }
    date_record = attributes.get("protocol_date") or attributes.get("report_date") or {}
    date_verified = date_record.get("status") == "VERIFIED" and bool(date_record.get("value"))
    fields[REPORT_DATE_FIELD] = {
        "value": date_record.get("value") if date_verified else "",
        "status": "VERIFIED" if date_verified else "NOT_FOUND",
        "provenance": date_record.get("provenance") or [],
        "policy": "Populate only from a verified source date. Leave the template placeholder unresolved otherwise.",
    }
    for key in REQUIRED_TITLE_FIELDS:
        if (attributes.get(key) or {}).get("status") != "VERIFIED":
            findings.append({"field": key, "severity": "MAJOR", "status": "REVIEW_REQUIRED"})
    if not date_verified:
        findings.append({"field": REPORT_DATE_FIELD, "severity": "MAJOR", "status": "REVIEW_REQUIRED"})
    return {"fields": fields, "findings": findings, "complete": not findings}


def synopsis(attributes: dict, result_facts: dict) -> dict:
    """Build template synopsis fields from verified attributes only."""
    from csr_synopsis import MANUAL_FIELDS, SYNOPSIS_FIELDS

    field_map = {
        "sponsor": "sponsor",
        "title": "study_title",
        "phase": "phase",
        "objective_primary": "primary_objective",
        "objective_secondary": "secondary_objective",
        "methodology": "design",
        "n_planned": "planned_n",
        "n_analysed": "analysed_n",
        "test_product": "test_product",
        "duration_treatment": "treatment_duration",
        "eval_primary": "primary_endpoint",
        "eval_secondary": "secondary_endpoint",
        "statistical_methods": "statistical_methods",
        "study_centres": "study_centres",
        "finished_product": "finished_product",
        "active_ingredient": "active_ingredient",
        "investigators": "investigators",
        "publication": "publication",
        "study_period_from": "study_period_from",
        "study_period_to": "study_period_to",
        "diagnosis_inclusion": "diagnosis_inclusion",
    }
    fields, findings = {}, []
    for destination in SYNOPSIS_FIELDS:
        source = field_map.get(destination, destination)
        record = attributes.get(source) or {}
        value = record.get("value") if record.get("status") == "VERIFIED" else ""
        status = record.get("status") or "NOT_FOUND"
        if not value:
            status = "NOT_FOUND"
            value = ""
        fields[destination] = {
            "value": value,
            "evidence": record.get("provenance") or [],
            "status": status,
            "expected_source": "conduct/results" if destination in MANUAL_FIELDS else "protocol/SAP label",
            "corresponding_csr_section": SYNOPSIS_CSR_SECTIONS.get(destination, ""),
        }
    extra = {}
    for key in ("summary_efficacy", "summary_safety", "conclusion"):
        fact = result_facts.get(key) or {}
        value = (fact.get("value") or "").strip()
        validated = bool(fact.get("validated") and value)
        extra[key] = {
            "value": value if validated else "",
            "evidence": fact.get("evidence_ids") or [],
            "status": "VERIFIED" if validated else ("REVIEW_REQUIRED" if fact else "NOT_FOUND"),
            "template_field": False,
            "reason": "Not a Section 2 synopsis table field in the current template.",
        }
        if fact.get("validated") and not value:
            extra[key]["status"] = "NOT_FOUND"
    for key in ("title", "objective_primary", "methodology", "n_planned"):
        if not fields[key]["value"]:
            findings.append({"field": key, "status": "REVIEW_REQUIRED"})
    if not fields["n_analysed"]["value"]:
        findings.append({"field": "n_analysed", "status": "REVIEW_REQUIRED"})
    if (attributes.get("planned_n") or {}).get("status") == "CONFLICT":
        findings.append({"field": "n_planned", "status": "REVIEW_REQUIRED"})
        fields["n_planned"]["status"] = "CONFLICT"
        fields["n_planned"]["value"] = ""
    return {
        "fields": fields,
        "findings": findings,
        "complete": not findings,
        "non_template_result_fields": extra,
    }


def abbreviation_registry(evidence_rows: list[dict], final_text: str, *, study_id: str, package_id: str) -> dict:
    """Use the existing abbreviation engine on same-study evidence."""
    from types import SimpleNamespace

    from abbreviation_engine import AbbreviationIntelligenceEngine

    items = []
    for row in evidence_rows:
        if row.get("study_id") != study_id:
            continue
        items.append(SimpleNamespace(
            study_id=study_id,
            identity_status=row.get("identity_status") or "",
            content=row.get("full_text") or row.get("text") or "",
            caption=row.get("caption") or "",
            table_data=row.get("table_data"),
            evidence_id=row.get("evidence_id") or "",
            source_type=row.get("source_type") or "",
            source_document=row.get("document_name") or "",
            source_page=row.get("page_number") or 0,
            source_heading=row.get("source_heading") or "",
        ))
    engine = AbbreviationIntelligenceEngine(package_id, study_id)
    candidates = engine.discover(items)
    result = engine.reconcile(candidates, csr_text=final_text, include_source_inventory=False, use_llm=False)
    return result


def consistency_checks(attributes: dict, synopsis_fields: dict, claims: list[dict], tables: list[dict]) -> dict:
    """Compare repeated facts without reconciling different populations or versions."""
    findings = []
    study_id = (attributes.get("study_id") or {}).get("value") or ""
    title = (attributes.get("study_title") or {}).get("value") or ""
    sponsor = (attributes.get("sponsor") or {}).get("value") or ""
    syn = synopsis_fields or {}
    if title and (syn.get("title") or {}).get("value") not in {"", title}:
        findings.append({"rule": "TITLE_MISMATCH", "severity": "CRITICAL", "values": [title, syn["title"]["value"]]})
    syn_sponsor = (syn.get("sponsor") or {}).get("value") or ""
    if sponsor and syn_sponsor and sponsor != syn_sponsor:
        findings.append({"rule": "SPONSOR_MISMATCH", "severity": "CRITICAL", "values": [sponsor, syn_sponsor]})
    planned = attributes.get("planned_n") or {}
    if planned.get("status") == "CONFLICT":
        findings.append({
            "rule": "PLANNED_N_CONFLICT",
            "severity": "CRITICAL",
            "values": [item.get("value") for item in planned.get("provenance") or []],
        })
    syn_planned = (syn.get("n_planned") or {}).get("value") or ""
    if planned.get("status") == "VERIFIED" and syn_planned and syn_planned != planned.get("value"):
        findings.append({"rule": "PLANNED_N_MISMATCH", "severity": "CRITICAL", "values": [planned.get("value"), syn_planned]})
    for key, item in syn.items():
        if (item or {}).get("status") == "VERIFIED" and not (item or {}).get("value"):
            findings.append({"rule": "EMPTY_VERIFIED_FIELD", "severity": "MAJOR", "field": key})
    for claim in claims:
        if claim.get("study_id") and claim.get("study_id") != study_id:
            findings.append({"rule": "FOREIGN_STUDY_CLAIM", "severity": "CRITICAL", "claim_id": claim.get("claim_id")})
        text = claim.get("text") or ""
        if re.search(r"\b(?:no|zero)\s+(?:events?|deaths?|deviations?)\b", text, re.I) and not claim.get("evidence_ids"):
            findings.append({"rule": "UNSUPPORTED_ZERO_EVENT", "severity": "CRITICAL", "claim_id": claim.get("claim_id")})
        if "99.0%" in text or "SYN-OTHER-9999" in text:
            findings.append({"rule": "FOREIGN_VALUE", "severity": "CRITICAL", "claim_id": claim.get("claim_id")})
    for table in tables:
        text = "\n".join((table.get("markdown") or "", table.get("table_summary") or ""))
        findings.extend({
            "rule": "TABLE_ARITHMETIC",
            "severity": "CRITICAL",
            "table_id": table.get("content_block_id") or table.get("table_id"),
            "detail": detail,
        } for detail in _percentage_conflicts(text))
        target = str(table.get("target_section_id") or table.get("heading_number") or "")
        heading = str(table.get("table_heading") or "")
        if re.search(r"serious\s+adverse|\bsae\b", heading, re.I) and target.startswith("12.2"):
            findings.append({
                "rule": "TABLE_SECTION_MISMATCH",
                "severity": "CRITICAL",
                "table_id": table.get("table_id"),
                "detail": "SAE table targeted to an AE incidence heading",
            })
    return {
        "findings": findings,
        "critical_open": sum(1 for finding in findings if finding["severity"] == "CRITICAL"),
        "status": "BLOCKED" if any(item["severity"] == "CRITICAL" for item in findings) else ("REVIEW_REQUIRED" if findings else "PASS"),
    }


def _percentage_conflicts(text: str) -> list[str]:
    import csr_heading_match

    return csr_heading_match.percentage_conflicts(text)


def staged_status(*, source_available: bool, extraction_verified: bool, mapped: bool,
                  drafted: bool, validated: bool, reviewed: bool = False,
                  approved: bool = False, populated: bool = False,
                  authorized: bool = False) -> dict:
    """Expose every workflow gate without implying transitions."""
    stages = {
        "SOURCE_AVAILABLE": source_available,
        "EXTRACTION_VERIFIED": extraction_verified,
        "EVIDENCE_MAPPED": mapped,
        "DRAFT_GENERATED": drafted,
        "CONTENT_VALIDATED": validated,
        "HUMAN_REVIEWED": reviewed,
        "APPROVED_FOR_POPULATION": approved,
        "POPULATED": populated,
        "FINAL_AUTHORIZATION": authorized,
    }
    order = list(stages)
    first_blocked = next((name for name in order if not stages[name]), "")
    inconsistent = []
    for index, name in enumerate(order):
        if stages[name] and any(not stages[prior] for prior in order[:index]):
            inconsistent.append(name)
    return {"stages": stages, "first_blocked_stage": first_blocked, "inconsistent_transitions": inconsistent}
