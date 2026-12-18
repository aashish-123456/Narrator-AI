"""Full CSR build via OpenRouter (google/gemma-4-31b-it) — mirrors _claude_build.py.

Default protocol PDF is the combined Deucrictibant protocol+TLF upload used in Composer.
Output: csr_tool/Deucrictibant_CSR_openrouter.docx
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_LOG = ROOT / "csr_tool" / "openrouter_reference_build.log"
OUT_DOC = ROOT / "csr_tool" / "Deucrictibant_CSR_openrouter.docx"

ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
PROTO_DEFAULTS = [
    Path(os.environ["PROTO_PDF"]) if os.environ.get("PROTO_PDF") else None,
    ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf",
    Path(
        r"c:\Users\aashish\Downloads\Narrator AI Finetuning step by step"
        r"\Deucrictibant_protocol_CSR Run2- 03.11.2026.pdf"
    ),
]
REF = Path(os.environ.get(
    "REF_CSR_PDF",
    r"c:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf",
))

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
os.environ.setdefault("CSR_LLM_PROVIDER", "openrouter")
os.environ.setdefault("OPENROUTER_MODEL", "google/gemma-4-31b-it")
os.environ["CSR_CLAUDE_REVIEW"] = "0"

import pip_bridge  # noqa: E402
from pip_bridge import extract_pdf, provider_info  # noqa: E402
import csr_builder  # noqa: E402
import csr_export  # noqa: E402
from csr_tool.csr_build_package import extract_package  # noqa: E402
from csr_exc import swallow


def log(msg: str) -> None:
    print(msg, flush=True)
    with open(OUT_LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def _resolve_proto() -> Path:
    for p in PROTO_DEFAULTS:
        if p and p.is_file():
            return p
    raise FileNotFoundError("No protocol PDF found — set PROTO_PDF")


def main() -> int:
    OUT_LOG.write_text("", encoding="utf-8")
    proto_path = _resolve_proto()
    t0 = time.time()
    log(f"Provider: {provider_info()}")
    log(f"Protocol: {proto_path}")
    log(f"Reference CSR: {REF} (exists={REF.is_file()})")

    tlf_path = ATT / "Tables_and_figures.pdf"
    pkg, page, items, figs, synopsis, objectives, soa, dropped = extract_package(
        proto_path,
        tlf_path=tlf_path if tlf_path.is_file() else None,
        progress=lambda frac, msg: log(f"  build {frac:.0%}: {msg}"),
    )
    log(f"Tables collected: {len(items)} (dropped {len(dropped)})")
    log(f"Schedule of Assessments (SoA): {'yes' if soa and getattr(soa, 'markdown', '') else 'no'}")
    log(f"Figures: {len(figs)}")
    sec981 = ""
    try:
        sec981 = csr_builder.extract_sec981_protocol_text(
            pkg[0]["result"], title_page=page) or ""
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/run_openrouter_reference_csr")

    outdir = tempfile.mkdtemp(prefix="openrouter_csr_")
    res = csr_export.fill_template(
        csr_export.DEFAULT_TEMPLATE, page, items, "Deucrictibant_CSR", outdir,
        synopsis=synopsis, objectives=objectives, soa=soa, sec981=sec981 or None,
        figures=figs, package_docs=pkg, export_pdf=False,
    )
    placed = res.get("placed") or []
    log(f"Build {time.time() - t0:.0f}s — placed={len(placed)} missing={len(res.get('missing') or [])}")
    for p in placed:
        ps = str(p)
        if re.match(r"^(11\.|12\.|14)", ps) or "table" in ps.lower() or "figure" in ps.lower():
            log(f"  + {p}")
    if res.get("package_warning"):
        log(f"Package warning: {res['package_warning']}")

    docx = Path(res.get("docx") or "")
    if docx.is_file():
        shutil.copy2(docx, OUT_DOC)
        log(f"Wrote {OUT_DOC} ({OUT_DOC.stat().st_size} bytes)")
    return 0 if docx.is_file() else 2


if __name__ == "__main__":
    raise SystemExit(main())