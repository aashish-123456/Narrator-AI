# Current serial call graph — every Gemma invocation

All model calls funnel through one gateway: `pip_api.adapters.llm` (`OllamaProvider`), reached two
ways — (a) extraction agents via `ctx.llm.json(...)`, (b) CSR modules via `pip_bridge` →
`run_sync/run_many/_cached_json`. One provider, one model id (`OLLAMA_MODEL`), set by `pip_bridge`.

```
extract_pdf(pdf_bytes)                      [services/pipeline.run_extraction]  ← 99% of runtime
│
├─ STAGE classification   DocumentClassifier, PageProfiler   classify.py:66    max_tokens=300   (~1/page)
├─ STAGE layout           LayoutDetector                     layout.py         geometric (NO LLM)
├─ STAGE text             TextExtractor                      textable.py       text layer (NO LLM)
│                         OCRConsensus                       textable.py:143   VISION OCR, scanned pages only
├─ STAGE tables           TableIntelligence                  textable.py:188   max_tokens=8000  ← DOMINANT (53×)
│                           └ vision escalation              textable.py:530   max_tokens=4000
│                           └ _recover_borderless            textable.py:606   max_tokens=6000
├─ STAGE visuals          VisualExtractor                    visual.py:79      max_tokens=1200  (per figure)
│                         DiagramInterpreter                 visual.py:174     max_tokens=4000  (per flowchart)
├─ STAGE captions         CaptionLinker                      visual.py         geometric (NO LLM)
├─ STAGE structure        IndexExtractor, MetadataExtractor  structure.py:169  max_tokens=900
├─ STAGE validation       CoverageValidator, QualityAssurance                  (NO LLM; may trigger 1 repair pass)
└─ STAGE export           OutputGenerator                                      (NO LLM)

build_csr_* (Step 1 content)                [csr_builder / csr_assembly / ...]  ← ~1% of runtime (54–304 s)
│
├─ csr_builder  section LLMs      csr_builder.py:823,1533,2489,2688,2945,3149,3262,3365,3616,4453
│                                  run_sync(...)  max_tokens 2400–3200   (~10 calls: title, design,
│                                  timing, criteria, treatments, population, AE, SAE, deaths, …)
├─ csr_synopsis _enrich           csr_synopsis.py:636,860   max_tokens 2200–2400   (1–5 calls)
├─ csr_assembly summarize_table   csr_assembly.py:2083      max_tokens 1000/800    (per table summarised)
├─ csr_assembly (abbr/other)      csr_assembly.py:4503      max_tokens 4000
├─ csr_figures  explain_figure    csr_figures.py:868        max_tokens 1100–1200   (per figure)
├─ csr_reasoning route_evidence   csr_reasoning.py          GPT-OSS:20B  (OPTIONAL, flag-gated, ≤3)
├─ csr_rag_pipeline GemmaClient   csr_rag_pipeline.py       OPTIONAL (CSR_RAG_* flags)
└─ csr_claude_review              csr_claude_review.py      Anthropic   (OPTIONAL, export QC)
```

## Per-call attributes (CODE-DERIVED unless marked)

| Site | Agent / fn | CSR use | Model | Provider | max_tokens | temp | retry | downstream used? |
|---|---|---|---|---|---|---|---|---|
| classify.py:66 | DocumentClassifier/PageProfiler | intake | OLLAMA_MODEL | gateway | 300 | gateway default | `_json_with_retry` | yes (region routing) |
| textable.py:188 | TableIntelligence (primary) | §14/§12 tables | OLLAMA_MODEL | gateway | **8000** | default | yes | yes (table grid) |
| textable.py:530 | TableIntelligence (escalate) | tables | OLLAMA_MODEL | gateway | 4000 | default | yes | yes |
| textable.py:606 | `_recover_borderless` | borderless TLF | OLLAMA_MODEL | gateway | 6000 | default | yes | yes |
| visual.py:79 | VisualExtractor | figures §14 | OLLAMA_MODEL | gateway | 1200 | default | yes | yes (description) |
| visual.py:174 | DiagramInterpreter | CONSORT/flow | OLLAMA_MODEL | gateway | 4000 | default | yes | yes (node/edge graph) |
| structure.py:169 | Index/MetadataExtractor | TOC/metadata | OLLAMA_MODEL | gateway | 900 | default | yes | yes |
| csr_builder.py:823… | section drafters (×~10) | §7–§12 narrative | OLLAMA_MODEL | gateway via run_sync | 2400–3200 | default | gateway | yes (section text) |
| csr_synopsis.py:636,860 | `_enrich` | §2 synopsis | OLLAMA_MODEL | gateway | 2200–2400 | default | gateway | yes |
| csr_assembly.py:2083 | `summarize_table` | table summaries | OLLAMA_MODEL | gateway | 800–1000 | default | gateway | yes (10–15 line summary) |
| csr_figures.py:868 | `explain_figure` | figure narratives | OLLAMA_MODEL | gateway | 1100–1200 | default | gateway | yes |

**Input/output token counts per call: NOT_MEASURED** (the gateway records tokens to `AgentRun`
only when the provider returns `usage`; local Ollama `_native_complete` records `prompt_eval_count`/
`eval_count`, but no per-build export of those exists in the repo — would need a one-off instrumented run).

## The one structural fact that controls local performance

`OllamaProvider` (`adapters/llm.py`) sets **no `keep_alive`** on any call. On local Ollama the 18–20 GB
gemma4:31b is therefore eligible for unload between calls; a reload is tens of seconds to minutes on a
16 GB CPU box. Across dozens of serial calls this reload tax can rival the inference itself. See
`PROPOSED_INFERENCE_SCHEDULER.md`.
