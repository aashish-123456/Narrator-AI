"""Post-extraction CSR assembly. Consumes stored evidence rows and does not re-extract PDFs.

No Jev SDK is installed in this repository. When CSR_POST_EXTRACTION_USE_LLM is enabled
and no client is supplied, drafting uses the local Ollama assembly client. The default
path is deterministic and does not call a model. A caller-supplied client remains available
for tests. An unset assembly model does not fall back to a hosted service.
"""
from __future__ import annotations

import copy
import os
import re

PIPELINE_VERSION = "CSR_POST_EXTRACTION_V1"
QUARANTINED_IDS = {"Q-S3", "Q-S4", "Q-S5", "Q-S4-DUPLICATE-ROW-RECOVERY"}
FOOTNOTE_STATES = {"ABSENT", "PRESENT_EMPTY", "PRESENT", "NOT_EXTRACTED", "NOT_REVIEWED"}


def llm_requested() -> bool:
    return os.getenv("CSR_POST_EXTRACTION_USE_LLM", "").strip().lower() in {"1", "true", "yes", "on"}


def classify_footnotes(row: dict, structured) -> tuple:
    """Keep absent, empty, failed, and unreviewed footnotes distinct.

    A missing key is not an empty footnote list. Null and a failed extraction
    stay NOT_EXTRACTED. Text that has not been accepted stays NOT_REVIEWED.
    """
    warnings = []
    if isinstance(row.get("warnings"), list):
        warnings.extend(row["warnings"])
    if isinstance(structured, dict) and isinstance(structured.get("warnings"), list):
        warnings.extend(structured["warnings"])
    explicit = None
    if isinstance(structured, dict) and structured.get("footnotes_state") in FOOTNOTE_STATES:
        explicit = structured.get("footnotes_state")
    elif row.get("footnotes_state") in FOOTNOTE_STATES:
        explicit = row.get("footnotes_state")
    if explicit:
        return _coerce_footnote_state(explicit, _footnote_value(row, structured))
    if isinstance(structured, dict) and "footnotes" in structured:
        return _footnote_from_value(structured.get("footnotes"))
    if "FOOTNOTES_NOT_EXTRACTED" in warnings:
        return None, "NOT_EXTRACTED"
    if "FOOTNOTES_NOT_REVIEWED" in warnings:
        value = _footnote_value(row, structured)
        return (list(value) if isinstance(value, list) else None), "NOT_REVIEWED"
    if "footnotes" in row:
        return _footnote_from_value(row.get("footnotes"))
    return None, "ABSENT"


def _footnote_value(row: dict, structured):
    if isinstance(structured, dict) and "footnotes" in structured:
        return structured.get("footnotes")
    if "footnotes" in row:
        return row.get("footnotes")
    return None


def _footnote_from_value(value) -> tuple:
    if value is None:
        return None, "NOT_EXTRACTED"
    if isinstance(value, list) and not value:
        return [], "PRESENT_EMPTY"
    if isinstance(value, list):
        return list(value), "PRESENT"
    return None, "NOT_EXTRACTED"


def _coerce_footnote_state(state: str, value) -> tuple:
    if state == "ABSENT":
        return None, "ABSENT"
    if state == "NOT_EXTRACTED":
        return None, "NOT_EXTRACTED"
    if state == "PRESENT_EMPTY":
        return [], "PRESENT_EMPTY"
    if state == "PRESENT":
        return (list(value) if isinstance(value, list) else []), "PRESENT"
    if state == "NOT_REVIEWED":
        return (list(value) if isinstance(value, list) else None), "NOT_REVIEWED"
    return None, "ABSENT"


def normalize_evidence(rows: list[dict]) -> list[dict]:
    """Adapt evidence-store rows. Original IDs and grids are kept."""
    normalized = []
    for row in rows or []:
        structured = row.get("structured_content")
        grid = None
        if isinstance(structured, dict):
            grid = structured.get("grid") or structured.get("table_grid") or structured.get("rows")
        footnotes, footnotes_state = classify_footnotes(row, structured if isinstance(structured, dict) else None)
        original_table, table_preservation_status = _copy_stored_table(row, structured)
        normalized.append({
            "evidence_id": row.get("evidence_id") or "",
            "document_id": row.get("document_id") or row.get("document_name") or "",
            "source_role": row.get("source_type") or row.get("source_role") or "",
            "study_id": row.get("study_id") or "",
            "page_number": row.get("page_number"),
            "content_type": row.get("content_type") or "",
            "text": row.get("full_text") or row.get("text") or "",
            "title": row.get("title") or "",
            "caption": row.get("caption") or "",
            "grid": grid,
            "footnotes": footnotes,
            "footnotes_state": footnotes_state,
            "fact_status": row.get("fact_status") or "",
            "identity_status": row.get("identity_status") or "",
            "validation_status": row.get("validation_status") or "",
            "extraction_method": row.get("extraction_method") or "",
            "domain": row.get("domain") or "",
            "covers_general_adverse_events": row.get("covers_general_adverse_events") is True,
            "applicability": row.get("applicability") or "",
            "heading_number": str(row.get("heading_number") or ""),
            "quarantined": (row.get("evidence_id") or "") in QUARANTINED_IDS or bool(row.get("quarantined")),
            "metadata_gaps": _metadata_gaps(row),
            "original_table": original_table,
            "table_preservation_status": table_preservation_status,
            "document_name": row.get("document_name") if "document_name" in row else None,
            "document_hash": row.get("document_hash") if "document_hash" in row else None,
            "page_range": row.get("page_range") if "page_range" in row else None,
            "original_heading": row.get("original_heading") if "original_heading" in row else None,
            "original_order": row.get("original_order") if "original_order" in row else None,
            "source_origin": row.get("source_origin") if "source_origin" in row else None,
        })
    return normalized


