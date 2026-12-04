# CSR execution call graph (Phase 37.1)

Rollback path: existing Streamlit **CSR Composer** and CLI `csr_tool/build_reference_csr.py` unchanged in structure.

## Entry points

| Entry | Module | Next stage |
|-------|--------|------------|
| Streamlit CSR Composer Step 1 | `pdf_extractor_ui._content_build_worker` | Protocol / TLF / figures / SAP / abbr |
| Streamlit Build CSR (Step 3) | `csr_composer_export.run_csr_word_export` | `csr_export.fill_template` |
| CLI reference build | `csr_tool/build_reference_csr.py` | `csr_build_package.extract_package` → `fill_template` |
| Intake extraction | `pdf_extractor_ui` → `pip_bridge.extract_pdf` | 18-agent pipeline (**PROTECTED**) |

## Content build (Step 1)

```
apply_build_env (csr_speed)
  → phase37_workers (rate guard / optional CSR_RESOURCE_SAFE caps)
  → BuildTimer + phase37_telemetry (CSR_PHASE37=1 default)
  → build_csr_title_page / build_csr_synopsis (csr_builder → pip_bridge LLM)
  → collect_tlf_items + summarize_table (csr_assembly, parallel workers)
  → explain_figures (csr_figures)
  → SAP lifts + abbreviations
  → write_report → phase37/builds/<build_id>/*.csv
```

## Word export (Step 3)

```
run_csr_word_export
  → prepare_reference_csr_export (bundles §9/§12/§11.5 via evidence_router)
  → csr_export.fill_template → _fill_once  (**PROTECTED workflow**)
  → Word COM insert / placed.append (live log via on_build_phase)
  → optional PDF render job
  → csr_section_validation
  → write_report + phase37 artifacts
```

## Protected / untouched in Phase 37

- `pip_bridge.py` (file not edited; runtime LLM hook optional)
- `extract_pdf` core pipeline
- `fill_template` / template file on disk
- POPULATED / OIDC / reviewer acceptance rules

## Deferred (not wired)

- LangGraph StateGraph (package not in requirements)
- MCP tool server (optional; no mandatory layer)
- Cloudflare Workflows (note only)