"""Opt-in bridge from the CSR intelligence pass into the Word exporter.

Default production export does not call this module. `csr_population_adapter.flag_enabled`
(`CSR_USE_POPULATION_MAP`) turns it on. GPT-OSS selection stays off unless
`CSR_INTELLIGENCE_USE_LLM` is also set. Unvalidated model text is not written into Word.
"""
from __future__ import annotations

import os
import re
from csr_exc import swallow


def llm_requested() -> bool:
    return os.environ.get("CSR_INTELLIGENCE_USE_LLM", "").strip().lower() in ("1", "true", "yes", "on")


def enabled_sections() -> set[str]:
    """Explicit rollout list. Empty means Phase-2 behavior (§4/§8 only)."""
    raw = os.environ.get("CSR_INTELLIGENCE_SECTIONS", "")
    values = {v.strip() for v in raw.split(",") if v.strip()}
    if "all" in {v.lower() for v in values}:
        return {"11", "12", "13", "14"}
    return values & {"11", "12", "13", "14"}


def prepare(package_docs, *, assessment=None, tlf_items=None, figures=None) -> dict:
    """Build a validated map, claims, abbreviation rows, and a contract-coverage report.

    Abbreviation rows use the exporter's `(abbreviation, expansion, source)` shape.
    Conflicts keep an empty expansion. Foreign-study items are not candidates.
    """
    import csr_population_adapter as adapter
    import csr_reasoning
    import csr_section_builder as builder
    import evidence_registry as ereg
    from abbreviation_engine import AbbreviationIntelligenceEngine, final_abbreviation_rows
    from csr_claim_provenance import claims_from_content
    from csr_contract_coverage import coverage_report, regulatory_headings
    from csr_generation_validation import pre_generation_checks
    from csr_intelligence import deterministic_decisions
    from csr_selection import PROMPT_VERSION

    use_llm = llm_requested()
    registry = ereg.build_registry(package_docs or [])
    study_id = getattr(registry, "study_id", "") or ""
    quarantined = _quarantine_unaccepted(registry, assessment)
    if study_id:
        registry.items = [it for it in registry.items
                          if not getattr(it, "study_id", "") or getattr(it, "study_id") == study_id]
    headings = regulatory_headings()
    if use_llm:
        import csr_population_map
        decisions = csr_population_map.build_population_map(
            package_docs or [], use_llm=True, headings=headings).get("headings", {})
    else:
        decisions = deterministic_decisions(registry, headings)
    _drop_invalid(decisions, registry, study_id)
    pmap = {"headings": decisions, "study_id": study_id}
    contents = builder.build_section_contents(pmap, registry, rc=None, study_context={"study_id": study_id})
    claims = []
    for content in contents.values():
        claims.extend(claims_from_content(content, registry))
    from csr_claim_audit import audit_claims
    claim_audit = audit_claims(claims, registry)
    claims = claim_audit["claims"]
    _remove_blocked_narrative(contents, claims)
    csr_text = _placement_text(contents)
    engine = AbbreviationIntelligenceEngine(study_id or "package", study_id)
    abbr = engine.reconcile(engine.discover(registry.items), csr_text=csr_text, use_llm=use_llm)
    rows = _export_rows(final_abbreviation_rows(abbr["accepted"]))
    from csr_template_intelligence import build_contracts
    contracts = build_contracts(headings)
    from evidence_store import EvidenceStore
    store_path = os.environ.get(
        "CSR_EVIDENCE_DB",
        os.path.join(os.path.dirname(__file__), "csr_evidence.sqlite"))
    store = EvidenceStore(store_path)
    try:
        cache_key = store.save_registry(
            registry, package_id=study_id or "package",
            template_version="Clinical_Study_Report_template_03.12.2026",
            prompt_version=PROMPT_VERSION,
            config_fingerprint=(
                f"use_llm={use_llm};sections={','.join(sorted(enabled_sections()))}"))
    finally:
        store.close()
    pre = pre_generation_checks(
        registry=registry, contracts=contracts, decisions=decisions,
        abbreviation_qa=abbr["qa"],
        package_status=getattr(assessment, "package_status", "") or "")
    critical_claims = [c for c in claims if c.get("review_requirement") in ("REVIEW_REQUIRED", "BLOCKED")]
    if critical_claims:
        pre["findings"].append({
            "severity": "MAJOR", "code": "CLAIM_UNSUPPORTED",
            "message": (f"{len(critical_claims)} claim(s) remain unverified, partial, contradicted, "
                        f"foreign, or placeholder. Audit counts: {claim_audit['counts']}."),
            "heading_id": "", "evidence_id": "",
            "recommended_action": "Review the claim audit before final approval.",
        })
        pre["blocks_final"] = bool(pre.get("critical"))
        if pre["status"] == "PASS":
            pre["status"] = "REVIEW_REQUIRED"
    blocks = bool(pre.get("blocks_final"))
    rollout = enabled_sections()
    export_bundles, artifact_map_audit = _build_export_bundles(
        contents, registry, tlf_items or [], figures or [], rollout)
    s14_report = _section14_report(
        tlf_items or [], figures or [], assessment, package_docs or []) if "14" in rollout else {
        "enabled": False}
    observed_headings = _observed_template_headings()
    return {
        "feature_flags": {
            "USE_GPT_CSR_POPULATION_MAP": bool(adapter.flag_enabled()),
            "CSR_INTELLIGENCE_USE_LLM": use_llm,
            "CSR_REASONING_ENABLED": os.environ.get("CSR_REASONING_ENABLED", ""),
            "CSR_INTELLIGENCE_SECTIONS": sorted(rollout),
        },
        "prompt_version": PROMPT_VERSION,
        "model_version": "gpt-oss:20b" if use_llm else "deterministic",
        "population_engine": "deterministic" if not use_llm else "gpt-oss",
        "llm_output_written": False,
        "abbr_rows": rows,
        "abbreviation_qa": abbr["qa"],
        "claims": claims,
        "claim_audit": {"counts": claim_audit["counts"], "critical": claim_audit["critical"]},
        "quarantined_documents": quarantined,
        "section_contents": contents,
        "export_bundles": export_bundles,
        "section_integration": {
            "11": "ENABLED" if "11" in rollout else "LEGACY",
            "12": "ENABLED" if "12" in rollout else "LEGACY",
            "13": "VALIDATED_INPUT_ONLY" if "13" in rollout else "LEGACY",
            "14": "VALIDATED_COMPLETE_REGISTRY" if "14" in rollout else "LEGACY",
        },
        "artifact_mapping_audit": artifact_map_audit,
        "section14": s14_report,
        "decisions": decisions,
        "pre_generation": pre,
        "contract_coverage": coverage_report(
            headings, observed_template_headings=observed_headings),
        "final_status": "BLOCKED" if blocks else "REVIEW_REQUIRED",
        "registry_size": len(registry.items),
        "study_id": study_id,
        "package_cache_key": cache_key,
        "evidence_store_path": store_path,
        "_registry": registry,
    }