def _copy_stored_table(row: dict, structured) -> tuple:
    """Copy headers and rows as stored. An incomplete object is not repaired."""
    if isinstance(structured, dict) and "table" in structured:
        candidate = structured.get("table")
    elif "original_table" in row:
        candidate = row.get("original_table")
    else:
        return None, "ABSENT"
    if not isinstance(candidate, dict):
        return None, "INCOMPLETE"
    if not isinstance(candidate.get("headers"), list) or not isinstance(candidate.get("rows"), list):
        return None, "INCOMPLETE"
    return copy.deepcopy(candidate), "PRESERVED"


def _metadata_gaps(row: dict) -> list[str]:
    gaps = []
    for key in ("evidence_id", "source_type", "page_number", "content_type"):
        if row.get(key) in (None, ""):
            gaps.append("MISSING_" + key.upper())
    return gaps


def heading_contract(number: str, title: str, parent_number: str = "") -> dict:
    """Wrap the existing template-contract engine and add the post-extraction fields."""
    import csr_template_intelligence as templates
    import csr_ich_e3_guidance as ich
    base = templates.contract_for_heading(number, title, parent_number).to_dict()
    observed = _needs_observed_result(title)
    # ICH E3 is the content anchor: its per-section guidance gives a rich retrieval query,
    # the concepts the RIGHT source text contains, and the concepts that signal content
    # belonging to a DIFFERENT section (so we don't pull e.g. SAE text into Sample Size).
    ich_concepts = ich.concepts_for(number, title)
    merged_concepts = list(dict.fromkeys(ich_concepts + _concepts(title)))
    base.update({
        "pipeline_version": PIPELINE_VERSION,
        "section_purpose": base.get("heading_purpose") or title,
        "expected_narrative_depth": "subsection",
        "required_source_roles": ["TLF"] if observed else list(base.get("expected_source_types") or []),
        "optional_source_roles": ["PROTOCOL", "SAP"],
        "retrieval_concepts": merged_concepts,
        "ich_concepts": ich_concepts,
        "ich_query": ich.retrieval_query(number, title),
        "ich_exclude": ich.exclude_for(number, title),
        "ich_primary_source": ich.primary_source(number, title),
        "accept_pattern": (base.get("required_content_concepts") or [""])[0],
        "reject_pattern": (base.get("excluded_content_concepts") or [""])[0],
        "table_summary_policy": "TITLE_SUMMARY_ORIGINAL_GRID_CAPTION",
        "dependencies": list(base.get("cross_section_dependencies") or []),
        "validation_requirements": [
            "EVIDENCE_ID", "SOURCE_ROLE", "NO_INVENTED_NUMBER", "NO_QUARANTINE", "NO_ZERO_FROM_ABSENCE"
        ],
        "missing_evidence_policy": "BLOCKED_MISSING_EVIDENCE" if observed else base.get("missing_evidence_behavior"),
        "conflict_policy": "RETAIN_AND_REVIEW",
        "prohibited_inferences": [
            "Do not treat a missing result table as a zero-event finding.",
            "Do not treat a financing statement as legal sponsor identity.",
            "Do not resolve SAE or HD-WLE by a global substitution.",
        ],
    })
    return base


def heading_intent(contract: dict, siblings: list[str] | None = None) -> dict:
    title = contract.get("heading_title") or ""
    observed = _needs_observed_result(title)
    return {
        "heading_id": contract.get("heading_id"),
        "heading_number": contract.get("heading_number"),
        "question": f"What {title.lower()} information is supported for this heading only?",
        "detail_level": contract.get("expected_narrative_depth"),
        "required_source_roles": contract.get("required_source_roles") or [],
        "needs_narrative": True,
        "needs_table": observed,
        "needs_figure": False,
        "retrieval_concepts": contract.get("retrieval_concepts") or [],
        "ich_concepts": contract.get("ich_concepts") or [],
        "ich_query": contract.get("ich_query") or "",
        "ich_exclude": contract.get("ich_exclude") or [],
        "ich_primary_source": contract.get("ich_primary_source") or "",
        "accept_pattern": contract.get("accept_pattern") or "",
        "reject_pattern": contract.get("reject_pattern") or "",
        "domain": contract.get("domain") or "",
        "sibling_titles": list(siblings or []),
        "sufficient_when": "An identity-acceptable observed TLF artifact is present." if observed
        else "A same-study planned passage is present.",
        "prohibited_inferences": contract.get("prohibited_inferences") or [],
    }


