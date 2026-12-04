"""Audit TLF/protocol tables: caption + footnote coverage for CSR export."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_assembly as CA
import pip_bridge
import study_package_gate as spg

import os

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
OUT = ROOT.parent / "phase38_1" / "TABLE_FOOTNOTE_AUDIT.json"


def main() -> int:
    if not PROTO.is_file():
        print("Missing protocol", PROTO, file=sys.stderr)
        return 2
    raw = PROTO.read_bytes()
    r = pip_bridge.extract_pdf(raw, PROTO.name, force=False)
    sources = [("protocol", r)]
    tv = spg.embedded_tlf_view(r, getattr(r, "document_id", "DOC"))
    if tv is not None:
        sources.append(("tlf", tv))
    items, _ = CA.collect_tlf_items(sources)
    items = CA.enrich_table_captions_and_footnotes(items, r)
    items, _ = CA.dedupe_tlf_items(items)

    rows = []
    missing_fn = missing_cap = 0
    for it in items:
        md = it.markdown or ""
        has_grid = bool(re.search(r"^\s*\|", md, re.M))
        if not has_grid:
            continue
        cap = (it.formal_caption or it.name or "").strip()
        fn = (it.footnote or "").strip()
        _, md_fn = CA._split_md_table_footnote(md)
        has_cap = bool(cap) and cap.lower() != "table"
        has_fn = bool(fn) or bool(md_fn.strip())
        if not has_fn:
            missing_fn += 1
        if not has_cap:
            missing_cap += 1
        rows.append(
            {
                "name": it.name,
                "key": it.key,
                "has_caption": has_cap,
                "caption": cap[:120],
                "footnote_chars": len(fn),
                "footnote_in_md_chars": len(md_fn.strip()),
                "has_footnote": has_fn,
                "grid_rows": len([ln for ln in md.splitlines() if ln.strip().startswith("|")]),
            }
        )

    summary = {
        "tables_with_grid": len(rows),
        "missing_footnote": missing_fn,
        "missing_caption": missing_cap,
        "footnote_coverage_pct": round(100 * (len(rows) - missing_fn) / max(len(rows), 1), 1),
        "caption_coverage_pct": round(100 * (len(rows) - missing_cap) / max(len(rows), 1), 1),
    }
    payload = {"summary": summary, "tables": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())