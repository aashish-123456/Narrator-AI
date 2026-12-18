"""Quick export sanity: TLF grids in §11.5.1 / §14 (no new LLM calls if summaries set)."""
from __future__ import annotations

import re
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from csr_tool.csr_build_package import extract_package
import csr_builder
import csr_export as ce
from csr_exc import swallow

ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
OUT = ROOT / "csr_tool" / "Deucrictibant_openrouter_e2e.docx"


def main() -> int:
    pkg, page, items, figs, synopsis, objectives, soa, _ = extract_package(
        ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf",
        tlf_path=ATT / "Tables_and_figures.pdf",
    )
    sec981 = ""
    try:
        sec981 = csr_builder.extract_sec981_protocol_text(pkg[0]["result"], title_page=page) or ""
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/_fill_only_sanity")
    outdir = tempfile.mkdtemp(prefix="sanity_")
    res = ce.fill_template(
        ce.DEFAULT_TEMPLATE, page, items, "Deucrictibant_openrouter_e2e", outdir,
        synopsis=synopsis, objectives=objectives, soa=soa, sec981=sec981 or None,
        figures=figs, package_docs=pkg, export_pdf=False,
    )
    docx = Path(res["docx"])
    placed = res.get("placed") or []
    print("PLACED sample:")
    for p in placed:
        if re.search(r"11\.5|14 Tables|12\.2\.2|routed table", str(p), re.I):
            print(" ", p)
    with zipfile.ZipFile(docx) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    text = "".join((t.text or "") for t in root.iter(f"{ns}t"))
    n_tbl = len(list(root.iter(f"{ns}tbl")))
    print(f"DOCX tables={n_tbl} Table_S_hits={len(re.findall(r'(?i)table\\s+s\\d+', text))} bytes={docx.stat().st_size}")
    import shutil

    shutil.copy2(docx, OUT)
    print(f"Wrote {OUT}")
    return 0 if n_tbl > 20 and re.search(r"(?i)table\\s+s1", text) else 2


if __name__ == "__main__":
    raise SystemExit(main())