_DOMAIN_REQUIREMENTS = {"ae", "sae", "death", "labs", "vitals", "exposure", "efficacy"}


def _evidence_domains(item: dict) -> set[str]:
    """Label a row from its stored domain, caption, and explicit clinical terms.

    A serious-adverse-event phrase does not by itself count as a general
    adverse-event table. General adverse-event coverage has to remain after
    that phrase is removed, or be stated by covers_general_adverse_events.
    """
    labels = set()
    stored = str(item.get("domain") or "").casefold()
    if stored in (_DOMAIN_REQUIREMENTS - {"ae"}) or stored == "demographics":
        labels.add(stored)
    if item.get("covers_general_adverse_events") is True:
        labels.add("ae")
    text = " ".join([
        item.get("title") or "", item.get("caption") or "", item.get("text") or "",
    ])
    if re.search(r"serious\s+adverse|\bsae\b", text, re.I):
        labels.add("sae")
    if re.search(r"\b(deaths?|cause\s+of\s+death|fatal|mortalit)\b", text, re.I):
        labels.add("death")
    general = re.sub(r"serious\s+adverse\s+events?", " ", text, flags=re.I)
    general = re.sub(r"\bsae\b", " ", general, flags=re.I)
    if re.search(r"adverse\s+events?|\bae\b|\bteae\b|treatment[- ]emergent|preferred\s+term", general, re.I):
        labels.add("ae")
    if re.search(r"h?emoglob|laborator|h?ematolog|neutrophil|platelet|creatinine", text, re.I):
        labels.add("labs")
    if re.search(r"blood\s+pressure|systolic|diastolic|vital\s+sign|heart\s+rate", text, re.I):
        labels.add("vitals")
    if re.search(r"\bexposure\b|number\s+exposed|extent\s+of\s+exposure", text, re.I):
        labels.add("exposure")
    if re.search(r"\befficacy\b|primary\s+endpoint|response\s+rate", text, re.I):
        labels.add("efficacy")
    if re.search(r"\bage\b|\byears\b|baseline", text, re.I):
        labels.add("demographics")
    return labels


def _constraint_failure(domain: str, labels: set[str]) -> str:
    """Return why a table cannot satisfy this heading, or an empty string."""
    if domain not in _DOMAIN_REQUIREMENTS:
        return ""
    if domain == "ae":
        if "ae" in labels:
            return ""
        if "sae" in labels:
            return "SAE_ONLY_DOES_NOT_COVER_GENERAL_AE"
        return "DOMAIN_MISMATCH"
    if domain not in labels:
        return "DOMAIN_MISMATCH"
    return ""


def retrieve(intent: dict, evidence: list[dict], *, study_id: str = "") -> dict:
    concepts = [item.casefold() for item in intent.get("retrieval_concepts") or []]
    ich_inc = [c.casefold() for c in intent.get("ich_concepts") or []]
    ich_ex = [e.casefold() for e in intent.get("ich_exclude") or []]
    accept = intent.get("accept_pattern") or ""
    reject = intent.get("reject_pattern") or ""
    narrative, tables, rejected = [], [], []
    ranked = {"PROTOCOL": [], "SAP": [], "TLF": []}
    for item in evidence:
        if item.get("quarantined"):
            rejected.append({"evidence_id": item.get("evidence_id"), "reason": "QUARANTINED"})
            continue
        if study_id and item.get("study_id") and item.get("study_id") != study_id:
            rejected.append({"evidence_id": item.get("evidence_id"), "reason": "FOREIGN_OR_OTHER_STUDY"})
            continue
        if item.get("applicability") == "NOT_APPLICABLE" and str(item.get("heading_number") or "") != str(intent.get("heading_number") or ""):
            rejected.append({"evidence_id": item.get("evidence_id"), "reason": "NOT_APPLICABLE_FOR_ANOTHER_HEADING"})
            continue
        haystack = " ".join([
            item.get("title") or "", item.get("text") or "", item.get("caption") or "",
        ]).casefold()
        # ICH E3 wrong-section guard: the chunk reads like a DIFFERENT section (hits an
        # exclude concept) and shows no genuine ICH concept for THIS section -> drop it.
        # This is what stops a generic title word (e.g. "Determination") from pulling SAE
        # text into §9.7.2, or drug/AE boilerplate into the wrong methods section.
        if ich_ex and any(e in haystack for e in ich_ex) and not any(c in haystack for c in ich_inc):
            rejected.append({"evidence_id": item.get("evidence_id"), "reason": "ICH_WRONG_SECTION"})
            continue
        role = item.get("source_role")
        matched = _concept_match(haystack, concepts, accept)
        if role == "TLF":
            matched = _strong_pattern_match(haystack, accept) or _strong_concept(haystack, concepts)
        labels = _evidence_domains(item)
        failure = _constraint_failure(intent.get("domain") or "", labels)
        if role == "TLF" and (intent.get("domain") or "") in _DOMAIN_REQUIREMENTS:
            if failure:
                if matched:
                    rejected.append({"evidence_id": item.get("evidence_id"), "reason": failure})
                continue
            matched = True
        if not matched:
            continue
        if reject and _pattern_hit(haystack, reject) and role == "TLF":
            rejected.append({"evidence_id": item.get("evidence_id"), "reason": "REJECTED_BY_HEADING_CONTRACT"})
            continue
        if _sibling_only(haystack, intent.get("sibling_titles") or [], concepts):
            rejected.append({"evidence_id": item.get("evidence_id"), "reason": "BELONGS_TO_ANOTHER_HEADING"})
            continue
        kind = item.get("content_type")
        if role in {"PROTOCOL", "SAP"}:
            ranked[role].append((_match_score(haystack, concepts), item))
        elif role == "TLF" and (kind in {"TABLE", "FIGURE"} or item.get("grid") is not None):
            ranked["TLF"].append((_match_score(haystack, concepts), item))
    for role in ("PROTOCOL", "SAP"):
        ranked[role].sort(key=lambda pair: pair[0], reverse=True)
        narrative.extend(item for _score, item in ranked[role][:4])
    ranked["TLF"].sort(key=lambda pair: pair[0], reverse=True)
    tables.extend(item for _score, item in ranked["TLF"][:3])
    return {"narrative": narrative, "tables": tables, "rejected": rejected}


