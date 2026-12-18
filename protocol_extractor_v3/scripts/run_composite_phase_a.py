"""Run Phase A composite analysis and write document_boundaries.json."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from composite_document_orchestrator import run_phase_a, write_document_boundaries_json
from csr_generation_readiness import assess_from_composite
from document_relationship_graph import build_relationship_graph


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--out-dir", type=Path, default=Path("composite_out"))
    args = ap.parse_args()
    b = args.pdf.read_bytes()
    res = run_phase_a(b, source_filename=args.pdf.name)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_document_boundaries_json(res, args.out_dir / "document_boundaries.json")
    (args.out_dir / "composite_phase_a.json").write_text(
        json.dumps(res.to_dict(), indent=2), encoding="utf-8")
    graph = build_relationship_graph(res.classifications)
    (args.out_dir / "document_relationship_graph.json").write_text(
        json.dumps(graph, indent=2), encoding="utf-8")
    readiness = assess_from_composite(res.to_dict())
    (args.out_dir / "generation_readiness.json").write_text(
        json.dumps(readiness, indent=2), encoding="utf-8")
    print(f"Components: {len(res.boundaries.components)}")
    for c in res.boundaries.components:
        print(f"  {c.component_id} {c.document_type} pp.{c.physical_page_start}-{c.physical_page_end}")
    print(f"Wrote {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
