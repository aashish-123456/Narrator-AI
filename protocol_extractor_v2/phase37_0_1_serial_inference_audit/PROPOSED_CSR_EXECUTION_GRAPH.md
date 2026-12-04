# Proposed optimised execution graph

Goal: same CSR content, fewer/cheaper serial 31B calls, model kept warm. Deterministic work moved off
the model entirely; only genuine vision/NL work stays on Gemma.

```
BUILD START
│
├─ ensure_warm(31B, keep_alive=-1)                      # 1 tiny call; model resident hereafter
│
├─ EXTRACTION  (single warm queue, concurrency=1 on local)
│   ├─ deterministic first:
│   │    • text-layer tables  → ruled-table parser      # 0 LLM  (verify this path fires)
│   │    • TOC / metadata      → regex/heuristic first   # 0 LLM for the easy cases
│   │    • captions / layout   → geometry                # 0 LLM (already)
│   ├─ vision ONLY for hard regions, priority-ordered:
│   │    • hard tables  max_tokens 8000→3000 (right-sized; retry larger only on truncation)
│   │    • diagrams     max_tokens 4000 (unchanged)
│   │    • figures      max_tokens 1200 (unchanged)
│   │    • OCR          scanned pages only
│   └─ checkpoint each region  → resumable
│
├─ CONTENT  (evidence-bundle-first, strategy B+C)
│   ├─ resolve_study_metadata()  ONCE  → shared dict      # title/sponsor/phase/ids
│   ├─ build_evidence_bundle(Protocol), (SAP), (TLF)  → structured, reused by all sections
│   ├─ deterministic lifts (0 LLM): §4,§5,§6,§7,§8,§9.3, most of §9.x   # verbatim from protocol
│   ├─ grouped NL drafting (schema-per-section, compatible groups only):
│   │    • G1 background/rationale (§7.x)
│   │    • G2 design/population (§9.1/§10)   [NOT merged with results]
│   │    • G3 efficacy narrative (§11)       [planned methods only]
│   │    • G4 safety narrative (§12)         [planned framework only]
│   ├─ table summaries: reuse extracted grid as text context (no re-image)  max_tokens 800–1000
│   └─ figure narratives: unchanged (1100–1200)
│
└─ EXPORT  fill_template(...)  [UNCHANGED — protected]
```

## Call-count delta (ESTIMATE)
| Phase | Now | Proposed | Lever |
|---|---|---|---|
| Extraction table reads | 53 @ 8000 | ~#table-pages @ 3000 | right-size + skip ruled |
| Extraction figures/diagrams | n | n | unchanged (genuine vision) |
| Content drafting | ~20–40 | ~8–12 | bundle-first + grouping + more deterministic lifts |
| Content table summaries | n | n (cheaper context) | reuse grid, no re-image |

## Hard rules preserved
- Planned methods (Protocol/SAP) never merged with actual results (TLF).
- Each grouped output keeps explicit section identity, schema, evidence refs, completeness status.
- No "one giant generation"; group size bounded; dense multi-column tables never co-batched.
- Deterministic routers still place tables; LLM only writes narrative.
