# Current vs target architecture

**Generated:** 2026-11-23T05:38:43Z

## Current

Streamlit UI → session state → parallel LLM pools → monolithic Word fill; extraction in pip.db; optional RAG/router.

## Target (assessment)

- **Retain:** pip_bridge extract, fill_template, study_package_gate, csr_assembly routing, evidence_registry.
- **Improve:** incremental build planner, unified telemetry, TLF placement parity tests.
- **Combine:** LLM JSON + reasoning into **one gateway** with policy (not two HTTP stacks).
- **Remove:** nothing mandatory without parity proof; deprecate fast-build skip in production.
- **Add:** execution controller, content-addressed stage cache, resumable Word sub-phases (export only).

See `TARGET_EXECUTION_GRAPH.md` and `PROPOSED_MODULE_CHANGES.csv`.
