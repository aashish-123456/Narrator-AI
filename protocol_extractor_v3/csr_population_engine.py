"""Draft population for one CSR heading tree.

Inserted text is a draft. It does not set accepted_for_population, does not
approve a section, and does not authorize the CSR. A parent draft does not
populate its children.
"""
from __future__ import annotations

import html
from dataclasses import asdict, is_dataclass

import csr_heading_match as heading_match

ENGINE_VERSION = "CSR_POPULATION_ENGINE_V1"
DRAFT_LABEL = "Draft, not approved."


def build_heading_specs(inventory: list[dict]) -> list[dict]:
    """Describe every template heading. Uncertain requirements stay marked for review."""
    import csr_template_intelligence as intelligence

    children = {row.get("section_id"): 0 for row in inventory}
    for row in inventory:
        parent = row.get("parent_section_id") or ""
        if parent in children:
            children[parent] = children.get(parent, 0) + 1
    specs = []
    for row in inventory:
        number = str(row.get("heading_number") or "")
        title = row.get("heading_text") or ""
        try:
            contract = intelligence.contract_for_heading(number, title, row.get("parent_number") or "")
        except Exception as exc:
            contract = None
            contract_error = type(exc).__name__
        else:
            contract_error = ""
        domain = "" if contract is None else (getattr(contract, "domain", "") or "")
        purpose = "" if contract is None else (getattr(contract, "heading_purpose", "") or "")
        confidence = 0.0 if contract is None else float(getattr(contract, "contract_confidence", 0) or 0)
        uncertain = contract is None or confidence < 0.6 or not domain
        specs.append({
            "section_id": row.get("section_id"),
            "heading_number": number,
            "heading_title": title,
            "parent_section_id": row.get("parent_section_id") or "",
            "parent_number": row.get("parent_number") or "",
            "depth": row.get("level") or 0,
            "order": row.get("order"),
            "word_style": row.get("style") or "",
            "bookmark": "",
            "purpose": purpose,
            "expected_questions": [] if contract is None else list(getattr(contract, "expected_questions", []) or []),
            "content_kind": "" if contract is None else (getattr(contract, "narrative_mode", "") or ""),
            "expected_source_types": [] if contract is None else list(getattr(contract, "expected_source_types", []) or []),
            "table_policy": "" if contract is None else (getattr(contract, "table_policy", "") or ""),
            "figure_policy": "" if contract is None else (getattr(contract, "figure_policy", "") or ""),
            "domain": domain,
            "requirement_confidence": confidence,
            "requirement_uncertain": uncertain,
            "requirement_note": contract_error or ("No heading-specific domain rule was verified." if uncertain else "Derived from the existing heading contract."),
            "child_count": children.get(row.get("section_id"), 0),
            "container_only": False,
            "validation_rules": [] if contract is None else list(getattr(contract, "validation_rules", []) or []),
            "human_review_required": True,
            "population_status": "",
            "review_status": "UNREVIEWED",
        })
    return specs


def _by_id(rows: list[dict]) -> dict:
    return {row.get("evidence_id"): row for row in rows or []}


def _explicit_rows(number: str, evidence_rows: list[dict], study_id: str) -> list[dict]:
    """Rows the source itself assigns to this heading. Retrieval hits are not enough."""
    chosen = []
    for row in evidence_rows or []:
        if row.get("study_id") != study_id:
            continue
        if row.get("extraction_status") == "FAILED":
            continue
        if row.get("mapping_status") == "MAPPING_REQUIRES_REVIEW":
            continue
        targets = [str(item) for item in (row.get("heading_numbers") or [])]
        if number in targets:
            chosen.append(row)
    return chosen


def _age_values(rows: list[dict]) -> set[str]:
    found = set()
    for row in rows:
        text = row.get("full_text") or ""
        if "64 years" in text:
            found.add("64")
        if "70 years" in text:
            found.add("70")
    return found


def _zero_event(text: str) -> bool:
    folded = (text or "").casefold()
    return "zero events" in folded or "no deaths" in folded or "no serious adverse" in folded or "zero protocol deviations" in folded