def evidence_packet(contract: dict, intent: dict, retrieved: dict) -> dict:
    tables = retrieved.get("tables") or []
    narrative = retrieved.get("narrative") or []
    missing = []
    if intent.get("needs_table") and not tables:
        missing.append("OBSERVED_TLF_RESULT")
    if not narrative and not tables:
        missing.append("NO_MATCHING_EXTRACTED_PASSAGE")
    identity_gaps = [item.get("evidence_id") for item in tables if not _identity_supported(item)]
    if identity_gaps:
        missing.append("TABLE_STUDY_ID_UNASSESSED")
    if "OBSERVED_TLF_RESULT" in missing:
        status = "BLOCKED_MISSING_EVIDENCE"
    elif missing:
        status = "REVIEW_REQUIRED"
    else:
        status = "READY_FOR_DRAFT"
    return {
        "heading_id": contract.get("heading_id"),
        "heading_number": contract.get("heading_number"),
        "status": status,
        "protocol": [item for item in narrative if item.get("source_role") == "PROTOCOL"],
        "sap": [item for item in narrative if item.get("source_role") == "SAP"],
        "tables": tables,
        "selection_reasons": [
            {"evidence_id": item.get("evidence_id"), "reason": "Concept match in extracted text",
             "source_role": item.get("source_role")}
            for item in narrative + tables
        ],
        "missing_evidence": missing,
        "conflicts": [],
        "extraction_warnings": [item.get("evidence_id") for item in narrative + tables if item.get("metadata_gaps")],
        "prohibited_inferences": intent.get("prohibited_inferences") or [],
        "review_required": True,
    }


def draft_section(packet: dict, *, client=None) -> dict:
    """Draft only from the approved packet. The default path does not call a model."""
    if llm_requested():
        active = client
        if active is None:
            import csr_local_assembly as local_assembly
            active = local_assembly.LocalAssemblyClient()
        try:
            raw = active.draft_packet(packet)
        except TimeoutError as exc:
            return {"status": "MODEL_TIMEOUT", "candidate_text": "", "claims": [], "detail": str(exc),
                    "model_invoked": True, "accepted_for_population": False, "fallback": None}
        if not isinstance(raw, dict):
            return {"status": "MODEL_INVALID", "candidate_text": "", "claims": [], "model_output": type(raw).__name__,
                    "model_invoked": True, "accepted_for_population": False, "fallback": None}
        raw["model_invoked"] = bool(raw.get("attempted", True))
        raw["accepted_for_population"] = False
        raw["fallback"] = None
        return raw
    return _deterministic_draft(packet)


def render_table_block(table: dict, summary_lines: list[str]) -> dict:
    """Keep the extracted grid object. Do not rebuild it as model prose."""
    title = table.get("title") or "Extracted table"
    footnotes, footnotes_state = classify_footnotes(table, table.get("structured_content") if isinstance(table.get("structured_content"), dict) else None)
    return {
        "title": title,
        "summary_lines": summary_lines,
        "grid": table.get("grid"),
        "caption": table.get("caption") or "",
        "footnotes": footnotes,
        "footnotes_state": footnotes_state,
        "evidence_id": table.get("evidence_id"),
        "original_table": copy.deepcopy(table.get("original_table")) if isinstance(table.get("original_table"), dict) else None,
        "grid_reconstructed": False,
    }


