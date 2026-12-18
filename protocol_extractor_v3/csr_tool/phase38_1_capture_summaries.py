"""Capture full CSR table / SoA / figure summaries as written by summarize_table (for review)."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception as _csr_exc:
    swallow(_csr_exc, "csr_tool/phase38_1_capture_summaries")
os.environ.setdefault("CSR_RENUMBER_FIGURES", "1")

import csr_assembly as CA
import csr_figures as CF
import csr_speed as cs
import pip_bridge
import study_package_gate as spg
from csr_exc import swallow

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
OUT_JSON = ROOT.parent / "phase38_1" / "TABLE_SUMMARIES_CAPTURE.json"
OUT_MD = ROOT.parent / "phase38_1" / "TABLE_SUMMARIES_CAPTURE.md"

def _min_tier() -> str:
    return os.environ.get("CSR_SUMMARY_MIN_TIER", "good").strip().lower() or "good"


def _profile(msg: str, t0: float) -> float:
    if os.environ.get("CSR_PIPELINE_PROFILE", "1").strip().lower() not in (
        "0", "false", "no", "off",
    ):
        print(f"[capture +{time.time() - t0:.1f}s] {msg}", flush=True)
    return time.time()


def main() -> int:
    if not PROTO.is_file():
        print("Missing protocol", PROTO, file=sys.stderr)
        return 2
    cs.apply_build_env()
    fast = cs.is_fast_build()
    t_step = time.time()
    raw = PROTO.read_bytes()
    r = pip_bridge.extract_pdf(raw, PROTO.name, force=False)
    t_step = _profile("extract_pdf", t_step)
    tv = spg.embedded_tlf_view(r, getattr(r, "document_id", "DOC"))
    sources: list[tuple[str, object]] = [("protocol", r)]
    if tv:
        sources.append(("tlf", tv))
    items, _ = CA.collect_tlf_items(sources)
    miss_s = CA.missing_supplementary_table_labels(r, items)
    if miss_s:
        items.extend(CA.extract_sn_tables(r, labels=miss_s))
    items = CA.enrich_table_captions_and_footnotes(items, r)
    items, _ = CA.dedupe_tlf_items(items)
    repair_stats: dict = {}
    if os.environ.get("CSR_VISION_RECOVER_TABLES", "1").strip().lower() not in (
        "0", "false", "no", "off",
    ):
        items, repair_stats = CA.repair_incomplete_tlf_extractions(r, items)
        items, _ = CA.dedupe_tlf_items(items)
    glossary = ""
    try:
        glossary = CA.abbreviation_glossary(sources)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/phase38_1_capture_summaries")

    soa = CA.schedule_of_assessments(r)
    CA.merge_soa_invest_plan_footnotes(soa, r)
    soa_summary = ""
    if soa:
        soa_summary = CA.populate_soa_summary(soa, glossary=glossary, protocol_result=r)
        soa_summary = CA.ensure_table_summary_quality(
            getattr(soa, "title", None) or "Schedule of Assessments",
            soa.markdown or "",
            glossary=glossary,
            footnote=CA._soa_footnote_text((soa.markdown or "") if soa else ""),
            existing=soa_summary,
            min_tier=_min_tier(),
        )
        soa_summary = CA.normalize_table_summary_opener(
            getattr(soa, "title", None) or "Schedule of Assessments", soa_summary)
        soa.summary = soa_summary
    t_step = _profile("soa + summaries prep", t_step)

    table_items = []
    seen_table_keys: set[str] = set()
    for it in items:
        md = it.markdown or ""
        if not re.search(r"^\s*\|", md, re.M):
            continue
        if it.key in seen_table_keys:
            continue
        seen_table_keys.add(it.key)
        table_items.append(it)

    if not fast and table_items:
        def _summ_capture(it):
            summ = (getattr(it, "summary", None) or "").strip()
            try:
                return CA.ensure_table_summary_quality(
                    it.name,
                    it.markdown,
                    glossary=glossary,
                    footnote=getattr(it, "footnote", "") or "",
                    formal_caption=getattr(it, "formal_caption", "") or "",
                    existing=summ,
                    min_tier=_min_tier(),
                )
            except Exception:
                return summ or cs.table_summary_fallback(it)

        cs.parallel_table_summaries(
            table_items, _summ_capture, n_total=len(table_items))
    t_step = _profile(f"table_summaries ({len(table_items)} parallel)", t_step)

    tables = []
    for it in table_items:
        summ = (getattr(it, "summary", None) or "").strip()
        if not summ and fast:
            summ = cs.table_summary_fallback(it)
            it.summary = summ
        summ = CA.normalize_table_summary_opener(it.name, summ)
        it.summary = summ
        tables.append(
            {
                "key": it.key,
                "name": it.name,
                "section": getattr(it, "section", ""),
                "caption": (it.formal_caption or it.name or "").strip(),
                "footnote": (it.footnote or "").strip(),
                "summary_full": summ,
                "quality": CA.summary_quality_tier(summ, table_md=md),
                "grid_preview": "\n".join(
                    ln for ln in md.splitlines() if ln.strip().startswith("|")
                )[:1200],
            }
        )

    figs = CF.sort_figures_csr(
        CF.collect_figures(protocol_result=r, tlf_results=[tv] if tv else None)
    )
    CF.attach_protocol_context_for_figures(
        figs,
        r,
        objectives_md=getattr(CA.objectives_content(r), "markdown", ""),
    )
    if not fast and figs:
        try:
            fw = int(os.environ.get("CSR_FIGURE_WORKERS", "4"))
        except ValueError:
            fw = 4
        CF.explain_figures(figs, "14", max_workers=max(1, min(fw, len(figs))))
        CF.explain_figures_missing(figs, "14", max_workers=max(1, min(fw, len(figs))))
    t_step = _profile(f"figures ({len(figs or [])})", t_step)

    fig_rows = []
    for i, fig in enumerate(figs or []):
        expl = CF.figure_explanation_text(fig)
        fig_rows.append(
            {
                "index": i,
                "csr_number": getattr(fig, "number", "") or "",
                "orig_number": getattr(fig, "orig_number", "") or "",
                "caption": (getattr(fig, "caption", None) or getattr(fig, "title", "") or "").strip(),
                "footnote": (getattr(fig, "footnote", "") or "").strip(),
                "explanation_full": expl,
                "quality": CA.summary_quality_tier(expl, is_figure=True),
            }
        )

    tiers = {"strong": 0, "good": 0, "thin": 0, "missing": 0}
    for t in tables:
        tiers[t["quality"]["tier"]] = tiers.get(t["quality"]["tier"], 0) + 1

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "protocol_pdf": str(PROTO),
        "summary_version": CA.SUMMARY_VERSION,
        "fast_build": fast,
        "counts": {
            "tables": len(tables),
            "tier": tiers,
            "figures": len(fig_rows),
        },
        "vision_repair": repair_stats,
        "schedule_of_assessments": {
            "title": getattr(soa, "title", None) if soa else "",
            "summary_full": soa_summary,
            "quality": CA.summary_quality_tier(
                soa_summary, table_md=(soa.markdown or "") if soa else ""),
            "has_pipe_grid": bool(soa and "|" in (soa.markdown or "")),
            "footnote_text": CA._soa_footnote_text((soa.markdown or "") if soa else ""),
        },
        "tables": tables,
        "figures": fig_rows,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# CSR table / SoA / figure summaries (capture)",
        "",
        f"- Generated: `{payload['generated_at']}`",
        f"- SUMMARY_VERSION: **{CA.SUMMARY_VERSION}**",
        f"- Fast build: **{fast}**",
        f"- Tables: **{len(tables)}** — strong {tiers['strong']}, good {tiers['good']}, "
        f"thin {tiers['thin']}, missing {tiers['missing']}",
        "",
        "## Schedule of Assessments (§9.5.1 / inline §9.1.1)",
        "",
        f"**Quality:** {payload['schedule_of_assessments']['quality']}",
        "",
        soa_summary or "_(none)_",
        "",
    ]
    fn = payload["schedule_of_assessments"].get("footnote_text") or ""
    if fn:
        lines += ["### SoA footnotes (from markdown)", "", fn[:4000], ""]

    for t in tables:
        lines += [
            "---",
            "",
            f"## {t['name']}",
            "",
            f"- Key: `{t['key']}`  |  Tier: **{t['quality']['tier']}**  |  "
            f"Words: {t['quality']['words']}  |  "
            f"Numbers: {t['quality']['has_number']}  |  "
            f"Stat terms: {t['quality']['has_stat_term']}",
            "",
            t["summary_full"] or "_(empty)_",
            "",
        ]
        if t.get("footnote"):
            lines += ["**Footnote:**", "", t["footnote"][:2000], ""]

    if fig_rows:
        lines += ["---", "", "# Figures", ""]
        for f in fig_rows:
            lines += [
                f"## CSR Figure {f.get('csr_number') or f['index']}: {f['caption'][:100]}",
                "",
                f"- Tier: **{f['quality']['tier']}**  |  Words: {f['quality']['words']}"
                + (f"  |  Source fig: {f['orig_number']}" if f.get("orig_number") else ""),
                "",
                f["explanation_full"] or "_(no explanation)_",
                "",
            ]
            if f.get("footnote"):
                lines += ["**Figure footnotes:**", "", f["footnote"][:2500], ""]

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    _profile(f"write artifacts (total)", t_step)
    print(json.dumps(payload["counts"], indent=2))
    print("wrote", OUT_JSON)
    print("wrote", OUT_MD)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())