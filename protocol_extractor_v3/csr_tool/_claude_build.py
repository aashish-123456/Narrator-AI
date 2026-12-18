"""Full CSR assembly via Claude Opus — mirrors Composer fill_template path.
Forces Anthropic for ALL work (including table/figure vision). Disables every
Ollama vision/text redirect that .env would otherwise inject.
Logs to _claude_build_out.txt. Disposable runner.
"""
import os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

# --- load .env first, then OVERRIDE so Claude Opus wins over hybrid/local Ollama ---
for ln in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    ln = ln.strip()
    if ln and not ln.startswith("#") and "=" in ln:
        k, v = ln.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")

if not os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("anthropic_api_key"):
    os.environ["ANTHROPIC_API_KEY"] = os.environ["anthropic_api_key"]

# Pure Claude Opus — no Ollama anywhere in this run
os.environ["CSR_LLM_PROVIDER"] = "anthropic"
os.environ["LLM_PROVIDER"] = "anthropic"
os.environ["ANTHROPIC_MODEL"] = "claude-opus-5-5"
os.environ.pop("CSR_LLM_ROUTING", None)          # .env has local — would force localhost Ollama
os.environ["CSR_TEXT_MODEL"] = ""                # no text-model Ollama divert
os.environ["OLLAMA_VISION_MODEL"] = ""           # CRITICAL: else _route_target sends images to gemma4:31b
os.environ["CSR_TLF_FALLBACK_MODEL"] = ""        # disable gemma3:12b Ollama crop fallback
os.environ.pop("OLLAMA_API_KEY", None)           # no cloud/local Ollama re-route
os.environ["CSR_CLAUDE_REVIEW"] = "0"
os.environ["CSR_ALLOW_MIXED_PACKAGE"] = "1"
os.environ["CSR_ALLOW_FOREIGN_POPULATION"] = "1"
os.environ["CSR_TABLE_WORKERS"] = "3"
os.environ["CSR_FIGURE_WORKERS"] = "3"

OUT = ROOT / "csr_tool" / "_claude_build_out.txt"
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

REF = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf")

w("CLAUDE OPUS FULL-ASSEMBLY BUILD  (provider=anthropic model=claude-opus-5-5)")
w("Ollama vision/fallback DISABLED — all table/figure vision via Claude Opus")
w("=" * 72)

import pip_bridge
from pip_bridge import extract_pdf
import csr_assembly as CA
import csr_figures as CF
import csr_builder
import csr_export
import tempfile

ph(f"ANTHROPIC key present: {bool(os.environ.get('ANTHROPIC_API_KEY'))}; "
   f"route={os.environ.get('CSR_LLM_ROUTE_STATUS','?')}; "
   f"OLLAMA_VISION_MODEL={os.environ.get('OLLAMA_VISION_MODEL')!r}; "
   f"CSR_TLF_FALLBACK_MODEL={os.environ.get('CSR_TLF_FALLBACK_MODEL')!r}")

# ---- 1. EXTRACTION ----
ph("extract_pdf: starting…")
def _p(msg, frac):
    ph(f"  extract {frac:.2f}: {msg}")
result = extract_pdf(PDF.read_bytes(), PDF.name, _p)
ph(f"extract_pdf: DONE pages={len(getattr(result,'pages',[]) or [])} doc_id={getattr(result,'document_id','?')}")

# ---- 1b. CSR TITLE-PAGE FIELDS ----
ph("build_csr_title_page (Claude Opus)…")
page = csr_builder.build_csr_title_page(result, use_llm=True)
try:
    _pn = page.get("protocol")
    ph(f"  title-page protocol field: {getattr(_pn,'value','?')!r}")
except Exception as e:
    ph(f"  title-page build note: {type(e).__name__}: {e}")

# ---- 2. TLF TABLES ----
ph("tlf_items: layout tables…")
items = CA.tlf_items(result)
ph(f"  layout tables: {len(items)}")
try:
    missing = CA.missing_supplementary_table_labels(result, items)
    # dedupe labels (prior run had ['S1','S6','S1','S6'])
    if missing:
        missing = list(dict.fromkeys(missing))
        ph(f"  recovering {len(missing)} missed captioned table(s) via Claude Opus vision: {missing}")
        items += CA.extract_sn_tables(result, labels=missing)
    elif not items:
        ph("  no layout tables — full vision extract_sn_tables via Claude Opus…")
        items += CA.extract_sn_tables(result)
except Exception as e:
    ph(f"  recovery error: {type(e).__name__}: {e}")
items, dropped = CA.dedupe_tlf_items(items)
items = CA.enrich_table_captions_and_footnotes(items, result)
ph(f"  tables after dedupe+enrich: {len(items)} (dropped {len(dropped)})")

try:
    glossary = CA.abbreviation_glossary([result])
except Exception:
    glossary = ""
n_foot = 0
for i, it in enumerate(items, 1):
    try:
        it.summary = CA.summarize_table(it.name, it.markdown, glossary=glossary)
    except Exception:
        it.summary = ""
    if (getattr(it, "footnote", "") or "").strip():
        n_foot += 1
    if i % 5 == 0 or i == len(items):
        ph(f"  summaries {i}/{len(items)}")
ph(f"  table summaries done; tables WITH footnote: {n_foot}/{len(items)}")

# ---- 3. FIGURES ----
ph("figures: collect + explain via Claude Opus…")
figs = CF.collect_figures(protocol_result=result)
for i, f in enumerate(figs, 1):
    try:
        CF.explain_figure(f, "14")
        ph(f"  figure {i}/{len(figs)}: {f.number}")
    except Exception as e:
        ph(f"  figure {i}/{len(figs)}: {f.number} FAILED {type(e).__name__}: {e}")
ph(f"  figures: {len(figs)} ({[f.number for f in figs]})")

# ---- 4. FILL TEMPLATE ----
outdir = tempfile.mkdtemp(prefix="claude_opus_csr_")
pkg_docs = [{"kind": "protocol", "result": result, "name": PDF.name}]
ph(f"fill_template: rendering CSR into Word template → {outdir}")
try:
    res = csr_export.fill_template(
        csr_export.DEFAULT_TEMPLATE, page, items, "Deucrictibant_CSR", outdir,
        figures=figs, package_docs=pkg_docs, export_pdf=False,
    )
    ph(f"fill_template: DONE docx={res.get('docx')}")
    placed = res.get("placed", []) or []
    missing_pl = res.get("missing", []) or []
    w("\n=== PLACED (%d) ===" % len(placed))
    for p in placed:
        w("  + " + str(p))
    w("\n=== MISSING (%d) ===" % len(missing_pl))
    for m in missing_pl:
        w("  - " + str(m))
    if res.get("docx") and Path(res["docx"]).is_file():
        w(f"\nDOCX bytes: {Path(res['docx']).stat().st_size}")
        # copy next to runner for easy find
        dest = ROOT / "csr_tool" / Path(res["docx"]).name
        try:
            import shutil
            shutil.copy2(res["docx"], dest)
            w(f"COPIED → {dest}")
        except Exception as e:
            w(f"copy note: {e}")
except Exception as e:
    import traceback
    ph(f"fill_template FAILED: {type(e).__name__}: {e}")
    w(traceback.format_exc())

w(f"\nReference CSR (target parity): {REF.name} exists={REF.is_file()}")
w(f"TOTAL {time.time()-T0:.0f}s — DONE")
log.close()
