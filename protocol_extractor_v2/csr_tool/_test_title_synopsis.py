"""Test §1 title page + §2 synopsis LLM population."""
import os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

OUT = ROOT / "csr_tool" / "_test_title_synopsis_out.txt"
log = open(OUT, "w", encoding="utf-8")

def w(s=""):
    print(s); print(s, file=log); log.flush()

PDF = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf")

w("TITLE + SYNOPSIS LLM TEST")
w(f"route={os.getenv('CSR_LLM_ROUTE_STATUS')} model={os.getenv('OLLAMA_MODEL')} text={os.getenv('CSR_TEXT_MODEL')}")
w(f"CSR_SYNOPSIS_VERBATIM={os.getenv('CSR_SYNOPSIS_VERBATIM', '(default)')}")

import pip_bridge
from pip_bridge import extract_pdf, population_llm_status
import csr_builder
import csr_synopsis

ok, detail = population_llm_status()
w(f"population_llm_status: ok={ok} detail={detail}")
if not ok:
    w("ABORT — LLM not ready")
    log.close()
    raise SystemExit(1)

w("\n--- extract (cache) ---")
result = extract_pdf(PDF.read_bytes(), PDF.name, None)
w(f"pages={len(result.pages)} doc={getattr(result,'document_id','?')}")

w("\n--- §1 build_csr_title_page (use_llm=True) ---")
page = csr_builder.build_csr_title_page(result, use_llm=True)
w(f"llm_used={getattr(page, 'llm_used', False)} error={getattr(page, 'error', '')!r}")
w(f"front_matter_chars={getattr(page, 'front_matter_chars', 0)}")

fields = [
    "protocol", "title", "sponsor", "phase", "product", "indication",
    "study_design", "nct",
]
for k in fields:
    try:
        v = page.get(k)
        val = (getattr(v, "value", "") or "").strip()
        src = getattr(v, "source", "")
        w(f"  {k}: {val[:120]!r}  [{src}]" if val else f"  {k}: (empty) [{src}]")
    except Exception as e:
        w(f"  {k}: ERR {e}")

w("\n--- §2 build_csr_synopsis (use_llm=True) ---")
syn = csr_synopsis.build_csr_synopsis(result, title_page=page, sap_result=result, use_llm=True)
filled = getattr(syn, "filled_count", 0)
w(f"synopsis filled_count={filled} verbatim_mode={os.getenv('CSR_SYNOPSIS_VERBATIM', '0')}")

syn_keys = [
    "title", "sponsor", "active_ingredient", "phase", "methodology",
    "n_planned", "objective_primary", "objective_secondary",
    "test_product", "statistical_methods",
]
for k in syn_keys:
    try:
        v = syn.get(k)
        val = (v.value or "").strip()
        note = (v.note or "")[:60]
        w(f"  {k}: {val[:150]!r}" if val else f"  {k}: (empty)")
        if note and val:
            w(f"       note: {note}")
    except Exception as e:
        w(f"  {k}: ERR {e}")

w("\n--- PASS CRITERIA ---")
proto = (page.get("protocol").value or "").strip()
title = (page.get("title").value or "").strip()
w(f"title_page_llm={getattr(page, 'llm_used', False)}")
w(f"protocol_ok={'PHA022121' in proto or 'C306' in proto}")
w(f"title_ok={len(title) > 40 and 'deucrictibant' in title.lower()}")
w(f"synopsis_ok={filled >= 8}")
w("DONE")
log.close()