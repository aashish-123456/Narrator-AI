"""Dry structural profile of Phase 38 pipeline cost (no LLM / no vision repair).

Shows what drives multi-hour runs: table count, vision-repair queue, figure count.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
os.environ["CSR_VISION_RECOVER_TABLES"] = "0"
os.environ.setdefault("CSR_ALLOW_FAST_BUILD", "1")
os.environ["CSR_FAST_BUILD"] = "1"

import csr_assembly as CA
import csr_figures as CF
import pip_bridge
import study_package_gate as spg

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
OUT = ROOT.parent / "phase38_1" / "PIPELINE_PROFILE.json"


def main() -> int:
    if not PROTO.is_file():
        print("missing", PROTO)
        return 2
    t0 = time.time()
    r = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    t_extract = time.time() - t0
    tv = spg.embedded_tlf_view(r, getattr(r, "document_id", "DOC"))
    sources = [("protocol", r)]
    if tv:
        sources.append(("tlf", tv))
    items, _ = CA.collect_tlf_items(sources)
    items = CA.enrich_table_captions_and_footnotes(items, r)
    items, _ = CA.dedupe_tlf_items(items)
    vision_todo = [it for it in items if CA.table_needs_vision_recovery(it)]
    figs = CF.collect_figures(protocol_result=r, tlf_results=[tv] if tv else None)
    n_tables = len(items)
    est_llm_table_calls = n_tables * 2  # ensure_table_summary_quality typical
    est_figure_calls = len(figs or []) * 2  # explain + explain_missing
    payload = {
        "extract_pdf_s": round(t_extract, 1),
        "table_items": n_tables,
        "vision_repair_queue": len(vision_todo),
        "vision_repair_keys": [getattr(x, "key", "") for x in vision_todo[:20]],
        "figures": len(figs or []),
        "est_llm_table_calls_full_build": est_llm_table_calls,
        "est_figure_llm_calls_full_build": est_figure_calls,
        "why_slow": [
            "extract_pdf on 267-page composite (tens of seconds to a few minutes)",
            f"vision_repair: {len(vision_todo)} tables × NVIDIA vision (minutes each if enabled)",
            f"table_summaries: ~{n_tables} tables × up to 3 LLM retries (parallel helps)",
            f"figure_explain: ~{len(figs or [])} × 2 passes",
            "fill_template Word COM + optional PDF export",
            "capture_summaries used sequential LLM before fix — now parallel",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())