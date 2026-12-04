"""Shadow comparison: ALL_TABLE_PAGES vs RESULTS_TLF (default build unchanged)."""
from __future__ import annotations

import study_package_gate as spg


def shadow_routing_comparison(pdf_bytes: bytes, selection_manifest: dict) -> dict:
    plans = spg.plan_csr_builds(pdf_bytes)
    sap = spg._sap_page_numbers(pdf_bytes)
    all_inv = set(selection_manifest.get("ALL_TABLE_PAGES", {}).get("physical_pages") or [])
    results = set(selection_manifest.get("RESULTS_TLF", {}).get("physical_pages") or [])
    by_csr = selection_manifest.get("ALL_TABLE_PAGES", {}).get("by_csr") or {}

    rows = []
    for label, pages in by_csr.items():
        ps = set(pages)
        rows.append({
            "csr": label,
            "all_table_only": sorted(ps - results),
            "results_only": sorted(results & ps - all_inv),  # usually empty
            "shared": sorted(ps & results),
            "all_count": len(ps),
            "results_count": len(ps & results),
            "sap_excluded_ok": all(p not in sap for p in ps),
        })

    return {
        "document_level": {
            "all_table_only": sorted(all_inv - results),
            "results_only": sorted(results - all_inv),
            "shared": sorted(all_inv & results),
            "sap_pages_excluded_from_csr_tlf": sorted(sap),
        },
        "by_csr": rows,
        "note": "Shadow mode — default CSR build still uses ALL_TABLE_PAGES per protocol window.",
    }


def comparison_csv_rows(shadow: dict) -> list[dict]:
    out = []
    dl = shadow.get("document_level") or {}
    for p in dl.get("all_table_only") or []:
        out.append({"page": p, "in_all_table": 1, "in_results_tlf": 0, "bucket": "ALL_ONLY"})
    for p in dl.get("results_only") or []:
        out.append({"page": p, "in_all_table": 0, "in_results_tlf": 1, "bucket": "RESULTS_ONLY"})
    for p in dl.get("shared") or []:
        out.append({"page": p, "in_all_table": 1, "in_results_tlf": 1, "bucket": "SHARED"})
    return out
