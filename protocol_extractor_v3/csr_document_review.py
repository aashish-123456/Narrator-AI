"""Review package for a document already loaded by the extraction UI.

Source locations come from the loaded pages. A missing page is reported as
unavailable. Eligibility does not authorize population, and the review buttons
use the existing fail-closed decision path.
"""
from __future__ import annotations

import re

import csr_content_quality as quality
import csr_evidence_coverage as coverage
import csr_population_engine as population
import csr_section_review as section_review

VERSION = "CSR_DOCUMENT_REVIEW_V1"
_SECTION_LINE = re.compile(r"^section:\s*([0-9]+(?:\.[0-9]+)*)\s*$", re.I)
_STUDY_LINE = re.compile(r"^study id:\s*(.+?)\s*$", re.I)


def _study_id(result, page_text: str) -> str:
    meta = getattr(result, "metadata", None) or {}
    fields = meta.get("fields") if isinstance(meta, dict) else {}
    fields = fields if isinstance(fields, dict) else meta if isinstance(meta, dict) else {}
    found = str(fields.get("study_id") or fields.get("protocol_number") or "").strip()
    if found:
        return found
    for line in page_text.splitlines():
        match = _STUDY_LINE.match(line.strip())
        if match:
            return match.group(1).strip()
    return ""


def evidence_from_loaded_document(result) -> dict:
    """Evidence rows from extracted region text. Pages are not guessed."""
    pages = []
    for page in getattr(result, "pages", None) or []:
        lines = []
        for region in page.regions or []:
            text = (region.text or region.description or "").strip()
            if text:
                lines.extend(text.splitlines())
        pages.append((page.number, lines))
    joined = "\n".join(line for _, lines in pages for line in lines)
    study_id = _study_id(result, joined)
    rows = []
    index = 1
    filename = getattr(result, "filename", "") or ""
    for page_number, lines in pages:
        pending = ""
        for raw in lines:
            line = " ".join(raw.split()).strip()
            if not line:
                continue
            match = _SECTION_LINE.match(line)
            if match:
                if pending:
                    rows.append(_failed(study_id, filename, page_number, pending, index))
                    index += 1
                pending = match.group(1)
                continue
            if _STUDY_LINE.match(line):
                continue
            if not pending:
                continue
            applicability = "NOT_APPLICABLE" if "not applicable" in line.casefold() else ""
            rows.append({
                "evidence_id": f"EV-LOADED-{index:04d}",
                "study_id": study_id,
                "document_name": filename,
                "document_version": str(getattr(result, "document_id", "") or ""),
                "page_number": page_number,
                "heading_numbers": [pending],
                "full_text": line,
                "extraction_status": "PARSED",
                "applicability": applicability,
                "origin": "extracted_region",
            })
            index += 1
            pending = ""
        if pending:
            rows.append(_failed(study_id, filename, page_number, pending, index))
            index += 1
    return {
        "study_id": study_id,
        "document_id": str(getattr(result, "document_id", "") or ""),
        "filename": filename,
        "evidence_rows": rows,
        "locations_invented": False,
    }


def _failed(study_id: str, filename: str, page_number: int, heading: str, index: int) -> dict:
    return {
        "evidence_id": f"EV-LOADED-{index:04d}",
        "study_id": study_id,
        "document_name": filename,
        "page_number": page_number,
        "heading_numbers": [heading],
        "full_text": "",
        "extraction_status": "FAILED",
        "origin": "extracted_region",
    }


def build_review_package(result, *, sections: list[dict] | None = None) -> dict:
    """Coverage, packets, and queue items for the loaded document."""
    loaded = evidence_from_loaded_document(result)
    study_id = loaded["study_id"]
    evidence_rows = loaded["evidence_rows"]
    if sections is None:
        sections = [
            {
                "section_id": number,
                "heading_number": number,
                "heading_text": "",
                "expected_source_types": ["LOADED_DOCUMENT"],
                "population_status": "NOT_APPLICABLE" if any(
                    row.get("applicability") == "NOT_APPLICABLE" and number in (row.get("heading_numbers") or [])
                    for row in evidence_rows
                ) else "REVIEW_REQUIRED",
            }
            for number in sorted({str(item) for row in evidence_rows for item in (row.get("heading_numbers") or [])})
        ]
    drafts = []
    for section in sections:
        draft = population.draft_for_heading(section, evidence_rows, study_id=study_id)
        if draft:
            drafts.append(draft)
    covered = coverage.coverage_for_study(
        study_id=study_id,
        sections=sections,
        evidence_rows=evidence_rows,
        drafts=[{"heading_number": item.get("heading_number"), "text": item.get("text")} for item in drafts],
        sources=[{"study_id": study_id, "document_name": loaded["filename"]}] if loaded["filename"] else [],
    )
    by_heading = {str(item.get("heading_number")): item for item in drafts}
    texts = {row.get("evidence_id"): row.get("full_text") or "" for row in evidence_rows}
    items = []
    packets = []
    for row in covered:
        draft = by_heading.get(str(row.get("heading_number"))) or {}
        conflicts = ["UNRESOLVED_CONFLICT"] if row.get("coverage_stage") == "INSUFFICIENT_OR_CONTRADICTORY" else []
        findings = list(row.get("validation_findings") or [])
        if row.get("coverage_stage") == "EXTRACTION_FAILED":
            findings.append("EXTRACTION_FAILED")
        missing = ["SOURCE_GAP"] if row.get("coverage_stage") in {"NO_DOCUMENT_SUPPLIED", "EVIDENCE_NOT_FOUND", "NOT_MAPPED"} else []
        status = "NOT_APPLICABLE" if row.get("coverage_stage") == "EXPLICITLY_NOT_APPLICABLE" else (
            "BLOCKED_MISSING_EVIDENCE" if missing else "REVIEW_REQUIRED"
        )
        item = section_review.build_queue_item(
            {
                "section_id": row.get("section_id"),
                "heading_number": row.get("heading_number"),
                "heading_text": row.get("heading_text"),
                "population_status": status,
                "candidate_text": draft.get("text") or "",
                "candidate_kind": draft.get("candidate_kind") or "none",
                "selected_evidence_ids": row.get("evidence_ids") or [],
                "evidence_study_ids": [study_id] if study_id and row.get("evidence_ids") else [],
                "conflicts": conflicts,
                "missing_evidence": missing,
                "validation_findings": findings,
            },
            study_id=study_id,
            package_id=loaded["document_id"] or study_id,
            evidence_text=texts,
        )
        items.append(item)
        packet = coverage.review_packet(row, evidence_rows, {"text": draft.get("text") or "", "candidate_kind": draft.get("candidate_kind") or "none"})
        packet["content_hash"] = item["candidate_hash"]
        packet["evidence_hash"] = item["evidence_hash"]
        packet["human_review_status"] = "NOT_REVIEWED"
        packet["eligible_for_population"] = False
        packets.append(packet)
    return {
        "version": VERSION,
        "loaded": loaded,
        "summary": coverage.summarize_coverage(covered),
        "rows": covered,
        "gaps": coverage.source_gaps(covered),
        "items": items,
        "packets": packets,
        "ledger": section_review.new_ledger(),
        "accepted_for_population": False,
        "populated": 0,
    }


