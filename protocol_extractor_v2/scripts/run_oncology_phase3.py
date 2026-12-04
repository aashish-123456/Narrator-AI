"""Fresh deterministic oncology extraction -> opt-in regulatory CSR export.

This script deliberately performs fresh `pip_bridge.extract_pdf` calls. It does not
load a prior extraction or mix the deterministic and GPT-OSS outputs.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROTO = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
TLF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
OUT = ROOT / os.environ.get("CSR_ONCOLOGY_OUT", "oncology_phase3_deterministic")


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    os.environ["CSR_USE_POPULATION_MAP"] = "1"
    os.environ["CSR_INTELLIGENCE_USE_LLM"] = "0"
    os.environ["CSR_INTELLIGENCE_SECTIONS"] = "11,12,13,14"
    os.environ["LLM_PROVIDER"] = "ollama"
    os.environ.setdefault("OLLAMA_MODEL", "gemma4:31b")

    import csr_assembly
    import csr_builder
    import csr_export
    import csr_figures
    import csr_sections_56
    import csr_synopsis
    import pip_bridge
    import study_package_gate

    OUT.mkdir(parents=True, exist_ok=True)
    force_extraction = os.environ.get("CSR_FORCE_EXTRACTION", "1").strip().lower() \
        in ("1", "true", "yes", "on")
    print("fresh extraction: protocol", flush=True)
    proto = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=force_extraction)
    print("fresh extraction: TLF", flush=True)
    tlf = pip_bridge.extract_pdf(TLF.read_bytes(), TLF.name, force=force_extraction)
    docs = [
        {"kind": "protocol", "name": PROTO.name, "result": proto},
        {"kind": "tlf", "name": TLF.name, "result": tlf},
    ]
    assessment = study_package_gate.assess_package(docs, required_types=("sap", "tlf"))
    print("package", assessment.package_status, assessment.can_generate(), flush=True)
    import csr_synopsis
    import tlf_table_validation
    tlf_identity = next((d.identity_status for d in assessment.documents if d.source_type == "TLF"), "")
    canon_id = (assessment.canonical or {}).get("study_id") or ""
    table_validation = tlf_table_validation.validate_tlf_pdf(
        TLF, document_identity=tlf_identity, canonical_study_id=canon_id)
    sponsor_decision = csr_synopsis.sponsor_evidence(proto)

    # LLM population remains disabled. These builders retain their deterministic behavior.
    page = csr_builder.build_csr_title_page(proto, use_llm=False)
    synopsis = csr_synopsis.build_csr_synopsis(
        proto, title_page=page, sap_result=proto, use_llm=False)
    objectives = csr_assembly.objectives_content(proto)
    soa = csr_assembly.schedule_of_assessments(proto)
    sap_951 = csr_assembly.sap_analysis_items(proto)
    tlf_items = csr_assembly.tlf_items(tlf) or []
    missing_tlf_labels = csr_assembly.missing_supplementary_table_labels(tlf, tlf_items)
    recover_missing = os.environ.get("CSR_RECOVER_MISSING_TLF", "0").strip().lower() \
        in ("1", "true", "yes", "on")
    recovered_tlf_items = (csr_assembly.recover_missing_supplementary_tables(tlf, tlf_items)
                           if recover_missing else [])
    tlf_items.extend(recovered_tlf_items)
    if not tlf_items:
        tlf_items = csr_assembly.extract_sn_tables(tlf) or []
    tlf_items, duplicate_count = csr_assembly.dedupe_tlf_items(tlf_items)
    sec5_subs = csr_sections_56.extract_section5_subs(proto, page)
    personnel = csr_sections_56.extract_section6_personnel(page, proto)
    try:
        figures = csr_figures.collect_figures(
            proto, tlf, proto, getattr(page, "study_context", None))
    except Exception:
        figures = []

    result = csr_export.fill_template(
        csr_export.DEFAULT_TEMPLATE,
        page,
        tlf_items,
        "ONCOLOGY_PHASE3_DETERMINISTIC",
        str(OUT),
        sap_951=sap_951,
        sap_doc=proto,
        synopsis=synopsis,
        objectives=objectives,
        soa=soa,
        sec5_subs=sec5_subs,
        personnel=personnel,
        figures=figures,
        package_docs=docs,
    )
    intelligence = result.get("intelligence") or {}
    report = {
        "fresh_extraction": force_extraction,
        "forced_extraction": force_extraction,
        "run_completed_utc": datetime.now(timezone.utc).isoformat(),
        "protocol_sha256": _hash(PROTO),
        "tlf_sha256": _hash(TLF),
        "package_status": assessment.package_status,
        "can_generate": assessment.can_generate(),
        "canonical_identity": {k: v for k, v in assessment.canonical.items() if k != "_ctx"},
        "identity_documents": [d.row() for d in assessment.documents],
        "sponsor_evidence": sponsor_decision,
        "table_validation": table_validation,
        "logical_sources": [
            {
                "role": s.logical_role,
                "origin": s.source_origin,
                "page_start": s.page_start,
                "page_end": s.page_end,
            } for s in assessment.logical_sources
        ],
        "feature_flags": intelligence.get("feature_flags"),
        "model_version": intelligence.get("model_version"),
        "prompt_version": intelligence.get("prompt_version"),
        "package_cache_key": intelligence.get("package_cache_key"),
        "tlf_items": len(tlf_items),
        "recovered_tlf_items": [
            {"key": item.key, "name": item.name, "section": item.section}
            for item in recovered_tlf_items
        ],
        "missing_tlf_labels": missing_tlf_labels,
        "missing_tlf_recovery_enabled": recover_missing,
        "duplicates_removed": duplicate_count,
        "figures": len(figures),
        "placed": result.get("placed"),
        "missing": result.get("missing"),
        "final_status": result.get("final_status"),
        "docx": result.get("docx"),
        "pdf": result.get("pdf"),
        "toc": result.get("toc"),
        "intelligence": intelligence,
    }
    # Internal in-memory objects are not part of the audit serialization.
    report["intelligence"].pop("_registry", None)
    report["intelligence"].pop("export_bundles", None)
    claims = result.get("claims") or []
    slim = [{
        "claim_id": c.get("claim_id"),
        "heading_id": c.get("heading_id"),
        "claim_text": (c.get("claim_text") or "")[:500],
        "evidence_ids": c.get("evidence_ids") or [],
        "candidate_evidence_ids": c.get("candidate_evidence_ids") or [],
        "candidate_sources": c.get("candidate_sources") or [],
        "source_document": c.get("source_document"),
        "source_page": c.get("source_page"),
        "classification": c.get("classification"),
        "resolution": c.get("resolution"),
        "review_requirement": c.get("review_requirement"),
    } for c in claims]
    with (OUT / "claim_audit.json").open("w", encoding="utf-8") as f:
        json.dump({"counts": (result.get("intelligence") or {}).get("claim_audit"),
                   "claims": slim}, f, indent=2, default=str)
    with (OUT / "phase3_report.json").open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    print(json.dumps({
        "status": report["final_status"],
        "docx": report["docx"],
        "pdf": report["pdf"],
        "tlf_items": report["tlf_items"],
        "figures": report["figures"],
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()
