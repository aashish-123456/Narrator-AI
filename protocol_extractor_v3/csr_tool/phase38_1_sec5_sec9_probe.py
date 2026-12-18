"""Quick §5.1 ethics rows + §9 lift sanity check."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)
sys.path.insert(0, str(ROOT))

import csr_builder
import csr_export as ce
import csr_section12_evidence as ev
import csr_sections_56 as s56
import pip_bridge


def main() -> int:
    r = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    page = csr_builder.build_csr_title_page(r, use_llm=True, use_llm_title=False)
    subs = s56.extract_section5_subs(r, page, use_llm=True)
    rows = subs[0].get("ethics_committee_rows") or []
    ec = (subs[0].get("ethics_committee_table") or "").strip()
    print("ethics_committee_rows", len(rows))
    print("ec_table newlines", ec.count("\n"))
    print("parsed_lines", len(ce._parse_committee_lines(ec)))
    bl = ev.lift_section_blocks(r, ce._INVEST_PLAN_PATS, "STUDY_DESIGN", include_figures=False)
    md = ""
    if bl:
        md = bl[0].markdown
        import csr_builder as cb
        md = cb._strip_schedule_of_events_promo(cb._strip_soe_block(md))
    print("sec91_lift_chars_after_soa_strip", len(md))
    ok = len(rows) >= 2 and ec.count("\n") >= 2
    print("pass", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())