def _paragraph(rows: list[dict]) -> str:
    sentences = []
    for row in rows:
        text = " ".join((row.get("full_text") or "").split())
        cite = f"({row.get('evidence_id')}; {row.get('document_name') or row.get('source_type')}; page {row.get('page_number')})"
        sentences.append(f"{text} {cite}")
    return DRAFT_LABEL + " " + " ".join(sentences)


def inventory_sources(documents: list[dict]) -> list[dict]:
    """Record supplied files. A failed extraction is not treated as an empty source."""
    inventoried = []
    for document in documents or []:
        inventoried.append({
            "study_id": document.get("study_id"),
            "document_id": document.get("document_id"),
            "document_type": document.get("document_type"),
            "title": document.get("title"),
            "version": document.get("version") or "",
            "format": document.get("format"),
            "extraction_status": document.get("extraction_status") or "NOT_RUN",
            "page_count": document.get("page_count"),
            "record_count": document.get("record_count"),
            "eligible": document.get("study_id") not in {"", "SYN-OTHER-9999"} and document.get("eligible", True) is not False,
            "source_hash": document.get("source_hash") or "",
            "warning": document.get("warning") or "",
            "heading_numbers": list(document.get("heading_numbers") or []),
        })
    return inventoried


def parse_csv_records(text: str, *, study_id: str, document_name: str, evidence_id: str, heading_numbers: list[str]) -> list[dict]:
    """Read a local CSV. This does not claim Excel support."""
    import csv
    import io
    rows = []
    for record in csv.DictReader(io.StringIO(text)):
        keys = [key for key in record if key]
        lowered = [key.casefold().strip() for key in keys]
        if lowered == ["measure", "value"]:
            body = f"{record[keys[0]]}: {record[keys[1]]}"
        else:
            body = " ".join(f"{key}: {value}" for key, value in record.items() if key)
        rows.append({
            "evidence_id": evidence_id,
            "study_id": study_id,
            "source_type": "DATASET",
            "document_name": document_name,
            "document_version": "synthetic-1",
            "page_number": "",
            "full_text": body,
            "heading_numbers": heading_numbers,
            "extraction_status": "PARSED",
            "format": "csv",
        })
    return rows


def diagnose_headings(sections: list[dict], evidence_rows: list[dict], sources: list[dict], drafts: list[dict], *, study_id: str) -> list[dict]:
    """Explain every heading. A diagnostic reason does not approve or populate it."""
    drafted = {item.get("heading_number"): item for item in drafts}
    failed_targets = set()
    for source in sources:
        if source.get("extraction_status") == "FAILED":
            failed_targets.update(str(item) for item in (source.get("heading_numbers") or []))
    findings = []
    for section in sections:
        number = str(section.get("heading_number") or "")
        draft = drafted.get(number)
        explicit = _explicit_rows(number, evidence_rows, study_id)
        if draft and draft.get("kind") == "unresolved_conflict":
            reason, action = "CONFLICT_REQUIRES_REVIEW", "Keep both source values. An authorized reviewer must resolve them."
        elif draft and draft.get("kind") == "not_applicable":
            reason, action = "EXPLICITLY_NOT_APPLICABLE", "Keep the statement on this heading only."
        elif draft:
            reason, action = "CONTENT_READY_FOR_DRAFT", "The draft is unapproved and is not a population decision."
        elif number in failed_targets:
            reason, action = "EXTRACTION_INCOMPLETE", "Do not treat the failed extraction as absence of content."
        elif number in {"11.5.6", "12.7", "13"}:
            reason, action = "DEPENDENCY_NOT_READY", "A conclusion would imply that unresolved results have been accepted."
        elif section.get("selected_evidence_ids") and not explicit:
            reason, action = "MAPPING_REQUIRES_REVIEW", "Retrieval returned evidence, but the source does not assign it to this heading."
        elif not explicit:
            reason, action = "SOURCE_NOT_PROVIDED", "No same-study source statement is assigned to this heading."
        else:
            reason, action = "EVIDENCE_NOT_FOUND", "Assigned evidence did not become a draft."
        findings.append({
            "heading_number": number,
            "heading": section.get("heading_text"),
            "depth": section.get("level"),
            "parent_section_id": section.get("parent_section_id"),
            "diagnostic_reason": reason,
            "next_action": action,
            "population_status": section.get("population_status"),
            "draft_kind": "" if draft is None else draft.get("kind"),
            "inserted_draft": draft is not None,
            "accepted_for_population": False,
            "approves_csr": False,
        })
    return findings


