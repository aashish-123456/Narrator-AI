# P2 — Dynamic, Document-Set-Independent CSR Routing (Design)

Status: **DESIGN — new inert files only so far; all production wiring is GATED on approval.**
Scope (your choices): **everything in one P2** (dynamic routing **and** amendment reconciliation),
**LLM-first** semantic routing with the declarative rulebook as a guardrail/fallback. Legacy stays
the unconditional default, behind `CSR_DYNAMIC_ROUTING` (default OFF).

Workspace: `protocol_extractor_v3` only. `protocol_extractor_v2` is never touched.

---

## 1. Objective
Replace the hardcoded routing maps with a **semantic engine that reads each CSR section /
subsection NAME, understands what evidence it needs, and pulls the right TLF tables, figures and
protocol/TLF/SAP content for it** — for any document set — then writes table/figure summaries and
carries each item's footnotes and captions. No study/section/table hardcoding.

The hardcoded things being made dynamic:
- `csr_assembly._TLF_MAP`, `csr_assembly._SAP_MAP`, `csr_assembly.guess_csr_section`
- `section12_contracts._S12_RULE_NAME_TERMS`

## 2. Scenario coverage (your matrix) — how each is handled
| Scenario | Mechanism (existing engine unless noted) |
|---|---|
| Protocol + SAP + TLF separate | `evidence_registry.build_registry` normalises all three; router places by section name |
| All three combined in one file | `study_package_gate.detect_embedded_sources` + registry EMBEDDED split (already in P1 path) |
| + amendments / version history | **NEW: `csr_amendment_reconciler`** establishes version order, marks superseded provisions |
| TLF only | router generates only result-backed sections; planned-study sections flagged `REVIEW_REQUIRED` (P1.1 review status) |
| Protocol+SAP combined, TLF separate | embedded-source split + registry; router uses both |
| Protocol+TLF combined, SAP separate | embedded split; SAP items from the separate file |
| Protocol only | result sections marked unavailable (no ACTUAL evidence); no fabrication |
| SAP+TLF, no protocol | protocol-derived sections flagged missing (explicit, not fabricated) |
| Multiple TLF files | registry inventories all; `admit()` de-dupes; router reconciles |
| Multiple protocol amendments | **NEW reconciler**: version history + superseded-provision marking |

## 3. Architecture (LLM-first, rulebook guardrail)

```
registry (P1)  ──profiles_from()──▶  profiles[]  (one semantic profile per EvidenceItem)
                                           │
for each CSR heading (section number + NAME):
   derive_contract(section, heading)  ─────┤   ICH-E3 contract FROM THE NAME (domain, required
                                           │   concepts, allowed/forbidden domain families)
   ┌───────────────────────────────────────┘
   ▼
   csr_dynamic_router.route_heading(section, heading, profiles, registry, use_llm=True)
     1. deterministic guardrail  : evidence_router overlap + domain family forbids (cheap, safe)
     2. LLM-first decision        : csr_reasoning/GPT-OSS ranks candidates vs the heading intent
                                     (route_section's reasoning path) — PRIMARY when available
     3. rulebook guardrail        : csr_dynamic_rules.engine() ROUTE_TO_SECTION rules veto/confirm
     4. admission                 : foreign-study + dedup (P1 admit), planned/actual kept distinct
   ▼
   RouteResult per heading  ─▶  placements: protocol/sap/tlf tables, figures, listings, context
   ▼
   summaries + footnotes/captions: existing table/figure summary + caption/footnote extractors,
                                   driven per placed item (registry already carries caption/table_data)
   ▼
   adapt to CSRItem[]  ─▶  (unchanged) 3 routers are BYPASSED only when dynamic routing is ON;
                           fill_template path + Word template unchanged
```

**LLM-first** means step 2 is the primary decision and steps 1/3 are guardrails that (a) provide a
deterministic answer when the LLM is unavailable/low-confidence and (b) **veto** any LLM placement
that violates a cross-family forbid (e.g. a safety table into an efficacy section) — the LLM can
never override a hard guardrail, so an unseen document format cannot cause a cross-contamination.

### Reused engines (confirmed APIs)
- `evidence_router.profiles_from / build_profile / derive_contract / route_section / route_sections`
- `evidence_router.classify_domains`, `_DOMAIN_FAMILY`, `_FAMILY_FORBIDS` (cross-family guard)
- `csr_dynamic_rules.engine()` + `csr_rules/rulebook.yaml` (declarative ROUTE_TO_SECTION rules)
- `csr_reasoning.client()` (GPT-OSS; NVIDIA-only), with offline/degraded fallback
- `evidence_registry` (P1) for the authoritative, provenance-tagged candidate pool

