# Narrator AI — CSR Tool Architecture (protocol_extractor_v2)

How a Clinical Study Report is generated, end to end: **Upload → Extraction →
CSR content build → Word export**. Three phases run strictly serially on one
background worker (`csr_ui_jobs.py`, `max_workers=1`).

![CSR tool architecture](ARCHITECTURE.png)

Mermaid source of the same flow:

```mermaid
flowchart TB
    subgraph UI["① Intake &nbsp;(Streamlit UI)"]
        U[User uploads<br/>Protocol / SAP / TLF<br/>or ONE combined PDF]
        UIAPP[pdf_extractor_ui.py<br/>upload · classify · Build CSR]
        DID[doc_identifier.py<br/>Protocol / SAP / TLF<br/>from content]
        GATE[study_package_gate.py<br/>study_identity_gate.py<br/>same-study? foreign BLOCKS export]
        U --> UIAPP --> DID --> GATE
    end

    subgraph EXT["② PDF Extraction &nbsp;(pip-platform, the slow phase ~95 min cold)"]
        PB[pip_bridge.py<br/>extract_pdf]
        PIPE[pip_api pipeline<br/>18-agent DAG · SHA-256 doc cache]
        TI[TableIntelligence<br/>native-text-first → pdfplumber grid<br/>fallback → VISION]
        LE[LangExtract refine<br/>dense tables from text layer]
        BORD[borderless TLF fallback<br/>caption + vision]
        VIS[(Vision LLM<br/>NVIDIA nemotron-VL<br/>PIP_VISION_CONCURRENCY)]
        PB --> PIPE --> TI
        TI -->|digital| LE
        TI -->|scanned / borderless| BORD
        TI -. low confidence .-> VIS
        BORD --> VIS
    end

    subgraph BUILD["③ CSR Content Build"]
        CB[csr_builder.py<br/>orchestrator]
        ASM[csr_assembly.py<br/>§15 references · §16 appendices<br/>objectives · SoA]
        REG[evidence_registry.py<br/>normalized EV store<br/>PLANNED / ACTUAL]
        SYN[csr_synopsis.py §2]
        subgraph SECTIONS["Section builders"]
            S79[§5-9 methods/design<br/>csr_hierarchical_mapper]
            S11[csr_section11.py §11 efficacy]
            S12[csr_section12_evidence.py §12 safety]
            S95[csr_section95.py §9.5]
            FIG[csr_figures.py §14 TLF + figures]
        end
        subgraph ROUTING["TLF routing &amp; grounding"]
            REFMAP[csr_reference_map.py<br/>reference-CSR driven placement]
            EROUTE[evidence_router.py<br/>§5-13 relevance]
            CTX[csr_context_synth.py<br/>Protocol+SAP planned-context]
            RAG[csr_rag_pipeline.py<br/>faiss + nomic-embed → narratives]
        end
        CB --> ASM --> REG
        CB --> SYN
        CB --> SECTIONS
        REG --> ROUTING
        ROUTING --> SECTIONS
        LLM[(Text LLM<br/>NVIDIA nemotron<br/>summaries · routing · QC)]
        SECTIONS -. summaries/QC .-> LLM
        ROUTING -. classify .-> LLM
    end

    subgraph EXP["④ Word Export &nbsp;(single COM apartment, pywin32)"]
        FT[csr_export.fill_template / _fill_once<br/>place items into ICH E3 template]
        TMPL[/CSR Word template .docx/]
        POST[POST-SAVE python-docx passes<br/>_scrub_saved_docx_content<br/>_justify_saved_docx]
        OUT[(Deucrictibant_CSR_*.docx)]
        FT --> TMPL --> POST --> OUT
    end

    GATE ==> PB
    TI ==> CB
    SECTIONS ==> FT
    SYN ==> FT
    ASM ==> FT

    subgraph CFG["Cross-cutting config / infra"]
        ENV[.env flags<br/>CSR_LLM_PROVIDER=nvidia<br/>CSR_OPTIMIZED_BUILD=0<br/>CSR_JSON_CACHE=1<br/>CSR_SEC9_SUMMARIZE=1]
        INT[Interpreters<br/>uv app python → pytest/extraction<br/>venv python → Word COM pythoncom]
        JOBS[csr_ui_jobs.py<br/>1 serial worker]
    end
    CFG -.governs.- EXT
    CFG -.governs.- BUILD
    CFG -.governs.- EXP
```

## Reading the diagram

| Phase | Entry point | Does | Cost |
|-------|-------------|------|------|
| ① Intake | `pdf_extractor_ui.py` | Upload, classify doc roles, HARD same-study gate | fast |
| ② Extraction | `pip_bridge.py` → pip_api | Per-region tables/figures; native-text-first, vision only when needed | **~95 min cold / ~instant warm (SHA-256 cache)** |
| ③ Build | `csr_builder.py` | Route TLF → sections, synth planned-context, draft narratives/summaries | ~6-15 min |
| ④ Export | `csr_export.py` | Fill ICH E3 template via Word COM; post-save cosmetic passes | ~15-40 min |

**Key rules baked in**
- Generation LLM is **NVIDIA nemotron** (never Claude for build content).
- Vision is called **only** for borderless/scanned/low-confidence tables (native-text-first everywhere else).
- Cosmetic doc-wide passes (justify, scrub, indent) run as **python-docx post-save**, never COM.
- Never two concurrent Word COM sessions; COM build needs the **venv** interpreter.
- Foreign-study TLF is **blocked** at the Phase-① gate before any routing.
