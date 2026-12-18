# P1 — Evidence Registry Promotion: Design & Integration Proposal

Status: **DESIGN ONLY — awaiting approval of the integration point before any production-file edit.**
Scope: promote `evidence_registry` to the authoritative evidence source feeding the *unchanged*
legacy section builders, behind `CSR_USE_REGISTRY` (default OFF). No P2, no amendment reconciliation.

---

## A. Evidence producer / consumer inventory

### Producers (today)
| Producer | Output | Used by default UI path? |
|---|---|---|
| `csr_assembly.collect_tlf_items(sources)` | `list[CSRItem]` (the legacy `tlf_items`) | **YES** — `pdf_extractor_ui.py:1835` |
| `evidence_registry.build_registry(docs)` | `EvidenceRegistry` of `EvidenceItem` | No (built by opt-in paths only) |
| `clinical_evidence_registry.build_registry_from_package` | wraps `build_registry` (Engine 7, Phase C) | No |
| `csr_population_map.build_population_map` | heading→decision map over registry | No (opt-in) |
| `csr_export_bridge.prepare(package_docs)` | registry + SectionContent + claims + abbr + EvidenceStore | No (gated `CSR_USE_POPULATION_MAP`) |

### Consumers (today)
| Consumer | Input shape | Notes |
|---|---|---|
| `evidence_router.route_sections` | `CSRItem`-like `items` | **Router 1** (semantic §10/§11 bundles) |
| `section12_contracts.tables_for_section` | `CSRItem`-like `items` | **Router 2** (rules §12 name search) |
| `csr_assembly.*_tlf_routing` (ae/sae/death/exposure/labs/vitals) | `CSRItem`-like `items` | **Router 3** (structural §12) |
| `csr_export.fill_template(..., tlf_items, ...)` | `list[CSRItem]` | legacy exporter — **must not modify** |
| `csr_section_builder.build_section_contents(pmap, registry)` | `EvidenceRegistry` | registry-native builder (exists, opt-in) |
| `csr_population_adapter` | registry + ids | §5 "every id must exist", no fabrication |

**Key fact:** the default production export is pure legacy — `collect_tlf_items → 3 routers → fill_template`.
The registry path already exists but is not on that path.

## B. Existing evidence schema (`evidence_registry.EvidenceItem`)
`evidence_id` (stable `EV-NNNNNN`), `source_document`, `source_type` (PROTOCOL|SAP|TLF),
`source_origin` (SEPARATE_DOCUMENT|EMBEDDED), `source_page`, `source_heading`, `content_type`
(PARAGRAPH|TABLE|FIGURE|LISTING), `title`, `caption`, `content` (search surface), `table_data`
(verbatim grid), `source_order`, `study_id`, `evidence_status` (PLANNED|PLANNED_METHOD|ACTUAL),
`domain`, `semantic_type`. Plus `provenance()` and `to_dict()`.
Registry: `items`, `study_id`, `canonical`, and `by_source/tables/figures/summary`.

## C. Legacy consumer schema (`csr_assembly.CSRItem`)
`key`, `source` (protocol|sap|tlf), `section`, `section_name`, `name`, `markdown` (rendered table),
`summary` (filled on build), `footnote`, `formal_caption`.

### Mapping EvidenceItem → CSRItem (the adapter contract)
| CSRItem field | From EvidenceItem | Risk |
|---|---|---|
| `key` | `evidence_id` | none — stable id |
| `source` | `source_type.lower()` | none |
| `section`,`section_name` | **left to the 3 routers** (adapter does NOT pre-route) | none — routers unchanged |
| `name` | `title` or `caption` | low |
| `markdown` | rendered from `table_data` grid | **HIGH** — must match the legacy renderer exactly or fidelity regresses |
| `footnote` | `caption`/footnote split | medium |
| `formal_caption` | `caption` | low |
| `summary` | `""` (filled on build, as legacy) | none |

The `markdown` rendering risk is the crux and drives the two options in §E.

## D. Integration sequence

### Current (legacy, unchanged)
```
UI build worker
  └─ csr_assembly.collect_tlf_items(sources) ──▶ tlf_items (CSRItem[])
        └─ gate_items (foreign filter)         ──▶ tlf_items'
              └─ 3 routers place items          ──▶ per-section selections
                    └─ fill_template(tlf_items')──▶ CSR.docx
```

