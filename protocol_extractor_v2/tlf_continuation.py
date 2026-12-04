"""Multi-page table continuation grouping (conservative)."""
from __future__ import annotations

import re
from collections import defaultdict

from tlf_table_detection import TableCandidate


def _normalize_table_num(num: str) -> str:
    s = re.sub(r"\s+", " ", (num or "").strip().lower())
    return s


def _col_count(cand: TableCandidate) -> int:
    d = cand.signals.structural_detail or {}
    return int(d.get("col_count") or 0)


def build_continuation_groups(candidates: list[TableCandidate]) -> tuple[list[dict], dict[str, str]]:
    """Assign continuation_group_id; return group metadata and table_id -> group map."""
    by_page: dict[int, list[TableCandidate]] = defaultdict(list)
    for c in candidates:
        by_page[c.page].append(c)

    groups: list[dict] = []
    assigned: dict[str, str] = {}
    gid = 0

    # Group by explicit table number across consecutive pages
    num_index: dict[str, list[TableCandidate]] = defaultdict(list)
    for c in candidates:
        n = _normalize_table_num(c.table_number)
        if n:
            num_index[n].append(c)

    for num, items in num_index.items():
        items = sorted(items, key=lambda x: x.page)
        if len(items) < 2:
            continue
        # Require consecutive or gap-1 pages and similar column counts when known
        cols = [_col_count(x) for x in items if _col_count(x)]
        if cols and max(cols) - min(cols) > 2:
            continue
        pages = [x.page for x in items]
        if max(pages) - min(pages) + 1 > len(pages) + 2:
            continue
        gid += 1
        group_id = f"CONT-{gid:04d}"
        groups.append({
            "continuation_group_id": group_id,
            "table_number": num,
            "physical_pages": pages,
            "evidence": ["matching_table_number", "page_proximity"],
        })
        for x in items:
            assigned[f"{x.page}:{x.table_index}"] = group_id

    # Repeated header heuristic on consecutive pages (same section, no table number)
    sorted_pages = sorted(by_page.keys())
    run: list[TableCandidate] = []
    for p in sorted_pages:
        for c in by_page[p]:
            if c.table_number:
                continue
            hdr = (c.section_heading or "")[:60].lower()
            if not hdr:
                continue
            if run and run[-1].page == p - 1 and run[-1].section_heading[:60].lower() == hdr:
                cc0, cc1 = _col_count(run[-1]), _col_count(c)
                if cc0 and cc1 and abs(cc0 - cc1) <= 1:
                    run.append(c)
                    continue
            if len(run) >= 2:
                gid += 1
                group_id = f"CONT-{gid:04d}"
                pages = [x.page for x in run]
                groups.append({
                    "continuation_group_id": group_id,
                    "table_number": "",
                    "physical_pages": pages,
                    "evidence": ["repeated_section_header", "similar_column_count"],
                })
                for x in run:
                    assigned[f"{x.page}:{x.table_index}"] = group_id
            run = [c]
    if len(run) >= 2:
        gid += 1
        group_id = f"CONT-{gid:04d}"
        groups.append({
            "continuation_group_id": group_id,
            "table_number": "",
            "physical_pages": [x.page for x in run],
            "evidence": ["repeated_section_header", "similar_column_count"],
        })
        for x in run:
            assigned[f"{x.page}:{x.table_index}"] = group_id

    return groups, assigned