def _quarantine_unaccepted(registry, assessment) -> list[str]:
    """Drop evidence from documents the identity gate has not accepted."""
    if assessment is None:
        return []
    blocked = {
        d.filename for d in getattr(assessment, "documents", []) or []
        if getattr(d, "identity_status", "") not in ("MATCH", "ACCEPTED_FOR_PACKAGE")
        and str(getattr(d, "source_type", "")).lower() == "tlf"
    }
    if not blocked:
        return []
    kept = []
    for item in registry.items:
        name = getattr(item, "source_document", "") or ""
        if name in blocked or any(name and name in blocked_name for blocked_name in blocked):
            continue
        kept.append(item)
    registry.items = kept
    return sorted(blocked)


def _remove_blocked_narrative(contents: dict, claims: list[dict]) -> None:
    """Remove study-specific paragraphs that the audit cannot support."""
    blocked = {
        _compare_text(c.get("claim_text") or "")
        for c in claims
        if c.get("classification") in (
            "UNVERIFIED", "CONTRADICTED", "FOREIGN_SOURCE", "PARTIALLY_SUPPORTED", "NON_MATERIAL")
    }
    for content in contents.values():
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", getattr(content, "narrative", "") or "") if p.strip()]
        kept = [p for p in paragraphs if _compare_text(p) not in blocked]
        content.narrative = "\n\n".join(kept)
        if hasattr(content, "actual_narrative"):
            actual = [p.strip() for p in re.split(r"\n\s*\n", content.actual_narrative or "") if p.strip()]
            content.actual_narrative = "\n\n".join(p for p in actual if _compare_text(p) not in blocked)


