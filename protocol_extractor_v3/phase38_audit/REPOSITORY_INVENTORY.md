# Phase 38 — Stage A — Repository Inventory

Generated 2026-11-26 (read-only audit; no application code modified; a build was running during the audit and was left untouched).

Root: `protocol_extractor_v2/` — Streamlit "Narrator AI" CSR extraction + generation platform.
Total Python: ~99,166 lines across the app modules (excludes the `pip-platform/apps/api/pip_api/**` extraction backend).

## Entry point & UI
- `pdf_extractor_ui.py` (6,430 LOC) — Streamlit app: intake, library, Build-CSR button, content-build worker, summary generation + retry, warnings.
- `pip_theme.py` (909) — UI theming/branding.

## LLM provider / orchestration
- `pip_bridge.py` (2,227) — **PROTECTED**. Provider selection (anthropic/openrouter/nvidia/anyrouter/ollama), text/vision gateways, JSON salvage + retry, response cache. Hash mismatch vs prompt baseline — see PROTECTED_HASH_VERIFICATION.txt.
- `csr_llm_json.py` — JSON ask/validate wrapper over the gateway.
- `csr_reasoning.py` — isolated GPT-OSS reasoning client (semantic routing/validation; feature-flagged).
- `pip-platform/apps/api/pip_api/adapters/llm.py` — OllamaProvider / OpenAI-compat `_openai_complete` (handles NVIDIA `enable_thinking=False`, max_tokens≥6144). **Outside the app dir; treat as backend.**

## Document intake & identity
- `doc_identifier.py` (636) — classify upload Protocol/SAP/TLF.
- `study_package_gate.py` (1,741) — cross-study contamination gate (P0).
- `study_context.py` — study-identity extraction.
- `csr_phase9_gate.py` (633), `study_identity_gate.py` — identity gates.
- `evidence_registry.py`, `evidence_router.py` (1,020) — normalized evidence store + §§5–13 relevance routing.

## Extraction / tables / figures
- `csr_post_extraction.py` (873), `lx_tables.py` — LangExtract dense-table text-layer refine.
- `csr_assembly.py` (4,937) — table rendering, `summarize_table`, `_grid_is_degenerate`, captions, abbreviations, SoA, objectives.
- `csr_figures.py` (1,334) — figure collection/classification/explanation; `FigureItem.caption`.
- `csr_tlf_render_v4.py` — v4.1 table/figure HTML blocks (name→summary→grid→caption).
- `tlf_builder` / borderless-TLF fallback paths.

## Section builders
- `csr_builder.py` (4,999) — title page (§1), criteria (§9.3), study design/timing (§9.1), treatments (§9.4), population (§10), AE/SAE/deaths (§12), FIELD_LABELS.
- `csr_synopsis.py` (2,099) — §2 synopsis (two tables; verbatim + searched summary).
- `csr_frontmatter.py` (1,396) — personnel/front-matter normalization.
- `csr_sections_56.py` (842) — §5 ethics / §6 personnel.
- `csr_section_builder.py` (1,003), `csr_section_integrity.py` (984), `csr_hierarchical_mapper.py` (570).
- `csr_section12_evidence.py` (1,336), `section12_contracts.py` (547), `section12_extractor.py`, `section12_generator.py`, `section12_reconcile.py` — §12 pipeline (Phases 1–4).
- `csr_section11.py`, `csr_section95.py`/`csr_section95_model.py` — §11 efficacy / §9.5 variables.
- `csr_context_synth.py`, `csr_rag_pipeline.py` (836), `csr_signal_provider.py`, `csr_rag_bridge.py` — RAG narratives.
- `mace_reconstruct.py`, `s14_collector.py` — §14 collector / MACE.

## Composition / export / render
- `csr_composition.py`, `csr_composer_export.py` (533), `csr_export_bridge.py` (654) — table-set composition + build wiring.
- `csr_export.py` (7,610) — **core assembler**: `fill_template`, all section inserts, `_sanitize_rendered_html`, `_docwide_text_fixup`, `_align_left_edge`, synopsis/ethics/SoA render, DOCX+PDF.
- `csr_claude_review.py` — optional Ollama-draft/Claude-QC layer.

## Rules engine (experimental, behind expander)
- `csr_dynamic_rules.py`, `csr_rules_mcp.py`, `csr_rules/*.yaml`.

## Tests (regression + acceptance)
- `tests_regression.py` (1,915) — primary suite.
- `tests_tlf_render_v4.py`, `tests_phase10_table_integrity.py` — table-integrity (current session: 165 pass on the app interpreter).
- `tests_master_prompt.py` (978), `tests_frontmatter.py` (689), `tests_phase18..36_acceptance.py` — phase acceptance suites.

## Launch / config
- `run_v2.cmd` — launcher (now CSR_LLM_PROVIDER=nvidia; PYTHONPATH→`venv` site-packages; uv CPython 3.12).
- `.env` — keys (NVIDIA_API_KEY, NVIDIA_MODEL, CSR_LLM_PROVIDER=nvidia).

## Known operational traps (carry into Stage B)
- **Interpreter**: run tests with the uv app interpreter + `venv` PYTHONPATH, NOT `.venv-1` (broken Pillow 12.3.0 → 17 spurious image-test failures).
- **Revised-copy reverts**: user periodically drops in revised module copies that silently revert prior fixes (no git). Grep for a fix before re-implementing.
- **Word COM**: a pending crash-recovery dialog hangs `Documents.Open`; don't force-kill WINWORD mid-build.
