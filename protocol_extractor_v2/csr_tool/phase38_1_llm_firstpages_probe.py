"""Compare cover / §1 / §2 / population paths with use_llm=True vs False."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "phase38_1" / "LLM_FIRST_PAGES_PROBE.json"
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
    r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf"
)

import sys

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM", "1")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")


def _field_map(page) -> dict:
    import csr_builder as B

    return {k: {"value": (page.get(k).value or "")[:500], "filled": page.get(k).filled,
                "source": page.get(k).source} for k in B.FIELD_LABELS}


def _synopsis_keys(syn, keys) -> dict:
    return {k: {"value": (syn.get(k).value or "")[:400], "filled": syn.get(k).filled,
                "source": syn.get(k).source, "note": (syn.get(k).note or "")[:120]}
            for k in keys}


def _run(use_llm: bool, proto_res) -> dict:
    import csr_builder
    import csr_synopsis
    import csr_export as ce

    t0 = time.time()
    page = csr_builder.build_csr_title_page(proto_res, use_llm=use_llm)
    t_title = time.time() - t0

    t0 = time.time()
    syn = csr_synopsis.build_csr_synopsis(proto_res, title_page=page, use_llm=use_llm)
    t_syn = time.time() - t0

    cover_num = ce._protocol_number_for_cover(page)
    title_html = ce._title_html(page)
    syn_html1 = ce._synopsis_verbatim_html(syn)
    syn_html2 = ce._synopsis_table2_verbatim_html(syn)

    pop_keys = (
        "n_planned", "n_analysed", "methodology", "diagnosis", "study_centres",
        "objective_primary", "duration_treatment",
    )
    sp = getattr(page, "study_population_10", None) or {}

    return {
        "use_llm": use_llm,
        "seconds": {"title_page": round(t_title, 2), "synopsis": round(t_syn, 2)},
        "llm_used": getattr(page, "llm_used", False),
        "title_error": (getattr(page, "error", "") or "")[:300],
        "filled_count": page.filled_count,
        "cover": {
            "study_title": (page.get("study_title").value or "")[:200],
            "study_number_for_cover": cover_num,
            "protocol_field": (page.get("protocol").value or "")[:120],
            "cover_date": getattr(page, "cover_date", "") or "",
        },
        "title_page_fields": _field_map(page),
        "title_html_chars": len(title_html),
        "title_html_row_count": title_html.count("<tr>"),
        "inclusion_preview": (page.inclusion.value or "")[:350] if page.inclusion else "",
        "exclusion_preview": (page.exclusion.value or "")[:350] if page.exclusion else "",
        "study_population_10": {
            k: {"value": (getattr(v, "value", "") or "")[:400],
                "filled": getattr(v, "filled", False),
                "source": getattr(v, "source", "")}
            for k, v in (sp.items() if isinstance(sp, dict) else [])
        },
        "synopsis_amendment": getattr(syn, "synopsis_amendment_label", "") or "",
        "synopsis_region_chars": len(syn.verbatim_region or ""),
        "synopsis_table1_chars": len(syn.verbatim_table1_region or ""),
        "synopsis_table2_chars": len(syn.verbatim_table2_region or ""),
        "synopsis_population_fields": _synopsis_keys(syn, pop_keys),
        "synopsis_export_html_chars": len(syn_html1) + len(syn_html2),
    }


def main() -> None:
    import pip_bridge

    if not PROTO.is_file():
        raise SystemExit(f"Missing protocol PDF: {PROTO}")
    proto_res = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)

    out = {
        "protocol": str(PROTO),
        "CSR_SYNOPSIS_VERBATIM": os.environ.get("CSR_SYNOPSIS_VERBATIM"),
        "CSR_LLM_PROVIDER": os.environ.get("CSR_LLM_PROVIDER", ""),
        "without_llm": _run(False, proto_res),
        "with_llm": _run(True, proto_res),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()