# Phase A — instrumentation (started)

**Date:** 2026-11-23

## What was implemented

| Item | Location |
|------|----------|
| LLM hook on every build | `csr_speed.apply_build_env` → `csr_phase37_bridge.install_llm_hooks()` |
| Step 1 stage + token CSVs | `pdf_extractor_ui._content_build_worker` + `csr_phase37_bridge` |
| Step 3 Word stage timing | `csr_composer_export.run_csr_word_export` |
| Shared build ID Step 1→3 | `st.session_state["csr_e2e_build_id"]` |
| E2E manifest | `phase37_performance_optimization/builds/<id>/E2E_MANIFEST.json` |
| UI panel | CSR Composer expander **Phase 37 — build performance** |
| Empty table summary warning | Step 1 completion banner |

## Not changed (per roadmap)

- `pip_bridge.py` on disk (runtime hook only)
- `csr_export.fill_template` logic
- Word template file

## How to use

1. Restart Streamlit.
2. Run **Step 1** then **Build CSR**.
3. Open the Phase 37 expander for timings; inspect `protocol_extractor_v2/phase37_performance_optimization/builds/<build_id>/`.

Disable: `CSR_PHASE37=0` or `CSR_PHASE37_LLM_HOOK=0`.

## Next authorized step

**P0** — TLF Word placement diagnosis (NOT_EMBEDDED), or **Phase B** — incremental/cache wiring.