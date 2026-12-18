"""Study-package dependency report.

The advisory export default is unchanged. This report says whether a matched
protocol, SAP, and TLF are present before anyone treats a package as ready.
"""
from __future__ import annotations

import os


def enforcement_mode() -> str:
    enforced = os.environ.get("CSR_ENFORCE_STUDY_PACKAGE", "0").strip().lower() in {"1", "true", "yes", "on"}
    return "HARD_BLOCK" if enforced else "ADVISORY"


def dependency_report(assessment) -> dict:
    documents = list(getattr(assessment, "documents", []) or [])
    canonical = getattr(assessment, "canonical", {}) or {}
    study_id = canonical.get("study_id") or canonical.get("protocol_number") or ""

    def matched(kind: str) -> bool:
        return any(
            str(getattr(doc, "source_type", "")).lower() == kind
            and getattr(doc, "identity_status", "") in {"MATCH", "ACCEPTED_FOR_PACKAGE"}
            for doc in documents
        )

    present = {str(item).lower() for item in (getattr(assessment, "present_types", []) or [])}
    verified_protocol = bool(study_id) and "protocol" in present

    conflicts = [
        {
            "filename": getattr(doc, "filename", ""),
            "identity_status": getattr(doc, "identity_status", ""),
            "candidates": list(getattr(doc, "study_id_candidates", []) or []),
        }
        for doc in documents
        if getattr(doc, "identity_status", "") in {"FOREIGN", "UNKNOWN", "AMBIGUOUS", "CONFLICT"}
    ]
    allowed, reason = assessment.can_generate()
    return {
        "canonical_study_id": study_id,
        "package_status": getattr(assessment, "package_status", ""),
        "verified_protocol": verified_protocol,
        "matched_sap": matched("sap"),
        "matched_tlf": matched("tlf"),
        "unresolved_conflicts": conflicts,
        "can_generate": allowed,
        "can_generate_reason": reason,
        "enforcement_mode": enforcement_mode(),
        "hard_block_active": enforcement_mode() == "HARD_BLOCK",
        "accepted_for_population": False,
    }


def _page_lines(result) -> list[tuple[int, str]]:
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


def supported_objectives(package_docs, assessment):
    """Quote matched protocol lines into a draft objectives item.

    Returns None when the package cannot generate. The text is copied from the
    protocol text layer and labelled as an unapproved draft.
    """
    allowed, _reason = assessment.can_generate()
    if not allowed:
        return None
    matched_names = {
        getattr(doc, "filename", "")
        for doc in (getattr(assessment, "documents", []) or [])
        if getattr(doc, "identity_status", "") in {"MATCH", "ACCEPTED_FOR_PACKAGE"}
    }
    study_id = (getattr(assessment, "canonical", {}) or {}).get("study_id") or ""
    quoted = []
    for item in package_docs:
        if item.get("name") not in matched_names and (item.get("kind") or "").lower() != "protocol":
            continue
        for number, text in _page_lines(item.get("result"))[:12]:
            quoted.append(f"{text} Source: {item.get('name')} page {number}.")
    if not quoted:
        return None
    from csr_assembly import CSRItem

    return CSRItem(
        key="obj_supported_draft",
        source="protocol",
        section="8",
        section_name="Study Objectives",
        name=f"Protocol statements for {study_id}",
        markdown="Draft, not approved.\n\n" + "\n\n".join(quoted),
    )
