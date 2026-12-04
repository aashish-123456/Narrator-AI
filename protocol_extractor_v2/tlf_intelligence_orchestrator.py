"""Orchestrate multi-signal TLF intelligence (local, no LLM)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import study_package_gate as spg
from tlf_continuation import build_continuation_groups
from tlf_cross_reference import build_cross_reference_graph
from tlf_intelligence_schemas import ReviewStatus, TableIntelligenceRecord, TlfIntelligenceResult
from tlf_selection import build_selection_manifest
from tlf_table_classification import classify_table
from tlf_page_discovery import all_candidates_from_discovery, discover_document
from tlf_table_detection import content_hash


def _source_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_components(composite: dict | None) -> list[dict]:
    if not composite:
        return []
    bnd = composite.get("boundaries") or {}
    return bnd.get("components") or []


def _component_for_page(components: list[dict], page: int) -> dict | None:
    best = None
    for c in components:
        lo = int(c.get("physical_page_start") or 0)
        hi = int(c.get("physical_page_end") or 0)
        if lo <= page <= hi:
            if best is None or (hi - lo) < (
                int(best.get("physical_page_end", 0)) - int(best.get("physical_page_start", 0))
            ):
                best = c
    return best


def _identity_confidence(comp: dict | None, study_id: str) -> tuple[float, list[str]]:
    if not comp:
        return 0.2, ["no_component_boundary"]
    ev = []
    conf = 0.5
    if comp.get("protocol_number"):
        conf += 0.25
        ev.append(f"protocol_number:{comp['protocol_number']}")
    if comp.get("document_type"):
        conf += 0.15
        ev.append(f"component_type:{comp['document_type']}")
    if study_id and comp.get("protocol_number") and study_id in str(comp.get("protocol_number")):
        conf += 0.1
        ev.append("study_id_matches_component")
    if "doi" in " ".join(comp.get("boundary_evidence") or []).lower():
        ev.append("doi_present_not_used_as_sole_identity")
    return min(conf, 0.95), ev


def run_tlf_intelligence(
    pdf_bytes: bytes,
    *,
    source_filename: str = "",
    composite_analysis: dict | None = None,
    extraction_result=None,
    page_limit: int | None = None,
    seed_pages: list[int] | None = None,
) -> TlfIntelligenceResult:
    """Full pipeline on composite PDF bytes."""
    import fitz

    components = _load_components(composite_analysis)
    study_id = ""
    for c in components:
        if c.get("protocol_number"):
            study_id = str(c["protocol_number"])
            break

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    n = doc.page_count
    page_texts: dict[int, str] = {}
    for p in range(1, min(n, page_limit or n) + 1):
        page_texts[p] = doc[p - 1].get_text("text") or ""
    doc.close()

    page_discovery = discover_document(
        pdf_bytes,
        pages=seed_pages,
        extraction_result=extraction_result,
    )
    candidates = all_candidates_from_discovery(page_discovery)

    cont_groups, cont_map = build_continuation_groups(candidates)
    records: list[TableIntelligenceRecord] = []
    page_detection_rows = []
    structural_inventory = set(spg.list_document_table_pages(pdf_bytes))

    for idx, cand in enumerate(candidates):
        comp = _component_for_page(components, cand.page)
        comp_type = comp.get("document_type") if comp else ""
        comp_id = comp.get("component_id") if comp else ""
        comp_ver = comp.get("version") if comp else ""
        regional = comp.get("regional_applicability") if comp else ""

        cat, sem_conf, rationale, rtc = classify_table(
            cand, component_type=comp_type or "", regional=regional or "",
        )
        id_conf, id_ev = _identity_confidence(comp, study_id)
        struct_conf = 0.85 if cand.signals.structural else (0.55 if cand.signals.text_layout else 0.25)
        if cand.scanned_page and not cand.signals.structural:
            struct_conf = 0.2

        ext_conf = struct_conf
        if cand.signals.ocr_assisted and cand.ocr_confidence is not None:
            ext_conf = min(ext_conf, cand.ocr_confidence)

        status = ReviewStatus.DETECTED.value
        if cand.scanned_page and not cand.signals.structural:
            status = ReviewStatus.REVIEW_REQUIRED.value
        elif cand.signals.structural or cand.signals.text_layout:
            status = ReviewStatus.CLASSIFIED.value

        tid = f"TBL-{cand.page:04d}-{cand.table_index:02d}-{idx:04d}"
        cg = cont_map.get(f"{cand.page}:{cand.table_index}", "")

        rec = TableIntelligenceRecord(
            table_id=tid,
            study_id=study_id,
            component_id=comp_id or "",
            component_type=comp_type or "",
            component_version=str(comp_ver or ""),
            physical_pages=[cand.page],
            table_number=cand.table_number,
            caption=cand.caption,
            section_heading=cand.section_heading,
            table_category=cat,
            detection_methods=list(dict.fromkeys(cand.signals.methods)),
            extraction_confidence=round(ext_conf, 3),
            structural_confidence=round(struct_conf, 3),
            semantic_confidence=round(sem_conf, 3),
            identity_confidence=round(id_conf, 3),
            continuation_group_id=cg,
            results_tlf_classification=rtc,
            review_status=status,
            evidence_locations=[f"physical_page:{cand.page}"],
            content_hash=content_hash(cand.rows, cand.caption),
            bbox=cand.bbox,
            classification_rationale=rationale,
            identity_evidence=id_ev,
            regional_applicability=regional or "",
        )
        records.append(rec)

        pr = next((x for x in page_discovery if x.physical_page == cand.page), None)
        page_detection_rows.append({
            "physical_page": cand.page,
            "table_index": cand.table_index,
            "detection_methods": rec.detection_methods,
            "structural_confidence": rec.structural_confidence,
            "selected_structural_inventory": cand.page in structural_inventory,
            "page_structural": pr.structural if pr else False,
            "page_text_heuristic": pr.text_heuristic if pr else False,
            "page_detection_status": pr.detection_status if pr else "",
        })

    rec_dicts = [r.to_dict() for r in records]
    xref = build_cross_reference_graph(page_texts, rec_dicts)

    # ALL_TABLE_PAGES by CSR (reuse pairing)
    plans = spg.plan_csr_builds(pdf_bytes)
    all_by_csr = {}
    sap_skip = spg._sap_page_numbers(pdf_bytes)
    doc_tables = spg.list_document_table_pages(pdf_bytes)
    for plan in plans:
        label = plan.get("label") or "CSR"
        pu = plan["protocol_unit"]
        i = plan.get("index", 0)
        pages = spg.table_pages_in_protocol_window(
            doc_tables, pu, i, spg.list_protocol_segments(pdf_bytes), exclude_pages=sap_skip,
        )
        all_by_csr[label] = pages

    manifest = build_selection_manifest(rec_dicts, all_table_pages_by_csr=all_by_csr, study_id=study_id)

    summary = {
        "total_detected_tables": len(records),
        "results_tlf_candidates": sum(1 for r in records if r.results_tlf_classification == "CANDIDATE"),
        "protocol_design_tables": sum(1 for r in records if r.table_category == "PROTOCOL_DESIGN"),
        "sap_methodology_tables": sum(
            1 for r in records if r.table_category == "SAP_STATISTICAL_METHODOLOGY"
        ),
        "supplementary_results_tables": sum(
            1 for r in records if r.table_category == "SUPPLEMENTARY_RESULTS"
        ),
        "unresolved_tables": sum(
            1 for r in records if r.table_category in ("UNRESOLVED", "OTHER")
        ),
        "continuation_groups": len(cont_groups),
        "review_required": sum(1 for r in records if r.review_status == ReviewStatus.REVIEW_REQUIRED.value),
        "all_table_pages_count": manifest["ALL_TABLE_PAGES"]["page_count"],
        "results_tlf_pages_count": manifest["RESULTS_TLF"]["page_count"],
    }

    return TlfIntelligenceResult(
        source_hash=_source_hash(pdf_bytes)[:16],
        source_filename=source_filename,
        records=records,
        page_detection=page_detection_rows,
        continuation_groups=cont_groups,
        cross_reference_graph=xref,
        selection_manifest=manifest,
        summary={
            **summary,
            "page_discovery_rows": len(page_discovery),
            "fallback_pages": sum(1 for x in page_discovery if x.detection_status == "FALLBACK"),
        },
    )


def export_intelligence_artifacts(result: TlfIntelligenceResult, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    import csv

    reg_path = out_dir / "TABLE_INTELLIGENCE_REGISTRY.csv"
    fields = list(TableIntelligenceRecord.__dataclass_fields__.keys())
    with open(reg_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in result.records:
            row = r.to_dict()
            for k in ("physical_pages", "printed_pages", "detection_methods", "evidence_locations",
                      "classification_rationale", "identity_evidence", "cross_refs_out", "cross_refs_in"):
                if isinstance(row.get(k), list):
                    row[k] = "|".join(str(x) for x in row[k])
            w.writerow(row)

    with open(out_dir / "TABLE_PAGE_DETECTION_RESULTS.csv", "w", newline="", encoding="utf-8") as f:
        if result.page_detection:
            w = csv.DictWriter(f, fieldnames=result.page_detection[0].keys())
            w.writeheader()
            w.writerows(result.page_detection)

    class_rows = [{
        "table_id": r.table_id,
        "table_category": r.table_category,
        "semantic_confidence": r.semantic_confidence,
        "results_tlf_classification": r.results_tlf_classification,
        "rationale": " | ".join(r.classification_rationale),
    } for r in result.records]
    with open(out_dir / "TABLE_CLASSIFICATION_RESULTS.csv", "w", newline="", encoding="utf-8") as f:
        if class_rows:
            w = csv.DictWriter(f, fieldnames=class_rows[0].keys())
            w.writeheader()
            w.writerows(class_rows)

    with open(out_dir / "TABLE_CONTINUATION_MAPPING.csv", "w", newline="", encoding="utf-8") as f:
        if result.continuation_groups:
            w = csv.DictWriter(f, fieldnames=result.continuation_groups[0].keys())
            w.writeheader()
            w.writerows(result.continuation_groups)

    (out_dir / "TABLE_CROSS_REFERENCE_GRAPH.json").write_text(
        json.dumps(result.cross_reference_graph, indent=2), encoding="utf-8",
    )
    (out_dir / "TLF_SELECTION_MANIFEST.json").write_text(
        json.dumps(result.selection_manifest, indent=2), encoding="utf-8",
    )

    review_rows = [{
        "table_id": r.table_id,
        "physical_page": r.physical_pages[0] if r.physical_pages else "",
        "review_status": r.review_status,
        "reason": "scanned_or_borderless" if r.review_status == ReviewStatus.REVIEW_REQUIRED.value else "",
    } for r in result.records if r.review_status == ReviewStatus.REVIEW_REQUIRED.value]
    with open(out_dir / "TABLE_REVIEW_REQUIRED.csv", "w", newline="", encoding="utf-8") as f:
        if review_rows:
            w = csv.DictWriter(f, fieldnames=review_rows[0].keys())
            w.writeheader()
            w.writerows(review_rows)
