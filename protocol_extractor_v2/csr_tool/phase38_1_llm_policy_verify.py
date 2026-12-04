"""Verify LLM policy: no §1/cover LLM; §2 T1 verbatim; §2 T2 + body LLM-enriched."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "phase38_1" / "LLM_POLICY_VERIFY.json"
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))
load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

os.environ.setdefault("CSR_TITLE_PAGE_LLM", "0")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_LLM", "0")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_MODE", "protocol")


def _filled_keys(syn, keys):
    return {k: bool(syn.get(k).filled and (syn.get(k).value or "").strip()) for k in keys}


def main() -> int:
    import csr_builder
    import csr_export as ce
    import csr_synopsis
    import pip_bridge

    if not PROTO.is_file():
        print("missing protocol", PROTO)
        return 2
    r = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    page = csr_builder.build_csr_title_page(r, use_llm=True, use_llm_title=False)
    syn = csr_synopsis.build_csr_synopsis(r, title_page=page, use_llm=False)

    t1 = ce._synopsis_verbatim_html(syn) or ""
    t2v = ce._synopsis_table2_verbatim_html(syn) or ""
    t2_rows = ce._parse_synopsis_table2_protocol(syn.verbatim_table2_region or "")
    t2 = ce._synopsis_table2_html(syn) or ""

    sp = getattr(page, "study_population_10", {}) or {}
    pop = {k: bool(getattr(v, "filled", False) and (getattr(v, "value", "") or "").strip())
           for k, v in sp.items()}

    syn_keys = _filled_keys(syn, [
        "n_planned", "study_centres", "eval_primary", "eval_secondary",
        "objective_primary", "methodology", "statistical_methods", "diagnosis_inclusion",
    ])

    report = {
        "title_page_llm_used": getattr(page, "llm_used", False),
        "title_filled_count": page.filled_count,
        "cover_protocol": ce._protocol_number_for_cover(page),
        "table1_row_estimate": t1.count("<tr>"),
        "table1_has_sponsor": "Pharvaris" in t1,
        "table1_no_study_endpoints": "Study Endpoints:" not in t1,
        "table2_protocol_rows": len(t2_rows),
        "table2_export_chars": len(t2),
        "table2_export_has_primary": "Primary Efficacy" in t2,
        "table2_export_protocol_only": "Populated from" in t2 and "protocol text" in t2,
        "synopsis_amendment": getattr(syn, "synopsis_amendment_label", ""),
        "synopsis_fields_filled": syn_keys,
        "study_population_10": pop,
        "inclusion_chars": len((page.inclusion.value or "") if page.inclusion else ""),
        "checks_ok": [],
        "checks_fail": [],
    }
    checks = [
        ("title_no_llm", not report["title_page_llm_used"]),
        ("cover_protocol_id", report["cover_protocol"] == "PHA022121-C306"),
        ("table1_verbatim", report["table1_row_estimate"] >= 10 and report["table1_no_study_endpoints"]),
        ("table2_nonempty", report["table2_export_chars"] > 200),
        ("table2_protocol_rows", report["table2_protocol_rows"] >= 3),
        ("table2_from_protocol", report["table2_export_protocol_only"]),
        ("population_disposition", pop.get("disposition", False)),
    ]
    for name, ok in checks:
        (report["checks_ok"] if ok else report["checks_fail"]).append(name)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if not report["checks_fail"] else 1


if __name__ == "__main__":
    raise SystemExit(main())