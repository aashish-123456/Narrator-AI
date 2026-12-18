"""Build {tlf_id: {title, rows, footnote}} from segmented TLF pages. No model."""
from __future__ import annotations

import csr_tool.tlf_layout as tlf_layout


def structure_tlfs(tlfs) -> dict:
    out = {}
    for table in tlfs or []:
        rows = tlf_layout.parse(getattr(table, "lines", None) or [])
        if not rows:
            text = getattr(table, "text", "") or ""
            lines = [ln for ln in text.splitlines() if ln.strip()]
            rows = tlf_layout.parse(lines) if lines else []
        if not rows:
            continue
        n_cols = max((len(r) for r in rows), default=0)
        out[table.tid] = {
            "title": table.title,
            "rows": rows,
            "columns": rows[0] if rows else [],
            "n_cols": n_cols,
            "n_rows": max(0, len(rows) - 1),
            "footnote": " ".join(getattr(table, "footnotes", None) or []).strip(),
            "category": getattr(table, "category", ""),
        }
    return out


def overlay(base: dict, verified: dict) -> dict:
    """Verified transcription wins for the same TLF id; layout parse fills the rest."""
    merged = dict(base or {})
    for key, value in (verified or {}).items():
        if value and value.get("rows"):
            merged[key] = value
    return {k: v for k, v in merged.items() if v.get("rows")}