def export_table_block(block: dict, docx_path, pdf_path) -> dict:
    """Write one rendered table to DOCX and PDF and leave the production CSR untouched."""
    import fitz
    from docx import Document
    from pathlib import Path

    state = block.get("footnotes_state") or "ABSENT"
    notes = block.get("footnotes")
    grid = block.get("grid")
    if not grid and isinstance(block.get("original_table"), dict):
        stored = block["original_table"]
        grid = [list(stored.get("headers") or [])] + [list(row) for row in stored.get("rows") or []]
    lines = [block.get("title") or "Extracted table", f"Evidence: {block.get('evidence_id') or ''}"]
    for row in grid or []:
        lines.append(" | ".join("" if cell is None else str(cell) for cell in row))
    lines.append(f"Footnotes state: {state}")
    if state == "PRESENT" and isinstance(notes, list):
        lines.extend(str(note) for note in notes)
    elif state == "PRESENT_EMPTY":
        lines.append("Footnotes explicitly empty.")
    elif state == "ABSENT":
        lines.append("Footnotes absent from source.")
    elif state == "NOT_EXTRACTED":
        lines.append("Footnotes not extracted.")
    elif state == "NOT_REVIEWED":
        lines.append("Footnotes not yet reviewed.")
        if isinstance(notes, list):
            lines.extend(str(note) for note in notes)
    docx_path = Path(docx_path)
    pdf_path = Path(pdf_path)
    docx_path.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    document.add_heading(lines[0], level=1)
    for line in lines[1:]:
        document.add_paragraph(line)
    document.save(docx_path)
    pdf = fitz.open()
    page = pdf.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line[:140])
        y += 16
    pdf.save(pdf_path)
    pdf.close()
    return {
        "docx": str(docx_path),
        "pdf": str(pdf_path),
        "exporter": "csr_post_extraction.export_table_block",
        "production_fill_template": False,
        "lines": lines,
    }


def validate_candidate(packet: dict, draft: dict) -> dict:
    findings = []
    allowed = {item.get("evidence_id") for item in (packet.get("protocol") or []) + (packet.get("sap") or []) + (packet.get("tables") or [])}
    text = draft.get("candidate_text") or ""
    if packet.get("status") == "BLOCKED_MISSING_EVIDENCE" and re.search(r"\b(zero events?|no deaths|no serious)\b", text, re.I):
        findings.append("MISSING_EVIDENCE_TREATED_AS_ZERO")
    for claim in draft.get("claims") or []:
        for evidence_id in claim.get("evidence_ids") or []:
            if evidence_id not in allowed:
                findings.append("UNKNOWN_EVIDENCE_ID")
        for number in re.findall(r"\d+(?:\.\d+)?%?", claim.get("text") or ""):
            if number not in " ".join(item.get("text") or "" for item in packet.get("protocol", []) + packet.get("sap", []) + packet.get("tables", [])):
                findings.append("NUMBER_NOT_IN_SELECTED_EVIDENCE")
    for table in draft.get("table_blocks") or []:
        if table.get("grid_reconstructed"):
            findings.append("GRID_RECONSTRUCTED")
    return {
        "findings": findings,
        "deterministic_checks_passed": not findings,
        "eligible_for_population": False,
        "human_review_required": True,
        "csr_status": "REVIEW_REQUIRED",
        "section_status": packet.get("status"),
    }


def assemble_candidate(contract: dict, packet: dict, draft: dict, validation: dict) -> dict:
    return {
        "pipeline_version": PIPELINE_VERSION,
        "production_population_map_updated": False,
        "production_registry_updated": False,
        "docx_written": False,
        "csr_status": "REVIEW_REQUIRED",
        "sections": [{
            "heading_id": contract.get("heading_id"),
            "heading_number": contract.get("heading_number"),
            "heading_title": contract.get("heading_title"),
            "contract": {
                "purpose": contract.get("section_purpose"),
                "required_source_roles": contract.get("required_source_roles"),
            },
            "selected_evidence_ids": [row["evidence_id"] for row in packet.get("selection_reasons") or []],
            "candidate_text": draft.get("candidate_text"),
            "table_blocks": draft.get("table_blocks") or [],
            "claims": draft.get("claims") or [],
            "missing_evidence": packet.get("missing_evidence") or [],
            "validation": validation,
            "model_invoked": bool(draft.get("model_invoked")),
            "human_review_required": True,
        }],
    }


