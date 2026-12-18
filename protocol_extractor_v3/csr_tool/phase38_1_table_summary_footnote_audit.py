"""Audit TLF tables + SoA + figures: summary quality, captions, footnotes."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_assembly as CA
import csr_figures as CF
import csr_speed as cs
import pip_bridge
import study_package_gate as spg

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
OUT = ROOT.parent / "phase38_1" / "TABLE_SUMMARY_FOOTNOTE_AUDIT.json"

_NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%|\bn\s*=\s*\d+|\bN\s*=\s*\d+|\b\d+\s+(?:days?|weeks?)", re.I)
_STAT_RE = re.compile(
    r"\b(?:p\s*[<=>≤≥]\s*[\d.]+|95%\s*CI|hazard ratio|HR\s+[\d.]+|mean|median|SD\b|OR\s+[\d.]+)",
    re.I,
)


def _summary_ok(text: str) -> dict:
    t = (text or "").strip()
    words = len(t.split())
    return {
        "words": words,
        "has_number": bool(_NUM_RE.search(t)),
        "has_stat_or_rationale": bool(_STAT_RE.search(t)),
        "mentions_table_purpose": bool(
            re.search(r"(?i)table|presents|shows|summariz|assessment|endpoint|population|schedule|visit", t)
        ),
        "ok": words >= 45 and bool(_NUM_RE.search(t)) and bool(
            re.search(r"(?i)presents|shows|summariz|lists|reports|compared|population|schedule|visit|assessment", t)
        ),
    }


def main() -> int:
    if not PROTO.is_file():
        print("Missing protocol", PROTO, file=sys.stderr)
        return 2
    raw = PROTO.read_bytes()
    r = pip_bridge.extract_pdf(raw, PROTO.name, force=False)
    tv = spg.embedded_tlf_view(r, getattr(r, "document_id", "DOC"))
    sources = [("protocol", r)]
    if tv:
        sources.append(("tlf", tv))
    items, _ = CA.collect_tlf_items(sources)
    items = CA.enrich_table_captions_and_footnotes(items, r)
    items, _ = CA.dedupe_tlf_items(items)
    glossary = CA.abbreviation_glossary(sources)
    soa = CA.schedule_of_assessments(r)
    if soa:
        soa.summary = CA.populate_soa_summary(soa, glossary=glossary, protocol_result=r)
    figs = CF.collect_figures(protocol_result=r, tlf_results=[tv] if tv else None)

    if not cs.skip_table_summary() and items:

        def _summ(it):
            return CA.summarize_table(
                it.name,
                it.markdown,
                glossary=glossary,
                footnote=getattr(it, "footnote", "") or "",
                formal_caption=getattr(it, "formal_caption", "") or "",
            )

        cs.parallel_table_summaries(items, _summ, n_total=len(items))

    rows = []
    missing_sum = thin_sum = 0
    missing_cap = missing_fn = 0
    for it in items:
        md = it.markdown or ""
        if not re.search(r"^\s*\|", md, re.M):
            continue
        cap = (it.formal_caption or it.name or "").strip()
        fn = (it.footnote or "").strip()
        summ = (getattr(it, "summary", None) or "").strip()
        sq = _summary_ok(summ)
        if not summ:
            missing_sum += 1
        elif not sq["ok"]:
            thin_sum += 1
        if not cap:
            missing_cap += 1
        if not fn:
            _, md_fn = CA._split_md_table_footnote(md)
            if not md_fn.strip():
                missing_fn += 1
        rows.append(
            {
                "name": it.name,
                "key": it.key,
                "caption": cap[:100],
                "footnote_chars": len(fn),
                "summary": summ[:280],
                "summary_quality": sq,
            }
        )

    soa_row = None
    if soa:
        soa_row = {
            "summary_words": len((soa.summary or "").split()),
            "summary_preview": (soa.summary or "")[:320],
            "has_grid": "|" in (soa.markdown or ""),
            "footnote_block": bool(CA._soa_footnote_text(soa.markdown or "")),
        }

    fig_rows = []
    for i, fig in enumerate(figs or []):
        cap = (getattr(fig, "caption", None) or getattr(fig, "title", None) or "").strip()
        expl = (getattr(fig, "explanation", None) or getattr(fig, "summary", None) or "").strip()
        fig_rows.append(
            {
                "index": i,
                "caption": cap[:120],
                "explanation_words": len(expl.split()),
                "has_explanation": len(expl.split()) >= 30,
            }
        )

    payload = {
        "tables_with_grid": len(rows),
        "missing_summary": missing_sum,
        "thin_summary": thin_sum,
        "summary_coverage_pct": round(100 * (len(rows) - missing_sum - thin_sum) / max(len(rows), 1), 1),
        "missing_caption": missing_cap,
        "missing_footnote": missing_fn,
        "soa": soa_row,
        "figures": {"count": len(fig_rows), "with_explanation": sum(1 for f in fig_rows if f["has_explanation"])},
        "sample_tables": rows[:20],
        "figures_detail": fig_rows[:15],
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in payload.items() if k not in ("sample_tables", "figures_detail")}, indent=2))
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())