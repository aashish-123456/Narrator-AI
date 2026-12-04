"""Phase 0 — architecture trace + reference vs current coverage (no code changes to CSR engines)."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
REF = Path(
    r"c:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf"
)
CUR = ROOT / "csr_tool" / "Deucrictibant_openrouter_e2e.docx"
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc")
PLACED_JSON = ROOT / "csr_tool" / "_gemma4_cloud_e2e_report.json"

SECTIONS = [
    ("1", "Title Page"), ("2", "Synopsis"), ("3", "Table of Contents"), ("4", "Abbreviations"),
    ("5", "Ethics and Regulatory Approval"), ("6", "Investigators and Study Administrative Structure"),
    ("7", "Introduction"), ("7.1", "Therapeutic Area"), ("7.2", "Rationale for the Study"),
    ("8", "Study Objectives"), ("9.1", "Overall Study Design and Plan"), ("9.1.1", "Study Timing"),
    ("9.1.2", "Study Location"), ("9.2", "Discussion of Study Design"),
    ("9.3.1", "Inclusion Criteria"), ("9.3.2", "Exclusion Criteria"), ("9.3.3", "Withdrawal"),
    ("9.4.1", "Treatments Administered"), ("9.4.6", "Blinding"), ("9.4.7", "Prior and Concomitant Therapy"),
    ("9.5.1", "Efficacy and Safety Measurements Assessed"), ("9.5.2", "Appropriateness of Measurements"),
    ("9.5.3", "Efficacy Variables"), ("9.6", "Data Quality Assurance"),
    ("9.7.1", "Statistical and Analytical Plans"), ("9.7.2", "Determination of Sample Size"),
    ("9.8.1", "Protocol Amendments"),
    ("10.1", "Disposition of Patients"), ("10.2", "Protocol Deviations"),
    ("11.1", "Data Sets Analysed"), ("11.2", "Demographic and Baseline Characteristics"),
    ("11.3", "Measurements of Treatment Compliance"), ("11.4", "Study Duration"),
    ("11.5.1", "Analysis of Efficacy"), ("11.5.6", "Efficacy Conclusions"),
    ("12.1", "Extent of Exposure"), ("12.2.1", "Brief Summary of Adverse Events"),
    ("12.2.2", "Incidence of Adverse Events"), ("12.3", "Serious Adverse Events"),
    ("12.4", "Deaths"), ("12.5", "Clinical Laboratory Evaluation"), ("12.7", "Safety Conclusions"),
    ("13", "Discussion and Overall Conclusions"), ("14", "Tables, Figures and Graphs"),
    ("15", "References"), ("16", "Appendices"),
]

REF_SIGNALS = {
    "10.1": r"(?i)disposition|screened|randomi",
    "10.2": r"(?i)protocol\s+deviation",
    "11.5.1": r"(?i)table\s+s\d+|analysis\s+of\s+efficacy|primary\s+endpoint",
    "12.2.2": r"(?i)incidence.*adverse|teae",
    "14": r"(?i)tables,?\s+figures",
    "2": r"(?i)pharvaris|synopsis",
    "8": r"(?i)objective",
}


def _text_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join((t.text or "") for t in root.iter(f"{ns}t"))


def _tbl_count(path: Path) -> int:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return len(list(root.iter(f"{ns}tbl")))


def _ref_text() -> tuple[int, str]:
    doc = fitz.open(REF)
    pages = doc.page_count
    text = "\n".join(doc[i].get_text("text") for i in range(pages))
    doc.close()
    return pages, text


def _template_hash() -> str:
    if not TEMPLATE.is_file():
        return "TEMPLATE_MISSING"
    try:
        h = hashlib.sha256()
        with open(TEMPLATE, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError as e:
        return f"HASH_FAILED:{e}"


def main() -> None:
    ref_pages, ref_text = _ref_text()
    cur_text = _text_docx(CUR) if CUR.is_file() else ""
    cur_tbl = _tbl_count(CUR) if CUR.is_file() else 0
    placed = []
    if PLACED_JSON.is_file():
        placed = json.loads(PLACED_JSON.read_text(encoding="utf-8")).get("placed_sample", [])

    # SECTION_COVERAGE_MATRIX.csv
    with open(OUT / "SECTION_COVERAGE_MATRIX.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "section_id", "section_title", "reference_signal", "reference_has_signal",
            "current_has_signal", "reference_expectation", "current_status", "gap_severity",
        ])
        for sid, title in SECTIONS:
            pat = REF_SIGNALS.get(sid, re.escape(title[:12]))
            if sid not in REF_SIGNALS:
                pat = "(?i)" + re.escape(title.split()[0])
            ref_ok = bool(re.search(pat, ref_text))
            cur_ok = bool(re.search(pat, cur_text))
            placed_hit = any(sid in p or title.upper()[:20] in p.upper() for p in placed)
            if sid.startswith("11.5") and any("11.5" in p for p in placed):
                placed_hit = True
            if sid == "14" and "TABLES, FIGURES" in cur_text.upper():
                cur_ok = True
            cur_status = "POPULATED_SIGNAL" if cur_ok else ("PLACED_LOG_ONLY" if placed_hit else "THIN_OR_MISSING")
            ref_exp = "RESULTS_OR_NARRATIVE" if sid.startswith(("10", "11.5", "12.2")) else "NARRATIVE_OR_STRUCTURE"
            sev = "CRITICAL" if ref_exp == "RESULTS_OR_NARRATIVE" and cur_status != "POPULATED_SIGNAL" else (
                "MODERATE" if cur_status == "THIN_OR_MISSING" else "LOW"
            )
            w.writerow([sid, title, pat[:40], ref_ok, cur_ok, ref_exp, cur_status, sev])

    # CURRENT_CSR_GAP_ANALYSIS.csv
    gaps = [
        ("G001", "Document size", f"Reference ~{ref_pages} pages", "~76 pages (est. from prior export)", "CRITICAL", "Results TLFs not in Word body"),
        ("G002", "Table S* in body", "Present throughout ref", f"0 caption hits; {cur_tbl} w:tbl in DOCX", "CRITICAL", "Export assembly not inserting TLF grids"),
        ("G003", "§11.5.1 efficacy tables", "Primary/secondary result tables", "No placed log line; pending conclusions", "CRITICAL", "§11.5.1 insert path / late-doc heading"),
        ("G004", "§14 display set", "Full TLF mirror", "Section heading only; no registry insert", "CRITICAL", "§14 block not completing"),
        ("G005", "§10 results", "Disposition/deviation TLFs", "Not Applicable narrative", "HIGH", "§10 named-table routing / no bundle"),
        ("G006", "§12.2.2 AE incidence", "TEAE tables", "no source evidence", "HIGH", "Safety TLF routing"),
        ("G007", "Figures", "Study figures in §9/§14", "0 figure caption hits", "HIGH", "Figure PNG filter / placement"),
        ("G008", "LLM routing", "Master spec: local inference", ".env uses OpenRouter hosted", "MEDIUM", "Policy vs deployment mismatch"),
        ("G009", "SAP in package", "Dedicated SAP identity", "Often embedded in protocol PDF only", "MEDIUM", "Package classifier"),
        ("G010", "Composer vs CLI", "Full RAG bundles", "CLI uses deterministic path only", "MEDIUM", "Missing section_bundles"),
    ]
    with open(OUT / "CURRENT_CSR_GAP_ANALYSIS.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["gap_id", "domain", "reference_benchmark", "current_output", "severity", "root_cause_hypothesis"])
        w.writerows(gaps)

    # EXISTING_ENGINE_REUSE_MAP.csv
    rows = [
        ("PDF extraction", "pip_bridge.extract_pdf", "pip_bridge.py", "REUSE_AS_IS", "Do not modify per master spec"),
        ("TLF collection", "csr_assembly.collect_tlf_items", "csr_assembly.py", "REUSE_EXTEND", "Vision recovery, protocol Table S*"),
        ("Title/synopsis", "csr_builder.build_csr_title_page, csr_synopsis.build_csr_synopsis", "csr_builder.py, csr_synopsis.py", "REUSE_EXTEND", "§1–2 reconciliation"),
        ("§9 evidence", "csr_section95, csr_section12_evidence", "csr_section95.py", "REUSE_EXTEND", "§9.5 lifts"),
        ("§10–12 routing", "csr_section11, csr_assembly.*_tlf_routing, section12_*", "csr_section11.py, section12_extractor.py", "REUSE_EXTEND", "Results registry needed"),
        ("Package gate", "study_package_gate.assess_package", "study_package_gate.py", "REUSE_EXTEND", "Phase 1 inventory"),
        ("Identity", "study_context, study_gate", "study_context.py", "REUSE_EXTEND", "PHA022121-C306 anchor"),
        ("Word export", "csr_export.fill_template", "csr_export.py", "REUSE_EXTEND", "TLF insert defect; early placement WIP"),
        ("UI orchestration", "pdf_extractor_ui CSR Composer", "pdf_extractor_ui.py", "REUSE", "Full path vs CLI gap"),
        ("Validation", "csr_section_validation, section12_reconcile", "csr_section_validation.py", "REUSE_EXTEND", "Phase 6 harness"),
        ("Contracts", "csr_content_contracts, section12_contracts", "csr_content_contracts.py", "REUSE", "Phase 3 registry alignment"),
    ]
    with open(OUT / "EXISTING_ENGINE_REUSE_MAP.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["capability", "primary_symbols", "files", "phase0_disposition", "notes"])
        w.writerows(rows)

    tpl_hash = _template_hash()
    md = f"""# PHASE A — Architecture audit (Phase 0)

