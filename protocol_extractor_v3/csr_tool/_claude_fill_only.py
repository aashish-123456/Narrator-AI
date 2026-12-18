"""Resume: rebuild page/items/figs from cached extract + Word-fill via root venv (has pythoncom).
Uses Claude when credits allow; falls back to structured/non-LLM so the CSR still exports.
"""
import os, sys, time, tempfile, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

for ln in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    ln = ln.strip()
    if ln and not ln.startswith("#") and "=" in ln:
        k, v = ln.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")
if not os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("anthropic_api_key"):
    os.environ["ANTHROPIC_API_KEY"] = os.environ["anthropic_api_key"]

os.environ["CSR_LLM_PROVIDER"] = "anthropic"
os.environ["LLM_PROVIDER"] = "anthropic"
os.environ["ANTHROPIC_MODEL"] = "claude-opus-5-5"
os.environ.pop("CSR_LLM_ROUTING", None)
os.environ["CSR_TEXT_MODEL"] = ""
os.environ["OLLAMA_VISION_MODEL"] = ""
os.environ["CSR_TLF_FALLBACK_MODEL"] = ""
os.environ.pop("OLLAMA_API_KEY", None)
os.environ["CSR_CLAUDE_REVIEW"] = "0"
os.environ["CSR_ALLOW_MIXED_PACKAGE"] = "1"
os.environ["CSR_ALLOW_FOREIGN_POPULATION"] = "1"
os.environ["CSR_TABLE_WORKERS"] = "2"
os.environ["CSR_FIGURE_WORKERS"] = "2"

OUT = ROOT / "csr_tool" / "_claude_fill_out.txt"
log = open(OUT, "w", encoding="utf-8")
def w(*a):
    print(*a); print(*a, file=log); log.flush()
T0 = time.time()
def ph(msg):
    w(f"[{time.time()-T0:7.0f}s] {msg}")

PDF = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf")

w("CLAUDE FILL-ONLY (root venv + pythoncom)")
w("=" * 72)
import pythoncom  # noqa: F401
ph("pythoncom: OK")

import pip_bridge
from pip_bridge import extract_pdf
import csr_assembly as CA
import csr_figures as CF
import csr_builder
import csr_export

ph(f"route={os.environ.get('CSR_LLM_ROUTE_STATUS')}")

ph("extract_pdf (cached)…")
result = extract_pdf(PDF.read_bytes(), PDF.name, lambda m, f: None)
ph(f"  pages={len(getattr(result,'pages',[]) or [])}")

# Anthropic credits are depleted — skip LLM title/section drafting; structured fields only.
ph("build_csr_title_page (use_llm=False — Anthropic credits depleted)…")
page = csr_builder.build_csr_title_page(result, use_llm=False)
ph(f"  protocol={getattr(page.get('protocol'),'value','?')!r} (structured)")

ph("tables…")
items = CA.tlf_items(result)
try:
    missing = list(dict.fromkeys(CA.missing_supplementary_table_labels(result, items) or []))
    if missing:
        ph(f"  vision recover {missing}")
        items += CA.extract_sn_tables(result, labels=missing)
except Exception as e:
    ph(f"  recover skip: {type(e).__name__}: {e}")
items, dropped = CA.dedupe_tlf_items(items)
items = CA.enrich_table_captions_and_footnotes(items, result)
ph(f"  tables={len(items)} dropped={len(dropped)}")

# Skip summarize_table / explain_figure LLM calls — credits depleted; place tables+images as-is.
n_foot = sum(1 for it in items if (getattr(it, "footnote", "") or "").strip())
ph(f"  footnotes={n_foot}/{len(items)} (summaries skipped — no Anthropic credits)")

ph("figures (collect only, no LLM explain)…")
figs = CF.collect_figures(protocol_result=result)
ph(f"  figures={len(figs)} {[f.number for f in figs]}")

outdir = tempfile.mkdtemp(prefix="claude_opus_csr_")
pkg_docs = [{"kind": "protocol", "result": result, "name": PDF.name}]
ph(f"fill_template → {outdir}")
res = csr_export.fill_template(
    csr_export.DEFAULT_TEMPLATE, page, items, "Deucrictibant_CSR", outdir,
    figures=figs, package_docs=pkg_docs, export_pdf=False,
)
ph(f"DONE docx={res.get('docx')}")
placed = res.get("placed", []) or []
missing_pl = res.get("missing", []) or []
w(f"\n=== PLACED ({len(placed)}) ===")
for p in placed:
    w("  + " + str(p))
w(f"\n=== MISSING ({len(missing_pl)}) ===")
for m in missing_pl:
    w("  - " + str(m))
if res.get("docx") and Path(res["docx"]).is_file():
    dest = ROOT / "csr_tool" / Path(res["docx"]).name
    shutil.copy2(res["docx"], dest)
    w(f"\nDOCX bytes={Path(res['docx']).stat().st_size}")
    w(f"COPIED → {dest}")
w(f"\nTOTAL {time.time()-T0:.0f}s")
log.close()
