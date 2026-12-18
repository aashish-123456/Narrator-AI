"""Quick figure DPI + explanation + SoA grid check."""
from __future__ import annotations

import json
import os
import sys
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")
os.environ.setdefault("CSR_FIGURE_DPI", "256")

import csr_assembly as CA
import csr_figures as CF
import pip_bridge
import study_package_gate as spg
from PIL import Image

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
OUT = ROOT.parent / "phase38_1" / "FIGURE_SOA_CHECK.json"

r = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
tv = spg.embedded_tlf_view(r, getattr(r, "document_id", "DOC"))
figs = CF.collect_figures(protocol_result=r, tlf_results=[tv] if tv else None)
CF.attach_protocol_context_for_figures(
    figs, r, objectives_md=getattr(CA.objectives_content(r), "markdown", "")
)
for f in figs:
    CF.explain_figure(f, "14")
    if not CF.figure_explanation_text(f).strip():
        CF.explain_figure(f, "14", repair_vision=True)

fig_out = []
for f in figs:
    png = getattr(f, "png", None) or b""
    w = h = 0
    if png:
        im = Image.open(BytesIO(png))
        w, h = im.size
    expl = CF.figure_explanation_text(f)
    fig_out.append(
        {
            "number": getattr(f, "number", ""),
            "title": (getattr(f, "title", "") or "")[:120],
            "pixels": [w, h],
            "dpi_env": os.environ.get("CSR_FIGURE_DPI"),
            "explanation_words": len(expl.split()),
            "explanation": expl,
            "vision_read": bool(getattr(f, "vision_read", False)),
        }
    )

soa = CA.schedule_of_assessments(r)
CA.merge_soa_invest_plan_footnotes(soa, r)
soa_summary = CA.populate_soa_summary(soa, protocol_result=r)
rows = [ln for ln in (soa.markdown or "").splitlines() if ln.strip().startswith("|")]

payload = {
    "figure_dpi": CF._figure_render_dpi(),
    "figures": fig_out,
    "soa": {
        "summary_words": len((soa_summary or "").split()),
        "pipe_rows": len(rows),
        "faithful": CA._soa_markdown_faithful(soa.markdown or ""),
        "summary_opener": (soa_summary or "")[:200],
    },
    "all_figures_have_summary": all(x["explanation_words"] >= 15 for x in fig_out),
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
print(json.dumps({k: payload[k] for k in payload if k != "figures"}, indent=2))
for x in fig_out:
    print(f"Fig {x['number']}: {x['pixels']} px, {x['explanation_words']} words")
print("wrote", OUT)