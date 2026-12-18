"""Quick table inventory: layout vs captioned vs missing (no full LLM build)."""
import os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

import pip_bridge
from pip_bridge import extract_pdf
import csr_assembly as CA

PDF = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf")
if not PDF.is_file():
  PDF = next((p for p in Path(r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments").rglob("*Deucrictibant_6.pdf")), None)

OUT = ROOT / "csr_tool" / "_table_inventory_out.txt"
lines = []

def w(s):
    lines.append(s)
    print(s)

w(f"route={os.getenv('CSR_LLM_ROUTE_STATUS')} model={os.getenv('OLLAMA_MODEL')} vision={os.getenv('OLLAMA_VISION_MODEL')!r}")
w(f"pdf={PDF}")
if not PDF or not PDF.is_file():
    w("PDF not found"); OUT.write_text("\n".join(lines), encoding="utf-8"); raise SystemExit(1)

w("extract_pdf (may use cache)...")
result = extract_pdf(PDF.read_bytes(), PDF.name, None)
w(f"pages={len(getattr(result,'pages',[]) or [])}")

items = CA.tlf_items(result)
w(f"layout_tlf_items={len(items)}")
missing = list(dict.fromkeys(CA.missing_supplementary_table_labels(result, items) or []))
w(f"missing_captioned_S_tables={missing}")

ref = CA.missing_supplementary_table_labels.__doc__
# names sample
names = sorted({(getattr(it, "name", "") or getattr(it, "label", "") or "?")[:80] for it in items})
w(f"unique_table_names={len(names)}")
for n in names[:25]:
    w(f"  - {n}")
if len(names) > 25:
    w(f"  ... +{len(names)-25} more")

items2, dropped = CA.dedupe_tlf_items(list(items))
items2 = CA.enrich_table_captions_and_footnotes(items2, result)
n_fn = sum(1 for it in items2 if (getattr(it, "footnote", "") or "").strip())
w(f"after_dedupe={len(items2)} dropped={len(dropped)} with_footnote={n_fn}")

# Expected from reference CSR (~17 placed TLF + protocol tables)
w("")
w("REFERENCE (prior good build): ~41 tables after dedupe, 12+ footnotes, recover S1/S6 if missing")
w(f"GAP: captioned S-labels still missing without vision recover: {missing}")

OUT.write_text("\n".join(lines), encoding="utf-8")