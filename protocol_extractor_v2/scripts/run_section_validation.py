"""Run nested §1–§14 validation for a protocol (+ optional SAP/TLF) package."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser(description="CSR section-by-section validation")
    ap.add_argument("protocol", type=Path, help="Protocol PDF path")
    ap.add_argument("--sap", type=Path, default=None)
    ap.add_argument("--tlf", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None, help="Write JSON report")
    args = ap.parse_args()

    from pip_bridge import extract_pdf
    import csr_builder
    import csr_synopsis
    import csr_assembly
    import csr_sections_56
    import csr_section_validation as vld

    proto = extract_pdf(args.protocol.read_bytes(), args.protocol.name)
    sap = extract_pdf(args.sap.read_bytes(), args.sap.name) if args.sap else None
    tlf = extract_pdf(args.tlf.read_bytes(), args.tlf.name) if args.tlf else None

    page = csr_builder.build_csr_title_page(proto, use_llm=False)
    syn = csr_synopsis.build_csr_synopsis(proto, title_page=page, sap_result=sap, use_llm=False)
    obj = csr_assembly.objectives_content(proto)
    sec5 = csr_sections_56.extract_section5_subs_with_title_page(proto, page)
    pers = csr_sections_56.extract_section6_personnel(page, proto)
    tlf_items = csr_assembly.tlf_items(tlf) if tlf else []

    report = vld.validate_content_build(
        page, tlf_items=tlf_items, objectives=obj, synopsis=syn,
        sec5_subs=sec5, personnel=pers, study_label=args.protocol.stem,
    )
    md = vld.format_report_md(report)
    print(md)
    if args.out:
        args.out.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        print(f"\nWrote {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
