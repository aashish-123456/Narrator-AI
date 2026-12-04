"""Fast structural CSR build (no section LLM) — placement vs reference."""
import os, re, sys, tempfile, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

OUT = ROOT / "csr_tool" / "_verify_csr_fast_out.txt"
log = open(OUT, "w", encoding="utf-8")
def w(s=""):
    print(s); print(s, file=log); log.flush()

import pythoncom
import fitz
import pip_bridge
from pip_bridge import extract_pdf
import csr_assembly as CA, csr_figures as CF, csr_builder, csr_export

SRC = Path(r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf")
REF = Path(r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744_1.pdf")

w("FAST STRUCTURAL VERIFY (use_llm=False for title/sections)")
r = extract_pdf(SRC.read_bytes(), SRC.name, None)
page = csr_builder.build_csr_title_page(r, use_llm=False)
items = CA.tlf_items(r)
miss = CA.missing_supplementary_table_labels(r, items)
items, _ = CA.dedupe_tlf_items(items)
items = CA.enrich_table_captions_and_footnotes(items, r)
figs = CF.collect_figures(protocol_result=r)
w(f"tables={len(items)} missing_S={miss} figures={len(figs)} S1={any('Table S1' in (it.name or '') for it in items)} S6={any('Table S6' in (it.name or '') for it in items)}")

outdir = tempfile.mkdtemp()
res = csr_export.fill_template(
    csr_export.DEFAULT_TEMPLATE, page, items, "Deucrictibant_CSR_fast", outdir,
    figures=figs, package_docs=[{"kind": "protocol", "result": r, "name": SRC.name}], export_pdf=False,
)
placed, missing = res.get("placed") or [], res.get("missing") or []
w(f"PLACED={len(placed)} MISSING={len(missing)} docx={res.get('docx')}")
for p in placed: w(f"  + {p}")
for m in missing: w(f"  - {m}")

# Reference expects sections 1-16 + key nested
ref = fitz.open(REF); ref_p = ref.page_count; ref.close()
w(f"\nREFERENCE pages={ref_p} (152-page CSR)")
exp_nested = ["9.8.1", "11.2", "11.3", "11.5", "12.2", "12.5", "12.6", "14"]
for tag in exp_nested:
    hit = any(tag in str(p) for p in placed)
    w(f"  expect {tag}: {'OK' if hit else 'MISSING'}")
top = {str(i) for i in range(1, 17)}
found = set()
for p in placed:
    m = re.search(r"\b(\d{1,2})\b", str(p))
    if m and 1 <= int(m.group(1)) <= 16:
        found.add(m.group(1))
w(f"top sections in placed: {sorted(found, key=int)} gap: {sorted(top-found, key=int)}")
log.close()