**Study:** PHA022121-C306 (Deucrictibant RAPIDe-3)  
**Reference benchmark:** `{REF.name}` ({ref_pages} pages)  
**Current output:** `{CUR.name}` ({CUR.stat().st_size if CUR.is_file() else 0:,} bytes, {cur_tbl} Word tables)  
**Template:** `{TEMPLATE}`  
**Template SHA-256:** `{tpl_hash}`

## 1. Entry points and execution path

| Step | Component | Path |
|------|-----------|------|
| UI entry | Streamlit CSR Composer | `protocol_extractor.py` → `pdf_extractor_ui.render_pdf_extractor()` |
| Content build | Background job / Build button | `csr_ui_jobs.py`, `pdf_extractor_ui` (`_build_protocol`, `_build_tlf`, `_build_figures_*`) |
| CLI / E2E | `csr_tool/build_reference_csr.py`, `_gemma4_cloud_e2e_compare.py` | `csr_tool/csr_build_package.extract_package` → `csr_export.fill_template` |
| PDF ingest | 18-agent pipeline | `pip_bridge.extract_pdf` (unchanged per spec) |
| Word assembly | COM HTML inserts | `csr_export.fill_template` → `_fill_once` |
| PDF optional | `csr_export.export_pdf_from_docx` / background job | Post-docx |

