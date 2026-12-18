# Runtime call graph (CSR)

**Generated:** 2026-11-23T05:38:43Z

See also: `phase37_performance_optimization/EXECUTION_CALL_GRAPH.md` (aligned).

```
render_pdf_extractor()
  _csr(active_result)
    [live] csr_ui_jobs.render_csr_live_header
    _content_build_worker  ← csr_ui_jobs.start_job
      csr_speed.apply_build_env
      csr_builder.build_csr_title_page → pip_bridge gateway JSON
      csr_synopsis.build_csr_synopsis → ask_json
      csr_assembly.collect_tlf_items
      ThreadPoolExecutor → csr_assembly.summarize_table → csr_llm_json.ask_json
      csr_figures.collect_figures / explain_figures → pip_bridge vision JSON
      csr_assembly.abbreviations_table
    _csr_export(...)
      run_csr_word_export
        prepare_reference_csr_export
          csr_speed.run_bundle_tasks → evidence_router.route_section → csr_reasoning
        csr_export.fill_template
          _fill_once → Word.Application.Documents.Open
          placed.append (sections, TLF HTML inserts)
        csr_section_validation.validate_content_build
```

**Indirect (intake):**

```
_extract_batch → pip_bridge.extract_pdf → pipeline.run_extraction
  → agents.* → LLM via patched LLMGateway.json
```
