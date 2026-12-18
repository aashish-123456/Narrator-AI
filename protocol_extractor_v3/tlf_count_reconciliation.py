"""Reconcile table / page / category counts."""
from __future__ import annotations

from collections import Counter


def reconcile_counts(records: list[dict], manifest: dict, summary: dict) -> list[dict]:
    pages_with_records = set()
    multi = Counter()
    for r in records:
        for p in r.get("physical_pages") or []:
            pages_with_records.add(int(p))
            multi[int(p)] += 1

    cat_counts = Counter(r.get("table_category") for r in records)
    rows = [
        {"metric": "detected_table_records", "value": len(records), "explanation": "One row per table candidate"},
        {"metric": "unique_table_bearing_pages", "value": len(pages_with_records), "explanation": "Distinct physical pages with ≥1 candidate"},
        {"metric": "pages_with_multiple_candidates", "value": sum(1 for c in multi.values() if c > 1), "explanation": "Multi-table pages"},
        {"metric": "ALL_TABLE_PAGES_manifest", "value": manifest.get("ALL_TABLE_PAGES", {}).get("page_count"), "explanation": "Structural inventory pages"},
        {"metric": "RESULTS_TLF_pages_manifest", "value": manifest.get("RESULTS_TLF", {}).get("page_count"), "explanation": "Semantic results layer pages"},
        {"metric": "summary_results_candidates", "value": summary.get("results_tlf_candidates"), "explanation": "Records with results_tlf_classification=CANDIDATE"},
        {"metric": "category_SAP", "value": cat_counts.get("SAP_STATISTICAL_METHODOLOGY", 0), "explanation": "Classified SAP tables"},
        {"metric": "category_PROTOCOL_DESIGN", "value": cat_counts.get("PROTOCOL_DESIGN", 0), "explanation": "Protocol design tables"},
        {"metric": "category_SUPPLEMENTARY", "value": cat_counts.get("SUPPLEMENTARY_RESULTS", 0), "explanation": "Supplementary results"},
        {"metric": "category_UNRESOLVED", "value": cat_counts.get("UNRESOLVED", 0) + cat_counts.get("OTHER", 0), "explanation": "Unresolved + other"},
    ]
    diff = (manifest.get("ALL_TABLE_PAGES", {}).get("page_count") or 0) - len(pages_with_records)
    rows.append({
        "metric": "manifest_minus_unique_pages",
        "value": diff,
        "explanation": "Non-zero if structural inventory includes pages without intelligence candidates",
    })
    return rows
