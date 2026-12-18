"""Quick check: SoA-fragment drop, NVIDIA repair vision, figure retry path."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_assembly as CA
import csr_figures as CF
import csr_table_intelligence as tic
import pip_bridge
import study_package_gate as spg

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
OUT = ROOT.parent / "phase38_1" / "REPAIR_VERIFY.json"


def _collect(protocol_result):
    tv = spg.embedded_tlf_view(protocol_result, getattr(protocol_result, "document_id", "DOC"))
    sources = [("protocol", protocol_result)]
    if tv:
        sources.append(("tlf", tv))
    items, dropped = CA.collect_tlf_items(sources)
    return items, dropped, tv


def main() -> int:
    if not PROTO.is_file():
        print("Missing protocol", PROTO, file=sys.stderr)
        return 2

    report: dict = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "protocol": str(PROTO),
        "vision_repair_provider": os.environ.get("CSR_VISION_REPAIR_PROVIDER", "nvidia"),
        "vision_repair_model": os.environ.get("CSR_VISION_REPAIR_MODEL")
        or os.environ.get("NVIDIA_MODEL", ""),
        "dedicated_repair_vision": pip_bridge.use_dedicated_repair_vision(),
        "nvidia_key_present": bool(os.environ.get("NVIDIA_API_KEY", "").strip()),
        "csr_llm_provider": os.environ.get("CSR_LLM_PROVIDER", ""),
    }

    t0 = time.time()
    r = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    report["extract_s"] = round(time.time() - t0, 1)

    os.environ.setdefault("CSR_VISION_RECOVER_TABLES", "1")
    _saved = os.environ.get("CSR_VISION_RECOVER_TABLES")
    os.environ["CSR_VISION_RECOVER_TABLES"] = "0"
    items_pre, dropped, tv = _collect(r)
    keys_pre = [getattr(it, "key", "") for it in items_pre]
    incomplete_pre = sum(1 for it in items_pre if CA.table_needs_vision_recovery(it))
    report["tables_before_repair"] = len(items_pre)
    report["tlf_69_keys_before"] = [k for k in keys_pre if "tlf_69" in k or "tlf_151" in k]
    report["incomplete_candidates_pre"] = incomplete_pre
    os.environ["CSR_VISION_RECOVER_TABLES"] = _saved or "1"

    t1 = time.time()
    items, stats = CA.repair_incomplete_tlf_extractions(r, list(items_pre))
    items, _ = CA.dedupe_tlf_items(items)
    report["repair_s"] = round(time.time() - t1, 1)
    report["repair_stats"] = stats

    keys = [getattr(it, "key", "") for it in items]
    report["tables_after_repair"] = len(items)
    report["tlf_69_keys_after"] = [k for k in keys if "tlf_69" in k or "tlf_151" in k]
    report["soa_fragments_gone"] = not report["tlf_69_keys_after"]

    bad_summ = []
    for it in items:
        md = getattr(it, "markdown", "") or ""
        if CA._grid_is_degenerate(md):
            bad_summ.append({"key": it.key, "issue": "degenerate_grid"})
        elif CA.table_needs_vision_recovery(it):
            bad_summ.append({"key": it.key, "issue": "still_needs_vision"})
    report["remaining_bad_grids"] = bad_summ

    prottbl = next((it for it in items if getattr(it, "key", "") == "prottbl_6"), None)
    if prottbl:
        report["prottbl_6"] = {
            "degenerate": CA._grid_is_degenerate(prottbl.markdown or ""),
            "rows": len([ln for ln in (prottbl.markdown or "").splitlines() if ln.strip().startswith("|")]),
            "preview": (prottbl.markdown or "")[:400],
        }

    # One figure: first pass default gateway, second pass repair (NVIDIA)
    figs = CF.collect_figures(protocol_result=r, tlf_results=[tv] if tv else None)
    CF.attach_protocol_context_for_figures(figs, r, objectives_md=getattr(CA.objectives_content(r), "markdown", ""))
    fig_report = []
    if figs:
        f0 = figs[0]
        t2 = time.time()
        try:
            CF.explain_figure(f0, "14", use_vision=bool(getattr(f0, "png", None)))
            p1 = (getattr(f0, "para1", "") or "").strip()
            if not p1:
                CF.explain_figure(f0, "14", use_vision=bool(getattr(f0, "png", None)), repair_vision=True)
            expl = CF.figure_explanation_text(f0)
            fig_report.append(
                {
                    "caption": getattr(f0, "title", ""),
                    "words": len(expl.split()),
                    "ok": len(expl.split()) >= 20,
                    "vision_read": getattr(f0, "vision_read", False),
                    "seconds": round(time.time() - t2, 1),
                }
            )
        except Exception as e:
            fig_report.append({"error": str(e), "seconds": round(time.time() - t2, 1)})
    report["figure_sample"] = fig_report

    report["pass"] = report["soa_fragments_gone"] and len(bad_summ) == 0
    report["figures_ok"] = not fig_report or bool(fig_report[0].get("ok"))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("written", OUT)
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())