def run_template(evidence_rows: list[dict], *, study_id: str = "", headings=None) -> dict:
    """Apply the same contract, retrieval, and validation path to every template heading."""
    import csr_content_contracts as contracts
    rows = list(headings or contracts.CSR_HEADINGS)
    titles = {row[1] for row in rows}
    sections = []
    for row in rows:
        number, title = row[0], row[1]
        parent = row[2] if len(row) > 2 else ""
        siblings = [other for other in titles if other != title]
        outcome = run_heading(number, title, evidence_rows, parent=parent, study_id=study_id, siblings=siblings)
        section = outcome["candidate_map"]["sections"][0]
        sections.append({
            "heading_number": number,
            "heading_title": title,
            "status": section["validation"]["section_status"],
            "missing_evidence": section["missing_evidence"],
            "selected_evidence_ids": section["selected_evidence_ids"],
            "model_invoked": section["model_invoked"],
            "eligible_for_population": False,
        })
    return {
        "pipeline_version": PIPELINE_VERSION,
        "csr_status": "REVIEW_REQUIRED",
        "production_population_map_updated": False,
        "docx_written": False,
        "sections": sections,
    }


def run_heading(number: str, title: str, evidence_rows: list[dict], *, parent: str = "",
                study_id: str = "", siblings: list[str] | None = None, client=None) -> dict:
    evidence = normalize_evidence(evidence_rows)
    contract = heading_contract(number, title, parent)
    intent = heading_intent(contract, siblings)
    retrieved = retrieve(intent, evidence, study_id=study_id)
    packet = evidence_packet(contract, intent, retrieved)
    draft = draft_section(packet, client=client)
    validation = validate_candidate(packet, draft)
    return {
        "contract": contract,
        "intent": intent,
        "packet": packet,
        "draft": draft,
        "validation": validation,
        "candidate_map": assemble_candidate(contract, packet, draft, validation),
    }


# --------------------------------------------------------------------------- #
# RAG path (Phases 1/3/6 served by the deterministic signal provider + faiss triad).
# Additive: the deterministic functions above are unchanged and still used as
# the authoritative gated candidate generator; faiss adds semantic ranking and
# the relevance gate, and the grounding check adds a final guard. Numbers are
# never written by a model here -- grids stay in render_table_block.
# --------------------------------------------------------------------------- #

def _rag_provider():
    import csr_signal_provider as sig
    return sig.get_provider()


def _role_intents(title: str) -> dict:
    """The Asthra triad: one search intent per source role for a heading."""
    base = (title or "").strip()
    return {
        "PROTOCOL": f"{base} study objectives, design and eligibility",
        "SAP": f"{base} statistical methodology, analysis populations and definitions",
        "TLF": f"{base} quantitative result tables, counts, rates and p-values",
    }


def _cosine(a, b) -> float:
    import numpy as np
    va, vb = np.asarray(a, dtype="float32"), np.asarray(b, dtype="float32")
    na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
    if not na or not nb:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


def retrieve_triad(intent: dict, evidence: list[dict], *, study_id: str = "",
                   triad=None, provider=None, threshold: float | None = None) -> dict:
    """Deterministic retrieval (all existing guards) + semantic re-rank + relevance gate.

    ``triad`` is a built ``csr_faiss_retrieval.TriadIndex`` (or None). ``provider``
    is a ``csr_signal_provider`` provider (or None -> default). The drop rule
    (Phase 3.3) is applied to the top TLF chunk for headings that need a table.
    """
    base = retrieve(intent, evidence, study_id=study_id)
    prov = provider or _rag_provider()
    import csr_signal_provider as sig
    thr = sig.DROP_THRESHOLD if threshold is None else threshold

    # SEMANTIC NARRATIVE retrieval (path 2): when a faiss triad is available, REPLACE the
    # lexical narrative pool with the chunks most semantically similar to the ICH E3 intent
    # for this section ("what this section is supposed to contain"). This is what fixes the
    # wrong-content bugs -- semantic ranking surfaces the real Sample-Size text, not an
    # investigator address that merely shared a word. ICH exclude is a hard filter; pure
    # header/too-thin fragments are skipped. Tables keep the deterministic routing in base.
    if triad is not None:
        try:
            query = (intent.get("ich_query") or "").strip() or _title_from_intent(intent)
            ich_ex = [e.lower() for e in intent.get("ich_exclude") or []]
            sibs = [s.lower() for s in intent.get("sibling_titles") or []]
            concepts = [c.lower() for c in intent.get("retrieval_concepts") or []]
            sem_narr: list = []
            for role in ("PROTOCOL", "SAP"):
                picked = 0
                for _score, row in triad.search(query, role, top_k=12):
                    hay = _item_text(row).lower()
                    if ich_ex and any(e in hay for e in ich_ex):
                        continue
                    if _thin_chunk(_item_text(row)):
                        continue
                    if _sibling_only(hay, sibs, concepts):
                        continue
                    sem_narr.append(row)
                    picked += 1
                    if picked >= 3:
                        break
            if sem_narr:
                base["narrative"] = sem_narr
        except Exception:  # noqa: BLE001 -- semantic retrieval is best-effort, never fatal
            pass

    # Relevance gate (Phase 3.3) on the top TLF chunk for result-type headings.
    gate = {"applied": False, "threshold": thr}
    if intent.get("needs_table"):
        top = (base.get("tables") or [None])[0]
        if top is not None:
            sc = prov.relevance(_item_text(top), _title_from_intent(intent),
                                concepts=intent.get("retrieval_concepts") or [])
            passed = sc.get("score", 0.0) >= thr
            gate = {"applied": True, "threshold": thr, "top_tlf_score": sc.get("score"),
                    "method": sc.get("method"), "passed": passed}
            if not passed:
                base.setdefault("rejected", []).append({
                    "evidence_id": top.get("evidence_id"),
                    "reason": "DROPPED_BELOW_THRESHOLD", "score": sc.get("score"), "threshold": thr})
                base["tables"] = []  # -> evidence_packet marks BLOCKED_MISSING_EVIDENCE
    base["gate"] = gate
    return base


