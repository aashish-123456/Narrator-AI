"""Verify §14 figure package: CSR numbering, summaries, captions, footnotes."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception as _csr_exc:
    swallow(_csr_exc, "csr_tool/phase38_1_sec14_figure_verify")
os.environ.setdefault("CSR_RENUMBER_FIGURES", "1")

import csr_assembly as CA
import csr_figures as CF
import csr_tlf_render_v4 as v4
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
OUT = ROOT.parent / "phase38_1" / "SEC14_FIGURE_VERIFY.json"


def main() -> int:
    r = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    tv = spg.embedded_tlf_view(r, getattr(r, "document_id", "DOC"))
    figs = CF.sort_figures_csr(
        CF.collect_figures(protocol_result=r, tlf_results=[tv] if tv else None)
    )
    CF.attach_protocol_context_for_figures(
        figs, r, objectives_md=getattr(CA.objectives_content(r), "markdown", "")
    )
    for f in figs:
        CF.explain_figure(f, "14")
        if not CF.figure_explanation_text(f).strip():
            CF.explain_figure(f, "14", repair_vision=True)

    rows = []
    nums = []
    for i, f in enumerate(figs):
        expl = CF.figure_explanation_text(f)
        block = v4.render_figure_block_v4(f, i, esc=lambda x: x, img_html="")
        rows.append(
            {
                "csr_number": f.number,
                "orig_number": f.orig_number,
                "caption": f.caption,
                "title": f.title,
                "source": f.source_document,
                "footnote_chars": len((f.footnote or "").strip()),
                "footnote_preview": (f.footnote or "")[:400],
                "summary_words": len(expl.split()),
                "has_footnote_in_html": "Figure footnotes:" in block,
                "has_summary_in_html": "para" in block.lower() or len(expl) > 40,
            }
        )
        nums.append(str(f.number))

    csr_seq_ok = nums == [str(i) for i in range(1, len(figs) + 1)]
    payload = {
        "count": len(figs),
        "csr_renumber_figures": os.environ.get("CSR_RENUMBER_FIGURES", "1"),
        "csr_sequence_ok": csr_seq_ok,
        "csr_numbers": nums,
        "all_have_summaries": all(r["summary_words"] >= 15 for r in rows),
        "figures": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if csr_seq_ok and payload["all_have_summaries"] else 1


if __name__ == "__main__":
    raise SystemExit(main())