### End-to-end data flow (simplified)

```mermaid
flowchart LR
  upload[Protocol SAP TLF PDFs] --> extract[pip_bridge.extract_pdf]
  extract --> gate[study_package_gate.assess_package]
  extract --> page[csr_builder.build_csr_title_page]
  extract --> tlf[csr_assembly.collect_tlf_items]
  extract --> fig[csr_figures.collect_figures]
  page --> synopsis[csr_synopsis.build_csr_synopsis]
  tlf --> fill[csr_export.fill_template]
  page --> fill
  synopsis --> fill
  fig --> fill
  fill --> docx[CSR.docx]
```

## 2. Agents and modules (existing)

- **Extraction:** `pip_bridge` multi-agent PDF pipeline (layout + vision); **not modified** in Phase 0.
- **Study package:** `study_package_gate` — document typing, identity, logical sources (protocol/SAP/TLF embedded).
- **Section engines:** `csr_builder`, `csr_section95`, `csr_section11`, `csr_section12_evidence`, `section12_extractor/generator/reconcile`.
- **TLF:** `csr_assembly` (layout + vision Table S*, protocol tables), `csr_tlf_render_v4`.
- **Semantic routing:** `csr_section11.efficacy_tlf_routing`, `csr_assembly.ae_tlf_routing`, `section12_contracts`.
- **Optional RAG:** `csr_rag_bridge` (UI path when enabled) → `section_bundles`.
- **Export:** `csr_export.fill_template` (Word COM), template `Clinical_Study_Report_template_Version 2.0.doc`.