def _item_text(item: dict) -> str:
    return " ".join([item.get("title") or "", item.get("caption") or "", item.get("text") or ""]).strip()


def _thin_chunk(text: str) -> bool:
    """A pure numbered-header fragment or a too-short line -- not real section content."""
    t = (text or "").strip()
    if len(t) < 50:
        return True
    if re.match(r"^\d+(?:\.\d+)*\s+[A-Z][A-Za-z /&-]{2,60}$", t) and t[-1:] not in ".?!":
        return True
    return False


def _title_from_intent(intent: dict) -> str:
    q = intent.get("question") or ""
    m = re.search(r"What (.+?) information", q)
    return (m.group(1) if m else q).strip()


def validate_candidate_rag(packet: dict, draft: dict, *, provider=None) -> dict:
    """Deterministic validation + the Jev Noul guardrail (Phase 6)."""
    result = validate_candidate(packet, draft)
    prov = provider or _rag_provider()
    source_texts = []
    for item in (packet.get("protocol") or []) + (packet.get("sap") or []) + (packet.get("tables") or []):
        parts = [item.get("text") or "", item.get("title") or "", item.get("caption") or ""]
        grid = item.get("grid")
        if isinstance(grid, list):
            for gr in grid:
                if isinstance(gr, (list, tuple)):
                    parts.append(" ".join("" if c is None else str(c) for c in gr))
        orig = item.get("original_table")
        if isinstance(orig, dict):
            for gr in [orig.get("headers") or []] + list(orig.get("rows") or []):
                parts.append(" ".join("" if c is None else str(c) for c in gr))
        source_texts.append(" ".join(parts))
    verdict = prov.grounding(draft.get("candidate_text") or "", source_texts)
    result["grounding"] = verdict
    if verdict.get("ungrounded"):
        if "UNGROUNDED_CONTENT" not in result["findings"]:
            result["findings"].append("UNGROUNDED_CONTENT")
        result["deterministic_checks_passed"] = False
    return result


def run_rag_heading(number: str, title: str, evidence_rows: list[dict], *, parent: str = "",
                    study_id: str = "", siblings: list[str] | None = None, client=None,
                    triad=None, provider=None) -> dict:
    """Phase 2-6 for one heading using the faiss triad + signal provider."""
    evidence = normalize_evidence(evidence_rows)
    prov = provider or _rag_provider()
    contract = heading_contract(number, title, parent)
    intent = heading_intent(contract, siblings)
    retrieved = retrieve_triad(intent, evidence, study_id=study_id, triad=triad, provider=prov)
    packet = evidence_packet(contract, intent, retrieved)
    packet["gate"] = retrieved.get("gate")
    draft = draft_section(packet, client=client)
    validation = validate_candidate_rag(packet, draft, provider=prov)
    return {
        "contract": contract,
        "intent": intent,
        "packet": packet,
        "draft": draft,
        "validation": validation,
        "signal_provider": prov.name,
        "candidate_map": assemble_candidate(contract, packet, draft, validation),
    }