### Proposed (CSR_USE_REGISTRY=1)
```
UI build worker
  └─ registry_tlf_adapter.collect_tlf_items(sources)      [NEW inert module]
        ├─ if OFF  ▶ delegates verbatim to csr_assembly.collect_tlf_items  (identical)
        └─ if ON   ▶ build_registry(docs)  [AUTHORITATIVE admission + provenance]
                      reconcile with legacy CSRItems
                      attach evidence_id / status / provenance
                      registry governs: foreign-out, dedup, planned/actual
                   ──▶ tlf_items (CSRItem[], provenance-tagged)
        (everything downstream — gate, 3 routers, fill_template — UNCHANGED)
```

## E. Proposed minimal source changes

**New files (inert, imported by nothing until wired):**
1. `csr_pipeline_config.py` — already extended with `use_registry()` / `CSR_USE_REGISTRY` (OFF default).
2. `registry_tlf_adapter.py` — the adapter. `collect_tlf_items(sources, progress=None)` with the
   same signature/return as the legacy function, so it is a drop-in.

**The single production edit (GATED — awaiting approval):**
- File: `pdf_extractor_ui.py`, line ~1835.
- Change (one line):
  ```python
  # before
  items, _dropped = csr_assembly.collect_tlf_items(_sources, progress=progress)
  # after
  items, _dropped = registry_tlf_adapter.collect_tlf_items(_sources, progress=progress)
  ```
  `registry_tlf_adapter.collect_tlf_items` delegates to `csr_assembly.collect_tlf_items`
  verbatim when `CSR_USE_REGISTRY` is OFF (default) — so the diff is behaviourally inert
  until the flag is set. Plus one import line.
- Affected function: the UI build worker only. `fill_template()`, the routers, and the
  template are untouched.

**Two implementation options for the ON path (please choose):**
- **Option 1 — Provenance overlay (recommended for P1).** Legacy `collect_tlf_items` still renders
  the CSRItems (zero rendering/fidelity change). The registry is built in parallel and becomes
  authoritative for *admission + provenance*: it attaches `evidence_id`/`evidence_status`/provenance,
  enforces foreign-study exclusion and dedup, and keeps PLANNED vs ACTUAL distinct. Lowest risk,
  fully reversible, "connect not replace." Rendering source-of-truth stays legacy (a P2 question).
- **Option 2 — Render-from-registry.** The adapter renders `markdown` from `table_data` itself and
  the registry is the sole source. Truer "authoritative source" but carries the HIGH `markdown`
  fidelity risk in §C and a larger validation surface. Recommended to defer to P2.

## F. Test plan
Run under the faithful interpreter; report missing fixtures as **BLOCKED**, never PASS.
1. **Legacy unchanged / registry-disabled == before:** with `CSR_USE_REGISTRY` unset, assert
   `registry_tlf_adapter.collect_tlf_items is a pass-through` — same items, same order, same
   `key/name/markdown/footnote` as `csr_assembly.collect_tlf_items` on identical inputs.
2. **Evidence completeness (ON):** every legacy CSRItem still present (no evidence dropped).
3. **Stable IDs within a composition:** `evidence_id` deterministic across repeated builds of the
   same inputs.
4. **No duplicate evidence items:** adapter output has unique keys.
5. **Provenance available:** each item carries source_document/type/origin/page/heading.
6. **Planned vs actual distinct:** PROTOCOL→PLANNED, SAP→PLANNED_METHOD, TLF→ACTUAL preserved.
7. **Foreign blocked:** foreign-study items excluded (reuse T14 fixture).
8. **Missing protocol not fabricated:** TLF-only package yields no invented protocol evidence.
9. **Compatible inputs:** the 3 routers accept adapter output unchanged (classify/route smoke).
10. **Harness + 4 regression suites** re-run; the 5 missing-fixture suites stay BLOCKED.
New tests live in `csr_acceptance_harness/` (isolated).

## G. Backward-compatibility & rollback
- Default OFF: `CSR_USE_REGISTRY` unset → adapter is a verbatim pass-through → byte-identical behaviour.
- `CSR_PIPELINE=legacy` remains the unconditional default and is unaffected.
- Rollback = unset the flag (instant) or revert the single one-line `pdf_extractor_ui.py` edit.
- No data migration, no template change, no router change, no `fill_template` change.
- The 3 routers and `csr_export_bridge`/`CSR_USE_POPULATION_MAP` path are left intact (req 11).