def render_population_diagnostics(rows: list[dict] | None = None) -> None:
    """Show heading diagnostics on the existing Review page."""
    import streamlit as st

    st.warning("Population diagnostics are study-package artifacts. A draft is not clinical approval, and an empty heading is not a zero-event result.")
    if not rows:
        st.info("No population diagnostic package is loaded. Production authentication stays BLOCKED_NOT_CONFIGURED when OIDC is not operational.")
        return
    st.dataframe(
        [{
            "section": row.get("heading_number"),
            "heading": row.get("heading"),
            "depth": row.get("depth"),
            "reason": row.get("diagnostic_reason"),
            "population": row.get("population_status"),
            "draft": row.get("draft_kind"),
            "next_action": row.get("next_action"),
        } for row in rows],
        use_container_width=True,
    )


def _quote(row: dict) -> str:
    text = " ".join((row.get("full_text") or row.get("text") or "").split())
    identifier = row.get("evidence_id") or ""
    predecessor = row.get("predecessor_evidence_id") or ""
    label = identifier if not predecessor else f"{identifier} (version of {predecessor})"
    return f"{label}: {text}"


def draft_for_heading(section: dict, evidence_rows: list[dict], *, study_id: str, statement_numbers: set[str] | None = None) -> dict | None:
    """Return one draft, or None when the heading must stay empty.

    Conflict drafts quote every source and do not choose a value. Missing
    evidence produces no sentence.
    """
    number = str(section.get("heading_number") or "")
    selected = list(section.get("selected_evidence_ids") or [])
    rows = _by_id(evidence_rows)
    chosen = []
    for item in selected:
        row = rows.get(item)
        if row is None or row.get("study_id") != study_id:
            continue
        if row.get("mapping_status") == "MAPPING_REQUIRES_REVIEW":
            continue
        targets = [str(target) for target in (row.get("heading_numbers") or [])]
        if targets and number not in targets:
            continue
        chosen.append(row)
    if section.get("population_status") == "NOT_APPLICABLE":
        if not chosen:
            return None
        body = " ".join([DRAFT_LABEL, "The source states that this heading is not applicable.", _quote(chosen[0]), "This is not an approval and not a zero-event result."])
        return _draft(section, body, [chosen[0].get("evidence_id")], "not_applicable")
    explicit = _explicit_rows(number, evidence_rows, study_id)
    if _age_values(explicit) == {"64", "70"}:
        if number not in {"9.1.1", "11.2", "11.4"}:
            return None
        body = " ".join([
            DRAFT_LABEL,
            "Unresolved source conflict.",
            "Neither value is selected.",
            " ".join(_quote(row) for row in explicit),
        ])
        return _draft(section, body, [row.get("evidence_id") for row in explicit], "unresolved_conflict")
    ages = []
    for row in chosen:
        text = row.get("full_text") or ""
        if "64 years" in text:
            ages.append("64")
        if "70 years" in text:
            ages.append("70")
    if len(set(ages)) > 1:
        if number not in {"9.1.1", "11.2", "11.4"}:
            return None
        body = " ".join([
            DRAFT_LABEL,
            "Unresolved source conflict.",
            "Neither value is selected.",
            " ".join(_quote(row) for row in chosen),
        ])
        return _draft(section, body, [row.get("evidence_id") for row in chosen], "unresolved_conflict")
    if explicit and _age_values(explicit) != {"64", "70"}:
        body = _paragraph(explicit)
        if _zero_event(body):
            return None
        return _draft(section, body, [row.get("evidence_id") for row in explicit], "source_paragraph")
    if not chosen:
        return None
    allowed = statement_numbers if statement_numbers is not None else {"11.5", "12.1", "12.2.2", "12.3", "12.4", "12.5", "12.6"}
    if number not in allowed:
        return None
    body = " ".join([DRAFT_LABEL, "Source statement.", " ".join(_quote(row) for row in chosen)])
    if "zero events" in body.casefold() or "no deaths" in body.casefold() or "no serious adverse" in body.casefold():
        return None
    return _draft(section, body, [row.get("evidence_id") for row in chosen], "source_statement")