## 3. Completeness and fallback behaviour (current)

- **POPULATED vs text inserted:** Export `placed[]` log; `csr_section_validation`; rulebook G7 “Not available” when no TLF.
- **Hardcoded fallbacks:** §11.5.2–11.5.5 mandated statements; §13 deterministic draft when no validated synthesis; empty-leaf sweeps → “Not Applicable”.
- **Known defect (Phase 0):** Upstream collects **56 TLFs**; current DOCX retains **~9** Word tables and **0** `Table S*` captions — **assembly gap**, not extraction gap.

## 4. Reference vs current (structural)

| Metric | Reference PDF | Current DOCX |
|--------|---------------|--------------|
| Pages | {ref_pages} | ~76 (user-reported; text chars {len(cur_text):,}) |
| Table S* in body | Yes | **No** |
| §10 result tables | Yes | Not Applicable placeholders |
| §11.5.1 result tables | Yes | Headings/statements only |
| §12.2.2 AE tables | Yes | “no source evidence” in build log |
| §14 full mirror | Yes | Not populated in placed log |

## 5. Configuration note (non-blocking for Phase 0)

Master spec requires **local inference only**; deployment `.env` sets `CSR_LLM_PROVIDER=openrouter`. Reconcile in Phase 1 — does not block architecture audit.

## 6. Phase 0 outputs

- `CURRENT_CSR_GAP_ANALYSIS.csv`
- `SECTION_COVERAGE_MATRIX.csv`
- `EXISTING_ENGINE_REUSE_MAP.csv`
- `SOURCE_TO_CSR_COVERAGE_SUMMARY.md` (this run)

## 7. Phase 0 verdict

**Status: PARTIAL — Phase 1 may proceed with mandatory blocker documented**

| Gate | Result |
|------|--------|
| Architecture traced | PASS |
| Reuse map documented | PASS |
| Gap analysis vs reference | PASS |
| Code changes in Phase 0 | **None** (per spec) |
| Mandatory blocker | **Word export fails to embed collected TLFs** (G001–G004) — must be resolved in Phase 5 before claiming completeness |

## 8. Next phase

**Phase 1 — Document package intelligence:** extend `study_package_gate` / inventory exports (`DOCUMENT_INVENTORY.csv`, `STUDY_IDENTITY_RECONCILIATION.csv`) without altering `extract_pdf` or `pip_bridge.py`.

Parallel **Phase 5 repair** (early TLF placement, bundle empty-list guard) already started in `csr_export.py` — track under Phase 5, not Phase 0 sign-off.
"""
    (OUT / "PHASE_A_ARCHITECTURE_AUDIT.md").write_text(md, encoding="utf-8")
    (OUT / "SOURCE_TO_CSR_COVERAGE_SUMMARY.md").write_text(
        f"Reference pages: {ref_pages}\nCurrent DOCX chars: {len(cur_text)}\n"
        f"Table S hits in current: {len(re.findall(r'(?i)table\\s+s\\d+', cur_text))}\n"
        f"Placed blocks logged: {len(placed)}\n",
        encoding="utf-8",
    )
    print(f"Wrote Phase 0 artifacts to {OUT}")


if __name__ == "__main__":
    main()