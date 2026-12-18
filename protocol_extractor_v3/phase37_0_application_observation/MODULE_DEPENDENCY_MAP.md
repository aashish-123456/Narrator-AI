# Module dependency map (CSR hot path)

**Generated:** 2026-11-23T05:38:43Z

```mermaid
flowchart TB
  subgraph UI
    PE[protocol_extractor.py]
    UI[pdf_extractor_ui.py]
    JOBS[csr_ui_jobs.py]
  end
  subgraph Content
    SPD[csr_speed.py]
    BLD[csr_builder / csr_synopsis]
    ASM[csr_assembly]
    FIG[csr_figures]
    TIM[csr_build_timing.py]
  end
  subgraph Export
    EXP[csr_composer_export.py]
    FILL[csr_export.fill_template]
    VAL[csr_section_validation]
  end
  subgraph Evidence
    GATE[study_package_gate]
    REG[evidence_registry]
    RTR[evidence_router]
    RSN[csr_reasoning]
  end
  subgraph Extract
    BR[pip_bridge.py]
    PL[pip_api pipeline]
    DB[(pip.db)]
  end
  PE --> UI
  UI --> JOBS
  UI --> BR
  JOBS --> SPD
  JOBS --> BLD --> BR
  JOBS --> ASM --> BR
  JOBS --> FIG --> BR
  UI --> EXP --> GATE
  EXP --> RTR --> RSN
  EXP --> FILL
  FILL --> GATE
  BR --> PL --> DB
```

## Dependency tiers

| Tier | Depends on | Consumers |
|------|------------|-----------|
| 0 | OS, Word COM, Ollama/OpenRouter | `csr_export`, `pip_bridge` |
| 1 | `pip_bridge`, `ExtractionResult` | All CSR modules |
| 2 | `csr_assembly`, `csr_builder` | Step 1 worker, CLI package |
| 3 | `evidence_router`, `study_package_gate` | Step 3 prep, `fill_template` guard |
| 4 | `csr_export` | Step 3 only |

## Circular / lazy imports

- `csr_export` ↔ `csr_assembly` / `csr_builder` (section HTML builders)
- `pdf_extractor_ui` lazy-imports `csr_composer_export` inside `_csr_export`

## Out-of-hot-path modules

`csr_rulebook_*`, `csr_multi_build`, `csr_sections_llm_population` (bulk engine), oncology phase runners.
