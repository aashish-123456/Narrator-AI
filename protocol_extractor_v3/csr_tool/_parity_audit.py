"""Pipeline parity vs reference CSR — sections, TLF, figures (no Word COM unless fill works)."""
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
import csr_figures as CF
import csr_builder
import csr_section11 as S11
import csr_export

PDF = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf")
REF = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744_1.pdf")

OUT = ROOT / "csr_tool" / "_parity_audit_out.txt"
lines = []
def w(s=""):
    lines.append(s); print(s)

w("=" * 72)
w(f"REF CSR exists: {REF.is_file()}  pages={__import__('fitz').open(REF).page_count if REF.is_file() else '?'}")
w(f"route={os.getenv('CSR_LLM_ROUTE_STATUS')} model={os.getenv('OLLAMA_MODEL')}")
w("")

w("--- EXTRACTION ---")
result = extract_pdf(PDF.read_bytes(), PDF.name, None)
w(f"pages={len(getattr(result,'pages',[]) or [])}")

w("--- TITLE PAGE (structured, no LLM) ---")
page = csr_builder.build_csr_title_page(result, use_llm=False)
proto = getattr(page.get("protocol"), "value", "") or ""
w(f"protocol={proto!r}")

w("--- TLF ---")
items = CA.tlf_items(result)
missing = CA.missing_supplementary_table_labels(result, items)
if missing:
    items += CA.extract_sn_tables(result, labels=missing)
items, dropped = CA.dedupe_tlf_items(items)
items = CA.enrich_table_captions_and_footnotes(items, result)
s_tables = sorted({f"S{m.group(1)}" for it in items for m in [__import__('re').search(r'\bTable\s+S(\d+)\b', it.name or "", __import__('re').I)] if m})
w(f"tables={len(items)} dropped={len(dropped)} missing_labels={missing}")
w(f"supplementary S1-S11 present: {sorted(s_tables)}")
w(f"footnotes: {sum(1 for it in items if (it.footnote or '').strip())}/{len(items)}")

w("--- FIGURES ---")
figs = CF.collect_figures(protocol_result=result)
w(f"figures={len(figs)} numbers={[f.number for f in figs]}")

w("--- §11 ROUTING ---")
route = S11.efficacy_tlf_routing(items)
for sub in ("11.2", "11.3", "11.4", "11.5", "11.5.2.1"):
    w(f"  {sub}: {len(route.get(sub, []))} tables")
audit11 = S11.audit_section11_placement(items, figs)
w(f"§11 audit: {audit11.get('efficacy_tables_validated', '?')} efficacy tables validated")

w("--- §9.8.1 ---")
try:
    s981 = csr_builder.extract_sec981_protocol_text(result, title_page=page)
    w(f"§9.8.1 chars={len(s981)} has Amendment={'Amendment' in s981} has 16.1.1={'16.1.1' in s981}")
except Exception as e:
    w(f"§9.8.1 error: {type(e).__name__}: {e}")

w("--- FILL_TEMPLATE (Word) ---")
pkg = [{"kind": "protocol", "result": result, "name": PDF.name}]
tpl = csr_export.DEFAULT_TEMPLATE
w(f"template exists: {Path(tpl).is_file()}")
placed, missing_pl = [], []
if Path(tpl).is_file():
    import tempfile
    try:
        import pythoncom  # noqa: F401
        outdir = tempfile.mkdtemp(prefix="parity_csr_")
        res = csr_export.fill_template(tpl, page, items, "Deucrictibant_CSR", outdir,
                                       figures=figs, package_docs=pkg, export_pdf=False)
        placed = res.get("placed") or []
        missing_pl = res.get("missing") or []
        w(f"docx={res.get('docx')}")
        if res.get("docx") and Path(res["docx"]).is_file():
            w(f"docx_bytes={Path(res['docx']).stat().st_size}")
    except Exception as e:
        w(f"fill_template FAILED: {type(e).__name__}: {e}")
else:
    w("skip fill — template path missing")

w("")
w(f"PLACED ({len(placed)})")
for p in placed[:80]:
    w(f"  + {p}")
if len(placed) > 80:
    w(f"  ... +{len(placed)-80} more")
w(f"MISSING ({len(missing_pl)})")
for m in missing_pl[:40]:
    w(f"  - {m}")

w("")
w("REFERENCE CHECKLIST (prior 152-page CSR):")
w("  sections 1–16, ~17 TLF tables, 5 figures, S1–S11, Tables 2–7, §9.8.1 amendments")
w("=" * 72)
OUT.write_text("\n".join(lines), encoding="utf-8")