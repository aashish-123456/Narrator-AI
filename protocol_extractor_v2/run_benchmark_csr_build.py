import os, sys, time, re, json, shutil
from pathlib import Path
from datetime import datetime

ROOT = Path(r"c:\Users\aashish\Downloads\AI-Tool-Stack\protocol_extractor_v2")
sys.path.insert(0, str(ROOT))

INPUT_PDF = Path(r"C:\Users\aashish\.gemini\antigravity\brain\1748423e-2b75-4e66-ad5d-bd641830f9ad\.user_uploaded\media_1793249290758_a4270f60.pdf")
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_03.12.2026.doc")
OUT_DIR = ROOT / "test_cad_out"
OUT_DIR.mkdir(parents=True, exist_ok=True)

print(f"[{datetime.now().strftime('%H:%M:%S')}] Starting CSR Build Process Benchmark...")
t0_total = time.perf_counter()

# Stage 1: Document Intake & PDF extraction
t0_stage1 = time.perf_counter()
print(f"[{datetime.now().strftime('%H:%M:%S')}] Stage 1: Extracting and parsing document package ({INPUT_PDF.name})...")
import pip_bridge
import study_package_gate as spg

pdf_bytes = INPUT_PDF.read_bytes()
proto_result = pip_bridge.extract_pdf(pdf_bytes, INPUT_PDF.name, force=False)
sap_result = proto_result if spg._embeds_sap(proto_result) else None
tlf_views = []
tv = spg.embedded_tlf_view(proto_result, getattr(proto_result, "document_id", "DOC"))
if tv is not None:
    tlf_views.append(tv)

pkg_docs = [{"kind": "protocol", "name": INPUT_PDF.name, "result": proto_result}]
if sap_result is not None:
    pkg_docs.append({"kind": "sap", "name": INPUT_PDF.name, "result": sap_result})
if tlf_views:
    pkg_docs.append({"kind": "tlf", "name": "embedded_tlf.pdf", "result": tlf_views[0]})

t1_stage1 = time.perf_counter()
time_stage1 = t1_stage1 - t0_stage1
print(f"[{datetime.now().strftime('%H:%M:%S')}] Stage 1 completed in {time_stage1:.2f}s")

# Stage 2: Content Assembly
t0_stage2 = time.perf_counter()
print(f"[{datetime.now().strftime('%H:%M:%S')}] Stage 2: Assembling structured CSR content (Sections 7, 8, 9, 11-14)...")
import csr_assembly
import csr_builder
import csr_figures
import csr_sections_56
import csr_synopsis
import csr_section_integrity as si

page = csr_builder.build_csr_title_page(proto_result, use_llm=False)
synopsis = csr_synopsis.build_csr_synopsis(proto_result, title_page=page, sap_result=sap_result, use_llm=False)
objectives = csr_assembly.objectives_content(proto_result)
soa = csr_assembly.schedule_of_assessments(proto_result)
sec5_subs = csr_sections_56.extract_section5_subs_with_title_page(proto_result, page, use_llm=False)
sec5_subs = si.repair_sec5_subs(sec5_subs)
personnel = csr_sections_56.extract_section6_personnel(page, proto_result)

tlf_items = []
for tv_item in tlf_views:
    got = csr_assembly.tlf_items(tv_item) or []
    if not got:
        got = csr_assembly.extract_sn_tables(tv_item) or []
    tlf_items.extend(got)
tlf_items, _ = csr_assembly.dedupe_tlf_items(tlf_items)

sap_951 = csr_assembly.sap_analysis_items(sap_result) if sap_result else []
figures = []
try:
    figures = csr_figures.collect_figures(proto_result, tlf_views, sap_result, getattr(page, "study_context", None))
except Exception as _csr_exc:
    swallow(_csr_exc, "run_benchmark_csr_build")

section95_model = None
try:
    import csr_section95_model
    section95_model = csr_section95_model.build_variable_model(
        getattr(page, "section95", {}), sap_result, tlf_items, figures,
        getattr(page, "study_context", None)
    )
except Exception as _csr_exc:
    swallow(_csr_exc, "run_benchmark_csr_build")

abbr_rows = csr_assembly.abbreviations_table([x for x in [proto_result, sap_result] + tlf_views if x is not None])

t1_stage2 = time.perf_counter()
time_stage2 = t1_stage2 - t0_stage2
print(f"[{datetime.now().strftime('%H:%M:%S')}] Stage 2 completed in {time_stage2:.2f}s")

# Stage 3: Word Document Rendering
t0_stage3 = time.perf_counter()
print(f"[{datetime.now().strftime('%H:%M:%S')}] Stage 3: Rendering CSR into Word template via Word COM...")
import csr_export
from csr_exc import swallow

tpl_work = OUT_DIR / "_template_working.doc"
if not tpl_work.is_file() or tpl_work.stat().st_size != TEMPLATE.stat().st_size:
    shutil.copy2(TEMPLATE, tpl_work)

export_res = csr_export.fill_template(
    str(tpl_work),
    page,
    tlf_items,
    "BENCHMARK_CSR",
    str(OUT_DIR),
    sap_951=sap_951,
    sap_doc=sap_result,
    abbr_rows=abbr_rows,
    synopsis=synopsis,
    objectives=objectives,
    soa=soa,
    sec5_subs=sec5_subs,
    personnel=personnel,
    figures=figures,
    section95_model=section95_model,
    package_docs=pkg_docs,
)

t1_stage3 = time.perf_counter()
time_stage3 = t1_stage3 - t0_stage3
print(f"[{datetime.now().strftime('%H:%M:%S')}] Stage 3 completed in {time_stage3:.2f}s")

t1_total = time.perf_counter()
total_time = t1_total - t0_total

print("=" * 60)
print(f"CSR BUILD COMPLETED SUCCESSFULLY")
print(f"  Stage 1 (Intake & Parsing):      {time_stage1:.2f}s ({time_stage1/60:.2f} min)")
print(f"  Stage 2 (Content Assembly):      {time_stage2:.2f}s ({time_stage2/60:.2f} min)")
print(f"  Stage 3 (Word Template Export):  {time_stage3:.2f}s ({time_stage3/60:.2f} min)")
print(f"  TOTAL ELAPSED TIME:              {total_time:.2f}s ({total_time/60:.2f} min)")
print("=" * 60)
print(f"Exported DOCX: {export_res.get('docx')}")
print(f"Exported PDF:  {export_res.get('pdf')}")
print(f"Sections Placed: {len(export_res.get('placed', []))}")
for p in export_res.get('placed', [])[:10]:
    print(f"  + {p}")
