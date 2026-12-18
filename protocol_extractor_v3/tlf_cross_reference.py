"""Cross-reference extraction and conservative linking."""
from __future__ import annotations

import re
from collections import defaultdict

from tlf_table_detection import extract_table_references


def build_cross_reference_graph(
    page_texts: dict[int, str],
    table_records: list[dict],
) -> dict:
    """Nodes: tables + refs; edges: REFERS_TO (resolved) or UNRESOLVED_REF."""
    by_num: dict[str, list[str]] = defaultdict(list)
    for rec in table_records:
        num = (rec.get("table_number") or "").strip().lower()
        tid = rec.get("table_id", "")
        if num:
            by_num[num].append(tid)
        cap = (rec.get("caption") or "").lower()
        if cap:
            by_num[cap[:40]].append(tid)

    edges = []
    unresolved = []
    for page, text in sorted(page_texts.items()):
        refs = extract_table_references(text)
        for ref in refs:
            key = ref.lower()
            targets = []
            for num, tids in by_num.items():
                if num and num in key:
                    targets.extend(tids)
            if len(targets) == 1:
                edges.append({
                    "from": f"page:{page}",
                    "to": targets[0],
                    "type": "REFERS_TO",
                    "evidence": ref,
                })
            elif len(targets) > 1:
                unresolved.append({
                    "from": f"page:{page}",
                    "ref": ref,
                    "candidates": targets,
                    "reason": "ambiguous_table_number",
                })
            else:
                unresolved.append({
                    "from": f"page:{page}",
                    "ref": ref,
                    "candidates": [],
                    "reason": "no_matching_table",
                })

    return {
        "edges": edges,
        "unresolved": unresolved,
        "node_count": len(table_records) + len(page_texts),
    }
