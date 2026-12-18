"""ALL_TABLE_PAGES vs RESULTS_TLF selection layers."""
from __future__ import annotations

from tlf_intelligence_schemas import TableCategory
from tlf_table_classification import is_results_tlf_category


def build_selection_manifest(
    records: list[dict],
    *,
    all_table_pages_by_csr: dict[str, list[int]] | None = None,
    study_id: str = "",
) -> dict:
    """Two explicit outputs; broad inventory preserved separately."""
    all_pages: set[int] = set()
    results_pages: set[int] = set()
    results_table_ids: list[str] = []

    for rec in records:
        for p in rec.get("physical_pages") or [rec.get("physical_page")]:
            if p:
                all_pages.add(int(p))

    for rec in records:
        cat = rec.get("table_category", "")
        rtc = rec.get("results_tlf_classification", "")
        comp = (rec.get("component_type") or "").upper()
        if comp == "STATISTICAL_ANALYSIS_PLAN":
            continue
        if rtc == "CANDIDATE" and is_results_tlf_category(cat):
            tid = rec.get("table_id", "")
            results_table_ids.append(tid)
            for p in rec.get("physical_pages") or []:
                results_pages.add(int(p))
        elif cat == TableCategory.SUPPLEMENTARY_RESULTS.value and rtc != "NOT_RESULTS":
            results_table_ids.append(rec.get("table_id", ""))
            for p in rec.get("physical_pages") or []:
                results_pages.add(int(p))

    manifest = {
        "study_id": study_id,
        "ALL_TABLE_PAGES": {
            "description": "Every qualifying table-bearing page (structural inventory; existing TLF page rule).",
            "physical_pages": sorted(all_pages),
            "page_count": len(all_pages),
            "by_csr": all_table_pages_by_csr or {},
        },
        "RESULTS_TLF": {
            "description": "Tables classified as clinical/supplementary results with component evidence (not all grids).",
            "physical_pages": sorted(results_pages),
            "page_count": len(results_pages),
            "table_ids": results_table_ids,
        },
        "distinction": (
            "ALL_TABLE_PAGES follows find_tables structural inventory + protocol/SAP boundaries. "
            "RESULTS_TLF is a separate semantic layer; a detected table is not automatically a results TLF."
        ),
    }
    return manifest