## 4. New modules (inert until wired)
1. `csr_pipeline_config.py` — **done**: `CSR_DYNAMIC_ROUTING` flag + `dynamic_routing()` (OFF default).
2. `csr_dynamic_router.py` — **NEW**: `route_heading(...)` / `route_all(headings, registry, ...)`,
   the LLM-first-with-guardrail orchestrator producing per-heading placements; offline-safe.
3. `csr_amendment_reconciler.py` — **NEW**: from protocol + amendment components (composite Phase-A
   boundaries) build a version timeline, pick the effective/current protocol, and emit a
   superseded-provision map. Deterministic version ordering; LLM only to summarise change intent.
4. Adapter glue to turn `RouteResult` placements into `CSRItem[]` for the unchanged exporter.

## 5. Proposed production integration points (GATED — not yet edited)
All additive and flag-guarded; legacy path runs byte-identically when `CSR_DYNAMIC_ROUTING` is OFF.
1. `pdf_extractor_ui.py` `_build_tlf` / section assembly — when the flag is ON, build placements via
   `csr_dynamic_router.route_all(...)` instead of the hardcoded `guess_csr_section` / per-section
   routing; still emit `CSRItem[]` into the same downstream. (~1 call site, mirrors the P1 seam.)
2. `csr_amendment_reconciler` consumed where the composite Phase-A result is available (version
   history → §9.8.1 amendment statement), flag-guarded.
Exact diffs will be shown for approval before editing, as in P0/P1.

## 6. Test plan (isolated in `csr_acceptance_harness/`)
- **Legacy identity**: `CSR_DYNAMIC_ROUTING` OFF → routing output identical to current (object-level).
- **Heading-driven routing**: for a set of (section, name) headings, `route_heading` places the
  right domain's tables/figures and rejects cross-family items (reuse the forbid matrix).
- **LLM-first + guardrail**: with the LLM mocked, a guardrail-violating LLM pick is vetoed; with the
  LLM unavailable, deterministic+rulebook still routes.
- **Summaries/captions/footnotes**: each placed item carries its caption + footnote; summary call is
  invoked per item (mocked in tests).
- **Amendment reconciliation**: synthetic protocol + 2 amendments → correct version order + effective
  protocol + superseded map (this is the T07/T08 unblock; validated on synthetic fixtures).
- **Scenario matrix**: extend T01–T15 to assert dynamic-routing behaviour per scenario.
- Re-run P0 harness, P1 suite, and the 4 regression suites; missing fixtures reported BLOCKED.
- End-to-end OFF-vs-ON RAPIDE-3 build: prepared, run only via the proper v3 launcher (Word COM), and
  not claimed validated until both builds complete and outputs are diffed.

## 7. Backward-compatibility & rollback
- `CSR_DYNAMIC_ROUTING` OFF (default) → legacy hardcoded routing, unchanged.
- Rollback = unset the flag, or revert the gated call sites.
- The three legacy routers remain in the codebase (only bypassed when the flag is ON); no router is
  deleted or consolidated. `fill_template`, the template, and `pip_bridge.py` are untouched.

## 8. Risks
- **LLM-first correctness/latency/cost**: every heading routed via GPT-OSS is many NVIDIA calls per
  build; mitigated by deterministic+rulebook guardrails, per-heading caching (route_section already
  has a cache key), and the hard cross-family veto so an LLM error cannot corrupt placement.
- **Amendment reconciliation** is genuinely new and the hardest piece; version ordering is
  deterministic but "superseded provision" detection is heuristic — flagged for review, not silently
  applied.
- **Profile fidelity from registry**: `build_profile` reads name/caption/snippet; EvidenceItem maps
  title→name, caption→caption, content→snippet (adapter will alias so token overlap is not starved).
- **Fabrication guard**: no section is filled from absent evidence; unsupported sections are flagged
  `REVIEW_REQUIRED` (P1.1), never prose-filled.

## 9. Build sequence (one P2, incremental delivery)
1. `csr_dynamic_router.py` + offline tests (LLM mocked). ← next
2. `csr_amendment_reconciler.py` + offline tests.
3. CSRItem adapter + scenario-matrix tests.
4. Show gated production diffs for approval → wire → OFF/ON harness.
5. Prepare + (on approval) run OFF-vs-ON RAPIDE-3 end-to-end.