def record_decision(package: dict, item: dict, action: str, comment: str, *, now: str,
                    presented_candidate_hash: str, presented_evidence_hash: str,
                    reviewer: dict | None = None) -> dict:
    """Record through the existing ledger. The UI path sends no invented identity."""
    ledger = package.setdefault("ledger", section_review.new_ledger())
    result = coverage.apply_review(
        ledger,
        item,
        action,
        reviewer=reviewer if reviewer is not None else {"kind": "authenticated", "claims": {}},
        rationale=comment,
        presented_candidate_hash=presented_candidate_hash,
        presented_evidence_hash=presented_evidence_hash,
        now=now,
    )
    result["accepted_for_population"] = False
    return result


def render_loaded_review(result) -> None:
    """Section review for the open document. Buttons are not the authorization control."""
    import streamlit as st

    document_id = str(getattr(result, "document_id", "") or "")
    cached = st.session_state.get("csr_loaded_review")
    if not cached or cached.get("loaded", {}).get("document_id") != document_id:
        cached = build_review_package(result)
        st.session_state["csr_loaded_review"] = cached
    st.session_state["csr_coverage_report"] = cached
    st.session_state["csr_section_review_items"] = cached.get("items") or []
    st.session_state["csr_section_review_ledger"] = cached.get("ledger")
    st.markdown("**Loaded document review**")
    st.caption(f"{cached.get('loaded', {}).get('filename') or 'document'} · study {cached.get('loaded', {}).get('study_id') or 'not identified'}")
    packets = cached.get("packets") or []
    if not packets:
        st.info("The loaded document has no section-labelled source statements.")
        return
    labels = [f"{item.get('heading_number')} · {item.get('generated_origin')}" for item in packets]
    choice = st.selectbox("CSR section", range(len(packets)), format_func=lambda index: labels[index], key="csr_loaded_section")
    packet = packets[choice]
    item = cached["items"][choice]
    left, right = st.columns(2)
    with left:
        st.markdown("**Model or drafted text**")
        st.text(packet.get("generated_text") or "(no draft)")
        st.caption(f"Origin: {packet.get('generated_origin')} · content {packet.get('content_hash', '')[:12]}")
    with right:
        st.markdown("**Extracted source**")
        for excerpt in packet.get("source_excerpts") or []:
            st.markdown(f"`{excerpt.get('evidence_id')}` · {excerpt.get('location')}")
            st.text(excerpt.get("text") or "(empty extraction)")
            st.caption("Origin: source")
        if not packet.get("source_excerpts"):
            st.caption("No source excerpt is assigned. Location unavailable.")
    if packet.get("conflicts"):
        st.error("Conflicting source values are unresolved. Neither value is selected.")
    findings = packet.get("validation_findings") or []
    if findings:
        st.warning("Validation: " + ", ".join(str(item) for item in findings))
    st.caption("Eligibility does not authorize population. Authenticated acceptance is unavailable until OIDC is configured.")
    comment = st.text_area("Review comment", key=f"csr_comment_{item.get('section_id')}")
    action = st.selectbox("Decision", sorted(section_review.ACTIONS), key=f"csr_action_{item.get('section_id')}")
    if st.button("Submit decision", key=f"csr_submit_{item.get('section_id')}"):
        decision = record_decision(
            cached, item, action, comment,
            now=st.session_state.get("csr_review_now") or "2026-10-20T08:00:00+0000",
            presented_candidate_hash=item.get("candidate_hash") or "",
            presented_evidence_hash=item.get("evidence_hash") or "",
        )
        st.session_state["csr_last_decision"] = {
            "reason": decision.get("reason"),
            "persisted": decision.get("persisted"),
            "accepted_for_population": False,
        }
    last = st.session_state.get("csr_last_decision")
    if last:
        st.error(f"Decision result: {last.get('reason')}. Persisted: {last.get('persisted')}. Population: {last.get('accepted_for_population')}.")