def run_rag_template(evidence_rows: list[dict], *, study_id: str = "", headings=None,
                     client=None) -> dict:
    """Run the RAG pipeline across every template heading. Builds the faiss triad once."""
    import csr_content_contracts as contracts
    try:
        import csr_faiss_retrieval as faiss_ret
        triad = faiss_ret.build_index(normalize_evidence(evidence_rows))
    except Exception:  # noqa: BLE001
        triad = None
    prov = _rag_provider()
    rows = list(headings or contracts.CSR_HEADINGS)
    titles = {row[1] for row in rows}
    sections = []
    for row in rows:
        number, title = row[0], row[1]
        parent = row[2] if len(row) > 2 else ""
        siblings = [other for other in titles if other != title]
        outcome = run_rag_heading(number, title, evidence_rows, parent=parent, study_id=study_id,
                                  siblings=siblings, client=client, triad=triad, provider=prov)
        section = outcome["candidate_map"]["sections"][0]
        sections.append({
            "heading_number": number,
            "heading_title": title,
            "status": section["validation"]["section_status"],
            "gate": outcome["packet"].get("gate"),
            "grounding": section["validation"].get("grounding"),
            "candidate_text": section.get("candidate_text") or "",
            "table_blocks": section.get("table_blocks") or [],
            "ich_concepts": outcome["contract"].get("ich_concepts") or [],
            "ich_primary_source": outcome["contract"].get("ich_primary_source") or "",
            "missing_evidence": section["missing_evidence"],
            "selected_evidence_ids": section["selected_evidence_ids"],
            "model_invoked": section["model_invoked"],
            "eligible_for_population": False,
        })
    return {
        "pipeline_version": PIPELINE_VERSION,
        "retrieval": "faiss_triad" if triad is not None else "concept_match",
        "signal_provider": prov.name,
        "csr_status": "REVIEW_REQUIRED",
        "production_population_map_updated": False,
        "docx_written": False,
        "sections": sections,
    }


def _deterministic_draft(packet: dict) -> dict:
    lines = []
    claims = []
    if packet.get("status") == "BLOCKED_MISSING_EVIDENCE":
        lines.append("Observed results for this heading are not present in the extracted evidence.")
        lines.append("Planned or methodological passages below are not observed findings.")
    for item in (packet.get("protocol") or [])[:3]:
        excerpt = " ".join((item.get("text") or "").split())[:280]
        lines.append(excerpt)   # clean prose -- provenance lives in claims[].evidence_ids, not inline
        claims.append({"text": excerpt, "evidence_ids": [item.get("evidence_id")], "source_role": "PROTOCOL"})
    for item in (packet.get("sap") or [])[:2]:
        excerpt = " ".join((item.get("text") or "").split())[:280]
        lines.append(excerpt)
        claims.append({"text": excerpt, "evidence_ids": [item.get("evidence_id")], "source_role": "SAP"})
    blocks = []
    for table in packet.get("tables") or []:
        summary = [f"Extracted table {table.get('evidence_id')} is linked below. Its grid is unchanged."]
        blocks.append(render_table_block(table, summary))
        claims.append({"text": summary[0], "evidence_ids": [table.get("evidence_id")], "source_role": "TLF"})
    if len(lines) < 10:
        lines.append("No additional supported statements are available for this heading.")
    return {
        "status": packet.get("status"),
        "candidate_text": "\n".join(lines),
        "claims": claims,
        "table_blocks": blocks,
        "model_invoked": False,
        "accepted_for_population": False,
    }


def _needs_observed_result(title: str) -> bool:
    return bool(re.search(r"adverse|death|exposure|laboratory|vital|efficacy|result", title or "", re.I))


def _strong_pattern_match(haystack: str, accept: str) -> bool:
    if not accept:
        return False
    try:
        return any(len(hit.group(0)) >= 4 for hit in re.finditer(accept, haystack, re.I))
    except re.error:
        return False


def _strong_concept(haystack: str, concepts: list[str]) -> bool:
    return any(len(concept) >= 4 and concept in haystack for concept in concepts)


def _concept_match(haystack: str, concepts: list[str], accept: str) -> bool:
    if accept:
        try:
            if re.search(accept, haystack, re.I):
                return True
        except re.error:
            return False
        return False
    return any(concept in haystack for concept in concepts)


def _pattern_hit(haystack: str, pattern: str) -> bool:
    try:
        return re.search(pattern, haystack, re.I) is not None
    except re.error:
        return False


def _identity_supported(item: dict) -> bool:
    status = (item.get("identity_status") or "").upper()
    positive = ("ACCEPTED", "SAME_STUDY", "CONFIRMED", "VERIFIED")
    negative = ("ABSENT", "UNKNOWN", "FOREIGN", "UNASSESSED", "NO_IDENTITY", "PENDING")
    return any(token in status for token in positive) and not any(token in status for token in negative)


def _match_score(haystack: str, concepts: list[str]) -> int:
    score = 0
    if "serious adverse" in haystack or " sae " in f" {haystack} ":
        score += 5
    score += sum(1 for concept in concepts if concept in haystack)
    return score


def _concepts(title: str) -> list[str]:
    stop = {"and", "the", "for", "events", "event", "study", "overall", "results", "evaluation", "findings"}
    words = re.findall(r"[A-Za-z][A-Za-z\-]{2,}", title or "")
    concepts = [word.casefold() for word in words if word.casefold() not in stop]
    if re.search(r"serious adverse|\bsae\b", title or "", re.I):
        concepts.extend(["serious adverse", "sae"])
    return list(dict.fromkeys(concepts))


def _sibling_only(haystack: str, siblings: list[str], concepts: list[str]) -> bool:
    """Drop a passage that names a sibling heading and not the current concept."""
    if any(concept in haystack for concept in concepts):
        return False
    return any(sibling.casefold() in haystack for sibling in siblings)