def _build_export_bundles(contents, registry, tlf_items, figures, rollout):
    """Map selected registry artifacts back to the existing renderer objects.

    The renderer still receives original CSRItem/FigureItem objects, so table grids,
    captions, images and footnotes are not reconstructed.
    """
    import types
    idx = {e.evidence_id: e for e in registry.items}
    bundles, audit = {}, []
    wanted = []
    if "11" in rollout:
        wanted += ["11.2", "11.3", "11.5", "11.5.1", "11.5.2.1", "11.5.3", "11.5.4", "11.5.5"]
    if "12" in rollout:
        wanted += ["12.1", "12.2", "12.2.2", "12.2.3", "12.2.4", "12.3", "12.4", "12.5", "12.6"]
    claimed = set()
    for section in wanted:
        content = contents.get(section)
        if content is None:
            continue
        tables, figs = [], []
        for artifact in getattr(content, "artifacts", None) or []:
            eid = getattr(artifact, "evidence_id", "")
            source = idx.get(eid)
            candidates = figures if getattr(artifact, "artifact_type", "") == "FIGURE" else tlf_items
            obj, score = _match_renderer_artifact(source, candidates)
            row = {"section": section, "evidence_id": eid, "score": score,
                   "status": "MAPPED" if obj is not None else "UNMAPPED"}
            if obj is None:
                audit.append(row)
                continue
            key = getattr(obj, "key", None) or getattr(obj, "figure_id", None) or id(obj)
            if key in claimed:
                row["status"] = "DUPLICATE_SUPPRESSED"
                audit.append(row)
                continue
            claimed.add(key)
            (figs if getattr(artifact, "artifact_type", "") == "FIGURE" else tables).append(obj)
            audit.append(row)
        narrative = getattr(content, "narrative", "") or ""
        if section == "11.5":
            # Efficacy-result prose must be actual TLF text. Planned background remains
            # in its own planned sections and must not be repeated here.
            narrative = getattr(content, "actual_narrative", "") or ""
        bundles[section] = types.SimpleNamespace(
            selected_tables=tables, selected_figures=figs,
            validation_status="PASS", authoritative=True,
            population_map_section=section,
            narrative_md=narrative)
    return bundles, audit


def _match_renderer_artifact(evidence, candidates):
    if evidence is None:
        return None, 0.0
    source_text = re.sub(r"\s+", " ", " ".join([
        getattr(evidence, "title", "") or "", getattr(evidence, "caption", "") or "",
        getattr(evidence, "content", "") or ""])).casefold()
    best, best_score = None, 0.0
    for obj in candidates:
        target = re.sub(r"\s+", " ", " ".join([
            getattr(obj, "name", "") or "", getattr(obj, "title", "") or "",
            getattr(obj, "footnote", "") or "", getattr(obj, "caption", "") or "",
            getattr(obj, "markdown", "") or ""])).casefold()
        if not source_text or not target:
            continue
        source_tokens, target_tokens = set(source_text.split()), set(target.split())
        overlap = len(source_tokens & target_tokens) / max(1, min(len(source_tokens), len(target_tokens)))
        title = (getattr(evidence, "title", "") or "").strip().casefold()
        if title and title in target:
            overlap += 0.5
        if overlap > best_score:
            best, best_score = obj, overlap
    return (best, round(best_score, 3)) if best_score >= 0.35 else (None, round(best_score, 3))


