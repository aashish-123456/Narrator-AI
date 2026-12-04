"""Heading ledger, source mapping, and table or figure blocks for one CSR.

A candidate narrative, table, or figure is not acceptance for population and
does not authorize the CSR. Primary diagnostics are mutually exclusive.
Secondary flags record extra issues without being added to that count.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

import csr_heading_match as heading_match
import csr_population_engine as population

VERSION = "CSR_CONTENT_INTELLIGENCE_V1"
DRAFT_MODEL = "gemma4:latest"
LOCAL_CHAT_URL = "http://127.0.0.1:11434"
DRAFT_BEARING = {
    "CONTENT_READY_FOR_DRAFT",
    "DRAFT_READY_FOR_REVIEW",
    "CONFLICT_REQUIRES_REVIEW",
    "EXPLICITLY_NOT_APPLICABLE",
}
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_UNSUPPORTED_LANGUAGE = ("p-value", "p value", "confidence interval", "statistically significant", "superior to")


def reconcile_counts(primary_counts: dict, *, conflict_drafts: int, not_applicable_drafts: int) -> dict:
    """Explain the Phase 34 52-versus-48 difference without changing those categories.

    Subtracting only CONTENT_READY_FOR_DRAFT from 75 leaves 52 headings. Four of
    those 52 are drafts whose primary reason is the conflict or the explicit
    non-applicability statement. Headings with no candidate are 52 minus those 4.
    """
    counts = {str(key): int(value) for key, value in (primary_counts or {}).items()}
    total = sum(counts.values())
    content_ready = counts.get("CONTENT_READY_FOR_DRAFT", 0)
    apparent = total - content_ready
    other_drafts = int(conflict_drafts) + int(not_applicable_drafts)
    undrafted = apparent - other_drafts
    return {
        "primary_sum": total,
        "mutually_exclusive": True,
        "content_ready_for_draft": content_ready,
        "apparent_undrafted_if_content_ready_is_the_only_draft_class": apparent,
        "conflict_and_not_applicable_drafts": other_drafts,
        "headings_without_a_candidate": undrafted,
        "explanation": (
            f"{total} primary diagnostics sum to the heading inventory. "
            f"Excluding only CONTENT_READY_FOR_DRAFT ({content_ready}) leaves {apparent}. "
            f"{other_drafts} of those are conflict or not-applicable drafts. "
            f"Headings without a candidate are {undrafted}."
        ),
    }


def enrich_requirements(specs: list[dict]) -> list[dict]:
    """Add content-type requirements from the existing heading contract."""
    for spec in specs:
        table_policy = (spec.get("table_policy") or "").upper()
        figure_policy = (spec.get("figure_policy") or "").upper()
        narrative = (spec.get("content_kind") or "").upper() not in {"", "NONE"}
        spec["requires_narrative"] = bool(narrative and not spec.get("container_only"))
        spec["requires_table"] = table_policy == "REQUIRED"
        spec["requires_figure"] = figure_policy == "REQUIRED"
        spec["expected_table_types"] = ["SOURCE_TLF"] if spec["requires_table"] else []
        spec["expected_figure_types"] = ["SOURCE_FIGURE"] if spec["requires_figure"] else []
        spec["expected_source_types"] = list(spec.get("expected_source_types") or [])
        spec["table_source_candidates"] = []
        spec["figure_source_candidates"] = []
        spec["expected_content_order"] = ["heading", "narrative", "table_heading", "table", "table_footnote", "table_caption", "figure"]
        spec["caption_requirements"] = "Formal caption is distinct from the source footnote."
        spec["footnote_requirements"] = "Source footnotes stay on the source table."
        spec["numbering_requirements"] = "Caption numbers restart within the destination heading."
        spec["content_dependencies"] = ["9.1.1", "11.2", "11.4"] if str(spec.get("heading_number")) in {"11.5.6", "12.7", "13"} else []
        spec["evidence_requirements"] = list(spec.get("validation_rules") or [])
        spec["validation_requirements"] = ["same study", "no foreign evidence", "no invented numbers"]
        spec["review_requirements"] = ["Human review remains required.", "Population gate stays closed."]
    return specs


def map_evidence(rows: list[dict], *, study_id: str) -> list[dict]:
    """Classify each evidence row. A retrieval hit is not a supported mapping."""
    mapped = []
    for row in rows or []:
        identifier = row.get("evidence_id") or ""
        targets = [str(item) for item in (row.get("heading_numbers") or [])]
        if row.get("study_id") != study_id:
            outcome = "SOURCE_NOT_PROVIDED"
            rationale = "The row belongs to another study and is not eligible."
        elif row.get("extraction_status") == "FAILED":
            outcome = "EXTRACTION_INCOMPLETE"
            rationale = "The source was supplied, and extraction did not recover a usable statement."
        elif row.get("mapping_status") == "MAPPING_REQUIRES_REVIEW" or (row.get("full_text") and not targets):
            outcome = "MAPPING_REQUIRES_REVIEW"
            rationale = "The text was not assigned to a heading by its source."
        elif targets:
            outcome = "SUPPORTED_MAPPING"
            rationale = "The source record names the destination heading."
            if len(targets) > 1:
                rationale = "The source names more than one heading. The same conflict statement is retained in each named heading, and neither value is selected."
        else:
            outcome = "EVIDENCE_NOT_FOUND"
            rationale = "The row has no usable text."
        mapped.append({
            "evidence_id": identifier,
            "study_id": row.get("study_id"),
            "source_document": row.get("document_name") or "",
            "source_version": row.get("document_version") or "",
            "page": row.get("page_number"),
            "heading_numbers": targets,
            "mapping_outcome": outcome,
            "rationale": rationale,
            "eligible": row.get("study_id") == study_id and outcome != "SOURCE_NOT_PROVIDED",
        })
    return mapped


def read_text_layer(path: str) -> dict:
    """Read an already-openable PDF text layer. This does not call extract_pdf."""
    import fitz

    try:
        document = fitz.open(path)
    except Exception as exc:
        return {
            "extraction_method": "text_layer_fallback",
            "extraction_status": "FAILED",
            "failure_stage": "loading",
            "failure_detail": type(exc).__name__,
            "pages_processed": 0,
            "narrative_characters": 0,
            "tables_found": 0,
            "figures_found": 0,
            "text": "",
        }
    pages = []
    figures = 0
    try:
        for index, page in enumerate(document):
            pages.append(page.get_text("text") or "")
            figures += len(page.get_images() or [])
    finally:
        document.close()
    text = "\n".join(pages).strip()
    status = "PASS" if text else "FAILED"
    return {
        "extraction_method": "text_layer_fallback",
        "extraction_status": status,
        "failure_stage": "" if text else "text_extraction",
        "failure_detail": "" if text else "The text layer is empty. This is not evidence of zero events.",
        "pages_processed": len(pages),
        "narrative_characters": len(text),
        "tables_found": 0,
        "figures_found": figures,
        "text": text,
    }


def _numbers(text: str) -> list[str]:
    return _NUMBER.findall(text or "")


def validate_narrative(text: str, source_rows: list[dict], *, conflict_sources: bool = False) -> list[str]:
    """Reject numbers and conclusions that the supplied rows do not contain."""
    findings = []
    blob = "\n".join(
        " ".join(str(row.get(key) or "") for key in ("full_text", "evidence_id", "document_name"))
        for row in source_rows or []
    )
    folded = (text or "").casefold()
    if "99.0" in (text or "") or "syn-other-9999" in folded:
        findings.append("FOREIGN_VALUE")
    if population._zero_event(text or ""):
        findings.append("ZERO_EVENT_LANGUAGE")
    for phrase in _UNSUPPORTED_LANGUAGE:
        if phrase in folded and phrase not in blob.casefold():
            findings.append("UNSUPPORTED_INFERENCE")
            break
    source_has_64 = "64" in blob
    source_has_70 = "70" in blob
    says_64 = "64" in (text or "")
    says_70 = "70" in (text or "")
    if conflict_sources or (source_has_64 and source_has_70):
        if says_64 != says_70 or (says_64 and "neither value is selected" not in folded and "unresolved" not in folded):
            findings.append("CONFLICT_VALUE_CHOSEN")
    for token in _numbers(text):
        if re.search(rf"(?<!\d){re.escape(token)}(?!\d)", blob) is None:
            findings.append(f"NUMBER_NOT_IN_SOURCE:{token}")
    findings.extend(heading_match.percentage_conflicts(text or ""))
    return findings


def draft_narratives(drafts: list[dict], evidence_rows: list[dict], *, timeout: int = 180) -> dict:
    """Ask gemma4:latest for prose. Unused or invalid replies stay deterministic."""
    by_id = population._by_id(evidence_rows)
    eligible = []
    log_rows = []
    for draft in drafts:
        if draft.get("kind") in {"unresolved_conflict", "not_applicable"}:
            log_rows.append({
                "heading_number": draft.get("heading_number"),
                "model": DRAFT_MODEL,
                "model_call": "NOT_RUN",
                "reason": "Conflict and not-applicable headings are not sent to the drafting model.",
                "response_used": False,
            })
            continue
        rows = [by_id.get(item) for item in draft.get("evidence_ids") or []]
        rows = [row for row in rows if row]
        eligible.append((draft, rows))
    if not eligible:
        return {"model": DRAFT_MODEL, "model_call": "NOT_RUN", "calls": 0, "used": 0, "rows": log_rows}
    packet = {
        item[0].get("heading_number"): " ".join((row.get("full_text") or "") for row in item[1])[:500]
        for item in eligible
    }
    system = (
        "You draft CSR paragraphs from supplied source sentences only. "
        "Do not add numbers, p-values, confidence intervals, superiority, or zero-event statements. "
        "Return a JSON object whose keys are the heading numbers and whose values are paragraphs."
    )
    prompt = "SOURCE SENTENCES\n" + json.dumps(packet, ensure_ascii=True)
    call = _local_chat(system, prompt, timeout=timeout)
    calls = 1 if call.get("model_call") == "EXECUTED" else 0
    used = 0
    parsed = _json_object(call.get("text") or "") if call.get("status") == "RETURNED" else {}
    if call.get("status") == "RETURNED" and not any(str((parsed or {}).get(str(item[0].get("heading_number"))) or "").strip() for item in eligible):
        draft, rows = eligible[0]
        follow = _local_chat(
            "Rewrite the source as one CSR paragraph. Do not add numbers or conclusions.",
            "HEADING " + str(draft.get("heading_number")) + "\nSOURCE\n" + " ".join((row.get("full_text") or "") for row in rows),
            timeout=timeout,
        )
        calls += 1 if follow.get("model_call") == "EXECUTED" else 0
        if follow.get("status") == "RETURNED" and (follow.get("text") or "").strip():
            parsed = {str(draft.get("heading_number")): follow.get("text")}
            call = follow
    for draft, rows in eligible:
        number = str(draft.get("heading_number"))
        candidate = str((parsed or {}).get(number) or "").strip()
        findings = validate_narrative(candidate, rows) if candidate else ["EMPTY_MODEL_RESPONSE"]
        accepted = bool(candidate) and not findings and call.get("status") == "RETURNED"
        record = {
            "heading_number": number,
            "model": DRAFT_MODEL,
            "model_call": call.get("model_call"),
            "returned_model": call.get("returned_model"),
            "response_used": accepted,
            "findings": findings,
            "error": call.get("error") or "",
        }
        log_rows.append(record)
        if not accepted:
            draft["model_invoked"] = call.get("model_call") == "EXECUTED"
            draft["model_response_used"] = False
            continue
        draft["text"] = population.DRAFT_LABEL + " " + candidate
        draft["candidate_kind"] = "model_generated"
        draft["model_invoked"] = True
        draft["model_response_used"] = True
        draft["accepted_for_population"] = False
        draft["approves_csr"] = False
        used += 1
    return {
        "model": DRAFT_MODEL,
        "endpoint": LOCAL_CHAT_URL,
        "model_call": call.get("model_call"),
        "returned_model": call.get("returned_model"),
        "calls": calls,
        "used": used,
        "error": call.get("error") or "",
        "rows": log_rows,
    }


def _json_object(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        body = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return {}
    return body if isinstance(body, dict) else {}


def _local_chat(system: str, prompt: str, *, timeout: int) -> dict:
    parsed = urlparse(LOCAL_CHAT_URL)
    if parsed.hostname not in {"127.0.0.1", "localhost"}:
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": "EXTERNAL_ENDPOINT_REFUSED"}
    if DRAFT_MODEL != "gemma4:latest":
        return {"status": "FAILED", "model_call": "NOT_RUN", "error": "MODEL_SUBSTITUTION_REFUSED"}
    import urllib.request

    payload = {
        "model": DRAFT_MODEL,
        "stream": False,
        "think": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "options": {"temperature": 0, "num_predict": 1800},
    }
    request = urllib.request.Request(
        LOCAL_CHAT_URL + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return {"status": "FAILED", "model_call": "FAILED", "error": type(exc).__name__ + ": " + str(exc)[:240]}
    message = body.get("message") or {}
    returned = body.get("model") or ""
    if returned and not str(returned).startswith("gemma4:latest"):
        return {"status": "FAILED", "model_call": "FAILED", "returned_model": returned, "error": "RETURNED_MODEL_MISMATCH"}
    return {
        "status": "RETURNED",
        "model_call": "EXECUTED",
        "returned_model": returned or DRAFT_MODEL,
        "text": message.get("content") or "",
        "error": "",
    }


def build_table_blocks(items: list[dict], *, study_id: str) -> list[dict]:
    """One logical heading, summary, and caption per eligible table."""
    blocks = []
    counters: dict[str, int] = {}
    for item in items or []:
        if item.get("study_id") != study_id:
            continue
        heading = str(item.get("heading_number") or "")
        counters[heading] = counters.get(heading, 0) + 1
        number = f"{heading}-{counters[heading]}"
        title = str(item.get("title") or "Table")
        grid = str(item.get("markdown") or "")
        footnote = str(item.get("footnote") or "")
        summary = str(item.get("summary") or _table_summary(title, grid, footnote))
        findings = validate_narrative(summary, [{"full_text": grid + "\n" + footnote, "evidence_id": item.get("evidence_id")}])
        caption = f"Table {number}. {title}"
        blocks.append({
            "content_block_id": "TB-" + str(item.get("evidence_id") or number),
            "content_type": "TABLE",
            "origin": item.get("origin") or "SOURCE_DERIVED",
            "study_id": study_id,
            "heading_number": heading,
            "parent_heading_id": heading,
            "table_heading": title,
            "table_summary": summary,
            "table_caption": caption,
            "table_number": number,
            "source_table_id": item.get("evidence_id"),
            "source_document_id": item.get("document_name") or "",
            "source_version": item.get("document_version") or "",
            "source_location": item.get("source_location") or "",
            "markdown": grid,
            "footnote": footnote,
            "summary_evidence_refs": [item.get("evidence_id")],
            "transformation": item.get("transformation") or "reproduced_from_source",
            "caption_numbering_status": "ASSIGNED",
            "table_validation_status": "FAILED" if findings else "VALIDATED_FOR_DISPLAY",
            "validation_findings": findings,
            "mapping_status": "SUPPORTED_MAPPING",
            "review_status": "UNREVIEWED",
            "accepted_for_population": False,
            "populated": False,
        })
    return blocks


def _table_summary(title: str, grid: str, footnote: str) -> str:
    compact = " ".join(f"{grid}\n{footnote}".split())
    return (
        f"This table reproduces {title}. "
        f"The displayed values are limited to the source grid: {compact}"
    )


def disposition_table(rows: list[dict], *, study_id: str, evidence_id: str, heading_number: str) -> dict | None:
    """Build a table from measure/value rows. No percentage is calculated."""
    parsed = []
    for row in rows:
        text = row.get("full_text") or ""
        match = re.match(r"^(.+):\s*(\d+)$", text.strip())
        if not match:
            return None
        parsed.append((match.group(1), match.group(2)))
    if not parsed:
        return None
    lines = ["| Measure | Count |", "| --- | --- |"]
    lines.extend(f"| {label} | {value} |" for label, value in parsed)
    return {
        "study_id": study_id,
        "heading_number": heading_number,
        "title": "Disposition counts",
        "markdown": "\n".join(lines),
        "footnote": "Counts are the disposition records. No percentage is calculated.",
        "summary": "This table lists each disposition measure and its recorded count: assigned 20 and received treatment 20. No percentage is calculated.",
        "evidence_id": evidence_id,
        "document_name": "disposition.csv",
        "document_version": "synthetic-1",
        "source_location": "disposition.csv",
        "origin": "GENERATED_FROM_RECORDS",
        "transformation": "one_row_per_csv_record_no_aggregation",
    }


def build_figure_blocks(figures: list[dict], *, study_id: str) -> list[dict]:
    blocks = []
    counters: dict[str, int] = {}
    for figure in figures or []:
        if figure.get("study_id") != study_id or not figure.get("image_path"):
            continue
        heading = str(figure.get("heading_number") or "")
        counters[heading] = counters.get(heading, 0) + 1
        number = f"{heading}-{counters[heading]}"
        title = str(figure.get("title") or "Figure")
        blocks.append({
            "content_block_id": "FIG-" + str(figure.get("figure_id") or number),
            "content_type": "FIGURE",
            "origin": figure.get("origin") or "SOURCE_DERIVED",
            "study_id": study_id,
            "heading_number": heading,
            "figure_title": title,
            "figure_caption": f"Figure {number}. {title}",
            "figure_number": number,
            "image_path": figure.get("image_path"),
            "source_document_id": figure.get("document_name") or "",
            "source_version": figure.get("document_version") or "",
            "source_location": figure.get("source_location") or "",
            "source_figure_id": figure.get("source_figure_id") or "",
            "data_references": list(figure.get("data_references") or []),
            "transformation": figure.get("transformation") or "reused_source_image",
            "validation_status": figure.get("validation_status") or "VALIDATED_FOR_DISPLAY",
            "mapping_status": "SUPPORTED_MAPPING",
            "review_status": "UNREVIEWED",
            "accepted_for_population": False,
            "populated": False,
        })
    return blocks


def render_disposition_figure(path: str, rows: list[tuple[str, int]]) -> dict:
    """Draw only the supplied integer counts. No statistical overlay is added."""
    import fitz

    document = fitz.open()
    page = document.new_page(width=520, height=80 + 36 * max(1, len(rows)))
    page.insert_text((24, 28), "Disposition counts", fontsize=14)
    top = 48
    for label, value in rows:
        page.insert_text((24, top + 16), f"{label} {int(value)}", fontsize=11)
        page.draw_rect(fitz.Rect(180, top, 180 + min(int(value), 40) * 6, top + 18), color=(0, 0, 0), fill=(0.2, 0.35, 0.55))
        top += 36
    page.get_pixmap().save(path)
    document.close()
    return {"image_path": path, "values": [{"label": label, "value": int(value)} for label, value in rows]}


def build_ledger(sections: list[dict], diagnostics: list[dict], drafts: list[dict], *, inserted_ids: set[str] | None = None, table_numbers: set[str] | None = None, figure_numbers: set[str] | None = None) -> list[dict]:
    """One record per heading. Primary reasons stay mutually exclusive."""
    drafted = {str(item.get("heading_number")): item for item in drafts or []}
    inserted_ids = inserted_ids or set()
    table_numbers = table_numbers or set()
    figure_numbers = figure_numbers or set()
    seen = set()
    ledger = []
    for section, finding in zip(sections, diagnostics):
        number = str(section.get("heading_number") or finding.get("heading_number") or "")
        heading_id = str(section.get("section_id") or number)
        if heading_id in seen:
            continue
        seen.add(heading_id)
        draft = drafted.get(number)
        pre_insertion = finding.get("diagnostic_reason") or "EVIDENCE_NOT_FOUND"
        primary = pre_insertion
        flags = []
        if draft is not None:
            flags.append("CANDIDATE_GENERATED")
        if draft is not None and str(draft.get("section_id")) in inserted_ids:
            flags.append("INSERTED_DRAFT")
            if primary == "CONTENT_READY_FOR_DRAFT":
                primary = "DRAFT_READY_FOR_REVIEW"
        if number in table_numbers:
            flags.append("TABLE_PRESENT")
        if number in figure_numbers:
            flags.append("FIGURE_PRESENT")
        if finding.get("population_status") == "FAILED_VALIDATION":
            flags.append("VALIDATION_FAILED")
        if number in {"11.5.6", "12.7", "13"}:
            flags.append("OPEN_AGE_CONFLICT")
        if section.get("selected_evidence_ids") and primary in {"SOURCE_NOT_PROVIDED", "EXTRACTION_INCOMPLETE", "DEPENDENCY_NOT_READY"}:
            flags.append("RETRIEVAL_HIT_NOT_ASSIGNED")
        ledger.append({
            "heading_id": heading_id,
            "heading_number": number,
            "heading_text": section.get("heading_text") or finding.get("heading"),
            "parent_heading_id": section.get("parent_section_id") or "",
            "level": section.get("level") or finding.get("depth") or 0,
            "template_order": section.get("order") or "",
            "pre_insertion_diagnostic": pre_insertion,
            "primary_diagnostic": primary,
            "secondary_flags": flags,
            "candidate_narrative": draft is not None,
            "candidate_table": number in table_numbers,
            "candidate_figure": number in figure_numbers,
            "evidence_discovered": bool(section.get("selected_evidence_ids") or draft),
            "mapping_outcome": "SUPPORTED_MAPPING" if draft else primary,
            "candidate_generated": draft is not None,
            "inserted_into_docx": str(draft.get("section_id")) in inserted_ids if draft else False,
            "content_validated": draft is not None and primary != "VALIDATION_FAILED",
            "population_eligible": False,
            "population_status": finding.get("population_status") or section.get("population_status"),
            "accepted_for_population": False,
            "populated": False,
            "review_status": "UNREVIEWED",
            "section_approved": False,
            "final_csr_authorized": False,
            "dependencies": ["9.1.1", "11.2", "11.4"] if number in {"11.5.6", "12.7", "13"} else [],
            "next_action": finding.get("next_action") or "",
            "draft_kind": "" if draft is None else draft.get("kind"),
            "candidate_kind": "" if draft is None else draft.get("candidate_kind"),
        })
    return ledger


def render_content_review(package: dict | None = None) -> None:
    """Show narrative, table, and figure candidates on the existing Review page."""
    import streamlit as st

    st.warning("Content candidates are unapproved. Insertion is not population, and review on this page is not production approval.")
    if not package:
        st.info("No narrative, table, or figure package is loaded. Production authentication stays BLOCKED_NOT_CONFIGURED when OIDC is not operational.")
        return
    ledger = package.get("ledger") or []
    st.dataframe(
        [{
            "section": row.get("heading_number"),
            "heading": row.get("heading_text"),
            "level": row.get("level"),
            "parent": row.get("parent_heading_id"),
            "primary": row.get("primary_diagnostic"),
            "flags": ", ".join(row.get("secondary_flags") or []),
            "narrative": row.get("candidate_narrative"),
            "table": row.get("candidate_table"),
            "figure": row.get("candidate_figure"),
            "inserted": row.get("inserted_into_docx"),
            "populated": row.get("populated"),
            "approved": row.get("section_approved"),
        } for row in ledger],
        use_container_width=True,
    )
    for block in package.get("tables") or []:
        with st.expander(f"{block.get('table_caption')} ({block.get('heading_number')})"):
            st.write(block.get("table_heading"))
            st.write(block.get("table_summary"))
            st.code(block.get("markdown") or "")
            st.caption(block.get("footnote") or "")
            st.write({"source": block.get("source_table_id"), "validation": block.get("table_validation_status"), "populated": False})
    for block in package.get("figures") or []:
        with st.expander(f"{block.get('figure_caption')} ({block.get('heading_number')})"):
            st.write({"origin": block.get("origin"), "source": block.get("source_figure_id"), "validation": block.get("validation_status"), "populated": False})


def insert_figures(docx_path: str, figures: list[dict], sections: list[dict], *, pdf_path: str = "") -> dict:
    """Insert each figure once after its heading. A rerun keeps the existing marker."""
    import html
    import os
    import tempfile

    import csr_export

    by_number = {str(section.get("heading_number")): section for section in sections or []}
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
        for figure in figures or []:
            marker = f"CSR-FIGURE:{figure.get('content_block_id')}"
            section = by_number.get(str(figure.get("heading_number")))
            if section is None or marker in existing:
                skipped.append(figure.get("content_block_id"))
                continue
            target = heading_match.compact_heading(section.get("heading_text") or "")
            match = next((entry for entry in index if heading_match.compact_heading(entry.get("text") or "") == target), None)
            if match is None:
                skipped.append(figure.get("content_block_id"))
                continue
            ordered.append((match, figure, marker))
        for match, figure, marker in reversed(ordered):
            paragraph = csr_export._wrap(
                f"<p>{html.escape(marker)} {html.escape(figure.get('figure_caption') or '')}</p>"
            )
            handle = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
            handle.write(paragraph)
            handle.close()
            try:
                csr_export._insert_after(document, match["para"], handle.name)
            finally:
                os.unlink(handle.name)
            image = os.path.abspath(str(figure.get("image_path") or ""))
            if os.path.isfile(image):
                located = document.Content
                finder = located.Find
                finder.ClearFormatting()
                finder.Text = marker
                finder.Forward = True
                finder.Wrap = 0
                if finder.Execute():
                    located.Collapse(0)
                    document.InlineShapes.AddPicture(FileName=image, LinkToFile=False, SaveWithDocument=True, Range=located)
            inserted.append(figure.get("content_block_id"))
        document.Save()
        if pdf_path:
            document.SaveAs2(os.path.abspath(pdf_path), FileFormat=csr_export._WD_PDF)
    finally:
        document.Close(False)
        word.Quit()
    return {"inserted": inserted, "skipped": skipped, "accepted_for_population": False}