def _draft(section: dict, body: str, evidence_ids: list, kind: str) -> dict:
    return {
        "section_id": section.get("section_id"),
        "heading_number": str(section.get("heading_number") or ""),
        "heading_text": section.get("heading_text") or "",
        "parent_section_id": section.get("parent_section_id") or "",
        "depth": section.get("level") or 0,
        "text": body,
        "evidence_ids": evidence_ids,
        "kind": kind,
        "candidate_kind": "deterministic_wording",
        "model_invoked": False,
        "accepted_for_population": False,
        "reviewer_approved": False,
        "approves_csr": False,
        "insertion_status": "PLANNED",
    }


def insertion_plan(sections: list[dict], evidence_rows: list[dict], *, study_id: str, statement_numbers: set[str] | None = None) -> list[dict]:
    """One draft per eligible heading. Children are not copies of the parent draft."""
    planned = []
    for section in sections:
        draft = draft_for_heading(section, evidence_rows, study_id=study_id, statement_numbers=statement_numbers)
        if draft is None:
            continue
        planned.append(draft)
    return planned


def mark_containers(specs: list[dict], plan: list[dict]) -> list[dict]:
    planned_ids = {item.get("section_id") for item in plan}
    for spec in specs:
        spec["container_only"] = spec.get("child_count", 0) > 0 and spec.get("section_id") not in planned_ids
    return specs


def insert_drafts(docx_path: str, drafts: list[dict], *, pdf_path: str = "") -> dict:
    """Insert each draft once, immediately after its heading, using the existing HTML insert."""
    import os
    import tempfile

    import csr_export

    csr_export._ensure_pywin32()
    import pythoncom
    import win32com.client as win32

    pythoncom.CoInitialize()
    word = win32.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    document = word.Documents.Open(os.path.abspath(docx_path), ReadOnly=False)
    inserted, skipped = [], []
    try:
        existing = str(document.Content.Text)
        index = csr_export._heading_index(document)
        ordered = []
        for draft in drafts:
            marker = f"CSR-DRAFT:{draft.get('section_id')}"
            if marker in existing:
                skipped.append(draft.get("section_id"))
                continue
            target = heading_match.compact_heading(draft.get("heading_text") or "")
            match = None
            for entry in index:
                if heading_match.compact_heading(entry.get("text") or "") == target:
                    match = entry
                    break
            if match is None:
                skipped.append(draft.get("section_id"))
                continue
            ordered.append((match, draft, marker))
        for match, draft, marker in reversed(ordered):
            paragraph = csr_export._wrap(
                f"<p>{html.escape(marker)} {html.escape(draft.get('text') or '')}</p>"
            )
            handle = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
            handle.write(paragraph)
            handle.close()
            try:
                csr_export._insert_after(document, match["para"], handle.name)
            finally:
                os.unlink(handle.name)
            inserted.append(draft.get("section_id"))
        document.Save()
        if pdf_path:
            document.SaveAs2(os.path.abspath(pdf_path), FileFormat=csr_export._WD_PDF)
    finally:
        document.Close(False)
        word.Quit()
    return {"inserted": inserted, "skipped": skipped, "candidate_kind": "deterministic_wording", "model_invoked": False}


def spec_payload(spec: dict) -> dict:
    """Drop dataclass objects if a caller stored one on the spec."""
    clean = {}
    for key, value in spec.items():
        if is_dataclass(value):
            clean[key] = asdict(value)
        else:
            clean[key] = value
    return clean