def _section14_report(tlf_items, figures, assessment, package_docs):
    import s14_collector
    study_ctx = None
    proto = next((d.get("result") for d in package_docs if d.get("kind") == "protocol"), None)
    if proto is not None:
        try:
            import study_context
            study_ctx = study_context.extract_study_context(proto)
        except Exception:
            study_ctx = None
    if (study_ctx is None or not getattr(study_ctx, "known", False)) and assessment is not None:
        try:
            import study_context
            canonical = getattr(assessment, "canonical", {}) or {}
            raw_id = canonical.get("study_id") or canonical.get("protocol_number") or ""
            if raw_id:
                field = study_context.Field(
                    value=raw_id, normalized=study_context.normalize_id(raw_id),
                    confidence=1.0, source_text="study_package_gate canonical identity")
                study_ctx = study_context.StudyContext(
                    study_id=field, protocol_number=field, source_file="study_package_gate")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_export_bridge")
    collection = s14_collector.collect(tlf_items, figures, study_ctx=study_ctx)
    return {
        "enabled": True,
        "overall": collection.overall,
        "identity_gating": collection.identity_gating,
        "included": [a.summary_row() for a in collection.included()],
        "excluded": [a.summary_row() for a in collection.excluded],
        "audit": collection.audit,
        "package_status": getattr(assessment, "package_status", "") if assessment else "",
    }


