"""Fast §2-only Word smoke: verify dual synopsis tables render (SYN-003/004/012) without full TLF build."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
OUT = REPO / "phase38_1"
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc")
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

os.environ["CSR_SYNOPSIS_VERBATIM_TABLE"] = "1"
os.environ["CSR_EARLY_TLF_PLACEMENT"] = "0"
os.environ["CSR_SKIP_TABLE_SUMMARY"] = "1"
os.environ["CSR_FAST_BUILD"] = "1"

import csr_builder
import csr_export as ce
import csr_synopsis
import pip_bridge


def main() -> int:
    import subprocess as _sp

    if _sp.run(["tasklist", "/FI", "IMAGENAME eq WINWORD.EXE"], capture_output=True, text=True).stdout.count(
        "WINWORD.EXE"
    ) > 0:
        print("WINWORD already running — abort (do not run alongside full CSR export).")
        return 4
    OUT.mkdir(parents=True, exist_ok=True)
    if not PROTO.is_file() or not TEMPLATE.is_file():
        print("missing inputs")
        return 2
    proto = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    page = csr_builder.build_csr_title_page(proto, use_llm=False)
    synopsis = csr_synopsis.build_csr_synopsis(proto, title_page=page, use_llm=False)
    pkg = [{"kind": "protocol", "name": PROTO.name, "result": proto}]
    work = tempfile.mkdtemp(prefix="syn_smoke_")
    tpl = Path(work) / "_tpl.doc"
    shutil.copy2(TEMPLATE, tpl)
    out_docx = OUT / "SYNOPSIS_DUAL_TABLE_SMOKE.docx"
    res = ce.fill_template(
        str(tpl),
        page,
        [],
        "SYNOPSIS_SMOKE",
        work,
        synopsis=synopsis,
        package_docs=pkg,
        export_pdf=False,
    )
    docx = Path(res.get("docx") or "")
    if not docx.is_file():
        print("fail", res)
        return 3
    shutil.copy2(docx, out_docx)
    print("wrote", out_docx)
    import subprocess

    subprocess.run(
        [sys.executable, str(ROOT / "csr_tool" / "phase38_1_verify_synopsis_docx.py"), str(out_docx)],
        check=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())