def _observed_template_headings():
    import json
    path = os.path.join(os.path.dirname(__file__), "template_headings.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return [r.get("text", "") for r in json.load(f) if r.get("text")]
    except Exception:
        return []


def discussion_for_export(page, tlf_items, figures, *, use_llm: bool = False):
    """Build the existing validated Section 13 synthesis for the opt-in exporter.

    GPT-OSS proposals are requested only when use_llm is true, and the existing
    validator still decides which claims can be rendered.
    """
    if "13" not in enabled_sections():
        return None, []
    import section13_synthesis as synthesis
    bundle = synthesis.build_section13(
        getattr(page, "study_context", None) if page is not None else None,
        tlf_items, figures, page, use_llm=bool(use_llm), rc=None if use_llm else False)
    return bundle, discussion_claims(bundle)


def discussion_claims(bundle) -> list[dict]:
    """Provenance for validated discussion claims and explicit review flags."""
    out = []
    n = 1
    for claim in list(getattr(bundle, "validated_claims", []) or []):
        out.append(_discussion_claim(n, claim, "SUPPORTED"))
        n += 1
    for claim in list(getattr(bundle, "review_claims", []) or []):
        out.append(_discussion_claim(n, claim, "REVIEW_REQUIRED"))
        n += 1
    for claim in list(getattr(bundle, "rejected_claims", []) or []):
        out.append(_discussion_claim(n, claim, "REJECTED"))
        n += 1
    return out


def _discussion_claim(n: int, claim: dict, status: str) -> dict:
    return {
        "claim_id": f"13-C{n:03d}",
        "heading_id": "13",
        "claim_text": str(claim.get("text") or "")[:500],
        "evidence_ids": [str(x) for x in (claim.get("evidence_ids") or [])],
        "source_document": "",
        "source_page": None,
        "source_type": "VALIDATED_SECTION_13_GRAPH",
        "fact_status": claim.get("evidence_state") or "MIXED",
        "transformation": "VALIDATED_SYNTHESIS",
        "confidence": claim.get("confidence", 0.0),
        "validation_status": status,
    }


def overlay_objectives(objectives, prepared: dict):
    """Return a new objectives item when heading 8 is fully supported copied text.

    The caller's object is left unchanged. Unsupported claims keep the existing objectives.
    """
    if not prepared or prepared.get("final_status") == "BLOCKED":
        return objectives
    content = (prepared.get("section_contents") or {}).get("8")
    claims = [c for c in prepared.get("claims") or [] if c.get("heading_id") == "8" and c.get("transformation") != "COPY_ARTIFACT"]
    if content is None or not getattr(content, "has_content", False) or not (getattr(content, "narrative", "") or "").strip():
        return objectives
    if not claims or any(c.get("validation_status") != "SUPPORTED" for c in claims):
        return objectives
    import csr_assembly
    return csr_assembly.CSRItem(
        "obj_8_population_map", "protocol", "8", "Study Objectives", "Study Objectives",
        content.narrative)


def finalize(prepared: dict, docx_path: str | None, pdf_path: str | None = None) -> dict:
    """Re-check the abbreviation list against the saved document. Does not mark the CSR final."""
    report = {
        "final_status": prepared.get("final_status") or "REVIEW_REQUIRED",
        "feature_flags": prepared.get("feature_flags"),
        "prompt_version": prepared.get("prompt_version"),
        "model_version": prepared.get("model_version"),
        "population_engine": prepared.get("population_engine"),
        "llm_output_written": False,
        "study_id": prepared.get("study_id"),
        "registry_size": prepared.get("registry_size"),
        "population_decisions": prepared.get("decisions") or {},
        "artifact_mapping_audit": prepared.get("artifact_mapping_audit") or [],
        "abbreviation_qa": prepared.get("abbreviation_qa"),
        "contract_coverage": prepared.get("contract_coverage"),
        "pre_generation": prepared.get("pre_generation"),
        "claim_count": len(prepared.get("claims") or []),
        "claim_audit": prepared.get("claim_audit"),
        "quarantined_documents": prepared.get("quarantined_documents"),
        "claims_inserted_into_word": prepared.get("written_headings") or [],
        "unsupported_claims": [c["claim_id"] for c in (prepared.get("claims") or [])
                               if c.get("review_requirement") in ("REVIEW_REQUIRED", "BLOCKED")],
        "docx_inspection": {"inspected": False},
        "pdf_inspection": {"inspected": False, "visual_layout_reviewed": False},
        "package_cache_key": prepared.get("package_cache_key"),
        "evidence_store_path": prepared.get("evidence_store_path"),
        "section_integration": prepared.get("section_integration"),
        "section13_validation_status": prepared.get("section13_validation_status"),
        "section14": prepared.get("section14"),
    }
    if docx_path and os.path.isfile(docx_path):
        report["docx_inspection"] = _inspect_docx(docx_path, prepared.get("abbr_rows") or [])
        report["legacy_provenance"] = _legacy_provenance(
            docx_path, prepared.get("_registry"))
        report["abbreviation_final_text_qa"] = _final_text_abbreviation_qa(
            docx_path, prepared.get("abbr_rows") or [], prepared.get("abbreviation_qa") or {})
        if report["legacy_provenance"].get("unverified_material_paragraphs"):
            report["final_status"] = "REVIEW_REQUIRED"
        if report["docx_inspection"].get("silent_conflict_resolution"):
            report["final_status"] = "BLOCKED"
    if pdf_path and os.path.isfile(pdf_path):
        report["pdf_inspection"] = _inspect_pdf(pdf_path)
    return report


def _drop_invalid(decisions: dict, registry, study_id: str) -> None:
    """Remove selected ids that are missing, foreign, or the wrong fact status for §9.7.1."""
    idx = {e.evidence_id: e for e in registry.items}
    for hid, decision in decisions.items():
        for bucket in ("direct_protocol", "direct_sap", "direct_tlf", "related_evidence"):
            kept = []
            for row in decision.get(bucket) or []:
                eid = row.get("evidence_id")
                item = idx.get(eid)
                if item is None:
                    decision.setdefault("rejected_evidence", []).append(
                        {**row, "reason": "UNKNOWN_EVIDENCE_ID"})
                    continue
                if study_id and getattr(item, "study_id", "") and getattr(item, "study_id") != study_id:
                    decision.setdefault("rejected_evidence", []).append(
                        {**row, "reason": "FOREIGN_STUDY"})
                    continue
                if hid in {"9.7", "9.7.1", "11.5.2", "11.5.2.1"} and getattr(item, "source_type", "") == "TLF" and getattr(item, "evidence_status", "") == "ACTUAL":
                    decision.setdefault("rejected_evidence", []).append(
                        {**row, "reason": "WRONG_FACT_STATUS"})
                    continue
                kept.append(row)
            decision[bucket] = kept


def _placement_text(contents: dict) -> str:
    parts = []
    for content in contents.values():
        parts.append(getattr(content, "narrative", "") or "")
        for art in getattr(content, "artifacts", None) or []:
            parts.append(getattr(art, "title", "") or "")
            parts.append(getattr(art, "caption", "") or "")
            grid = getattr(art, "table_data", None)
            if isinstance(grid, dict):
                headers = grid.get("headers") or grid.get("columns") or []
                parts.append(" ".join(str(h) for h in headers))
    return "\n".join(parts)


def _export_rows(rows: list[dict]) -> list[tuple]:
    out = []
    for row in rows:
        status = row.get("Definition status") or ""
        expansion = row.get("Validated expansion") or ""
        if status == "CONFLICT":
            expansion = "Unresolved conflict — review required"
            source = "review"
        elif status == "UNDEFINED":
            expansion = "Not defined in the available sources — review required"
            source = "review"
        elif status == "DEFINED" and expansion:
            source = "doc"
        else:
            continue
        out.append((row.get("Abbreviation") or "", expansion, source))
    return out


_REVIEW_DEFINITION = {
    "Unresolved conflict — review required",
    "Not defined in the available sources — review required",
}


def _inspect_docx(path: str, abbr_rows: list) -> dict:
    try:
        import docx
        document = docx.Document(path)
    except Exception as exc:
        return {"inspected": False, "error": f"{type(exc).__name__}: {exc}", "visual_layout_reviewed": False}
    chunks = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                chunks.append(cell.text)
    text = "\n".join(chunks)
    listed = {str(r[0]) for r in abbr_rows if r and r[0]}
    conflicts = [r[0] for r in abbr_rows if len(r) > 2 and r[2] == "review" and r[0]]
    silent = []
    for row in abbr_rows:
        if len(row) > 2 and row[2] == "review" and (row[1] or "").strip() and row[1] not in _REVIEW_DEFINITION:
            silent.append(row[0])
    missing_in_doc = [a for a in listed if a and not re.search(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])", text)]
    return {
        "inspected": True,
        "visual_layout_reviewed": False,
        "paragraphs": len(document.paragraphs),
        "tables": len(document.tables),
        "abbreviations_listed": len(listed),
        "review_rows": conflicts,
        "silent_conflict_resolution": silent,
        "listed_but_absent_from_docx_text": missing_in_doc[:30],
        "heading_samples": [p.text.strip() for p in document.paragraphs if p.text.strip()][:12],
    }


def _inspect_pdf(path: str) -> dict:
    try:
        import fitz
        doc = fitz.open(path)
    except Exception as exc:
        return {"inspected": False, "error": f"{type(exc).__name__}: {exc}", "visual_layout_reviewed": False}
    empty = []
    texts = []
    for i, page in enumerate(doc):
        text = page.get_text("text") or ""
        texts.append(text)
        if not text.strip():
            empty.append(i + 1)
    doc.close()
    blob = "\n".join(texts)
    return {
        "inspected": True,
        "visual_layout_reviewed": False,
        "pages": len(texts),
        "empty_text_pages": empty[:20],
        "has_abbreviation_heading": bool(re.search(r"abbreviation", blob, re.I)),
        "note": "Text-layer check only. Page clipping, column overflow, and print layout were not reviewed visually.",
    }


def _docx_material(path):
    import docx
    document = docx.Document(path)
    paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    table_text = []
    for table in document.tables:
        for row in table.rows:
            table_text.append(" | ".join(cell.text.strip() for cell in row.cells))
    return paragraphs, table_text


def _legacy_provenance(path, registry):
    """Best-effort coverage for legacy-written paragraphs.

    Exact or containing source text receives COPY provenance. Unmatched material text is
    explicitly UNVERIFIED; it is never counted as complete provenance.
    """
    paragraphs, _tables = _docx_material(path)
    items = list(getattr(registry, "items", []) or [])
    claims, unverified = [], []
    for i, text in enumerate(paragraphs, start=1):
        normalized = _compare_text(text)
        if len(normalized) < 50:
            continue
        matches = []
        for item in items:
            source = _compare_text(getattr(item, "content", "") or "")
            if source and (normalized in source or source in normalized):
                matches.append(item)
        if matches:
            for item in matches[:4]:
                claims.append({
                    "claim_id": f"LEGACY-C{i:05d}",
                    "heading_id": "",
                    "claim_text": text[:500],
                    "evidence_ids": [item.evidence_id],
                    "source_document": item.source_document,
                    "source_page": item.source_page,
                    "source_type": item.source_type,
                    "fact_status": item.evidence_status,
                    "transformation": "COPY_LEGACY",
                    "validation_status": "SUPPORTED",
                    "review_status": "UNREVIEWED",
                })
        else:
            unverified.append({
                "claim_id": f"LEGACY-C{i:05d}", "claim_text": text[:500],
                "validation_status": "UNVERIFIED", "review_status": "REVIEW_REQUIRED"})
    total = len(claims) + len(unverified)
    from csr_claim_audit import audit_claims
    audited = audit_claims(unverified, registry)
    return {
        "material_claim_records": total,
        "supported_records": len(claims),
        "unverified_material_paragraphs": len(unverified),
        "coverage_fraction": round(len(claims) / max(1, total), 3),
        "supported": claims,
        "unverified": audited["claims"][:100],
        "legacy_audit_counts": audited["counts"],
        "complete": not unverified,
    }


_ABBREVIATION_STOPWORDS = {
    "ADVERSE", "AMENDMENTS", "ANALYSED", "ANALYSES", "ANALYSIS", "ANALYTICAL", "AND",
    "APPENDICES", "APPROVAL", "AREA", "ASSESSED", "ASSESSMENT", "ASSIGNING", "ASSURANCE",
    "BASELINE", "BLINDING", "BRIEF", "CASE", "CHANGES", "CLINICAL", "COMMITTEE",
    "COMPLIANCE", "CONDUCT", "CONFIDENTIAL", "CONSENT", "CONTENTS", "CRITERIA", "CSR",
    "DATA", "DEATHS", "DEFINITION", "DESIGN", "DEVIATIONS", "DISCUSSION", "DISPLAYS",
    "DOSE", "DOSES", "DROPOUTS", "DURATION", "EFFICACY", "ETHICS", "EVALUATION", "EVENTS",
    "EXTENT", "FIGURE", "FIGURES", "GRAPHS", "HANDLING", "HOME", "INCIDENCE", "INDIVIDUAL",
    "INFORMATION", "INTRODUCTION", "INVESTIGATIONAL", "INVESTIGATORS", "LISTING",
    "MEASUREMENTS", "METHODS", "OBJECTIVES", "OTHER", "OVERALL", "PAGE", "PATIENT",
    "PATIENTS", "PHYSICAL", "PLANNED", "POPULATION", "PROTOCOL", "REFERENCES",
    "REGULATORY", "RELATED", "REPORT", "RESPONSE", "RESULTS", "SAFETY", "SAMPLE",
    "SELECTION", "SERIOUS", "SIGNIFICANT", "SIZE", "STATISTICAL", "STUDY", "SUBSECTION",
    "SUMMARY", "TABLE", "TABLES", "TABULATION", "TEMPLATE", "THERAPEUTIC", "TIMING",
    "TITLE", "TREATMENT", "TREATMENTS", "VARIABLES", "VITAL", "WITHDRAWAL",
}


def _compare_text(text: str) -> str:
    """Normalize copied text while retaining intentional internal hyphens."""
    collapsed = re.sub(r"-\s+", "", text or "")
    return re.sub(r"\s+", " ", collapsed).strip().casefold()


def _final_text_abbreviation_qa(path, abbr_rows, abbreviation_qa=None):
    paragraphs, tables = _docx_material(path)
    text = "\n".join(paragraphs + tables)
    listed = {str(row[0]).casefold(): (row[1] or "") for row in abbr_rows if row and row[0]}
    qa = abbreviation_qa or {}
    discovered = {str(x) for x in (qa.get("accepted") or [])}
    discovered.update(str(x) for x in (qa.get("conflicts") or []))
    tokens = {
        m.group(0) for m in re.finditer(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9-]{1,9}(?![A-Za-z0-9])", text)
    }
    undefined = sorted(
        token for token in tokens
        if token not in _ABBREVIATION_STOPWORDS
        and token.casefold() not in listed
        and (token in discovered or (len(token) <= 6 and not token.isdigit()))
    )
    unresolved = sorted(
        token for token in tokens
        if token.casefold() in listed and not listed[token.casefold()].strip()
    )
    return {
        "listed_count": len(listed),
        "used_candidate_count": len(tokens),
        "undefined_candidates": undefined[:100],
        "unresolved_definitions_used": unresolved[:100],
        "review_required": bool(undefined or unresolved or qa.get("conflicts")),
        "scope": "paragraphs, table cells, captions and footnotes represented in DOCX text",
    }
