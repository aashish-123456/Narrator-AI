# CSR population approaches — section / subsection comparison

**Reference package:** COPD protocol + foreign SAP (warts) + foreign TLF (HIV/mortality tables) — same as `CSR_MODEL_CONSOLIDATED_TABLE.md`.  
**What this compares:** what the **current wired build path** actually fills today, not the optional `run_phase` §4–14 LLM engine (library only, not on “Build CSR content” / Word export).

| Mode | Meaning in this app |
| --- | --- |
| **No LLM** | `use_llm=False` on title/synopsis/extracts; context checkbox off → `FALLBACK`; TLF summaries skipped (no model → empty summary, tables still export). |
| **LLM — gemma4:31b** | Ollama model; benchmark wall ~352s for §1–§2 + abbr + contexts + 27 TLF summaries. |
| **LLM — gpt-oss:20b** | Ollama model; benchmark wall ~303s; same pipeline. |
| **Hybrid (recommended)** | Deterministic protocol/SAP/TLF structure + LLM only where listed below + gates enforced. |

**Benchmark scorecard (126 inventory rows):**

| Metric | gemma4:31b | gpt-oss:20b |
| ---: | ---: | ---: |
| Identical output | 65 | 65 |
| Different text | 61 | 61 |
| §5–§6 ethics/personnel | 7/7 same | 7/7 same |
| §4–§9 protocol body (20/24 same) | 20 same | 20 same |
| §10–§12 planned context (22 rows) | 0 same | 0 same |
| TLF summaries (27 tables) | 0 same | 0 same |

Both models fail the same structural gates on this package (foreign TLF summarized, wrong “supports Section X”, meta “This subsection evaluates…”, no COPD disposition TLF → §10.1 still gated).

---

## Master table — who populates what

| CSR section | Subsection / artifact | Engine (no LLM) | Engine (LLM build — both models) | Typical content | gemma vs gpt | Hybrid recommendation |
| --- | --- | --- | --- | --- | --- | --- |
| **§1** | Title page (13 fields) | Metadata + PDF regex only; gaps → manual/TODO | **LLM first** (`build_csr_title_page`) then metadata merge | Study title, sponsor, phase, drug, GCP, dates | 4/13 fields differ (wording, drug string “mepolizumab” vs “mepolizumab SB240563”) | **LLM §1** with JSON salvage; verify drug/indication fields |
| **§2** | Synopsis (20 ICH rows) | Deterministic protocol lift + rule fill; sparse rows empty | **LLM gap-fill** after deterministic base (`build_csr_synopsis`) | Objectives, methodology, N planned, criteria | 4/20 differ (methodology length, statistical methods placeholder wording) | **LLM §2** for narrative rows; keep N/criteria from protocol |
| **§4** | Abbreviations | Protocol/SAP scan; no AI expansion | **LLM** fills undefined abbr (`abbreviations_table`) | Row count ~190–195 | Row count only (195 vs 190) | **LLM §4** optional; prefer protocol-defined abbr |
| **§5** | 5.1–5.4 ethics | Deterministic protocol section extract | Same (no LLM in path) | Verbatim ethics blocks | Identical | **No LLM** |
| **§6** | Personnel | Deterministic from title + protocol | Same | Sponsor lines, placeholders | Identical | **No LLM** |
| **§7** | Introduction (full) | Not extracted in build | Not extracted | Empty in benchmark | Identical | Manual or future §7 LLM |
| **§7.1** | Therapeutic area | PDF section extract | Same | Long protocol prose | Identical | **No LLM** (verbatim) |
| **§7.2** | Rationale | PDF section extract | Same | Protocol prose | Identical | **No LLM** |
| **§8** | Objectives | `objectives_content` (protocol) | Same | Objective statements | Identical | **No LLM** |
| **§9.1** | Overall design | PDF section extract | Same | Design narrative | Identical | **No LLM** |
| **§9.1.1** | Study timing | Pattern extract | Same | Often empty if no heading | Identical | **No LLM** + manual |
| **§9.1.2** | Study location | Pattern extract | Same | Often empty | Identical | **No LLM** + manual |
| **§9.2** | Design discussion | Export-time / empty in build | Same | “—” in build | Identical | Deterministic or LLM later |
| **§9.3.1–2** | Inclusion / exclusion | PDF extract (+ optional LLM assist on criteria when `use_llm`) | LLM can refine criteria windows when enabled | Full criteria lists | Identical when both use LLM build | **Verbatim extract** primary; LLM assist optional |
| **§9.3.3** | Withdrawal | Not in build path | Not in build path | Empty | — | Add extract or manual |
| **§9.4** | Treatments | Regex/structure extract; optional `_treatments_llm` | **LLM JSON** when `use_llm=True` | IP, route, regimen | **Different** (gpt adds investigational_products block) | **LLM §9.4** with verify flag |
| **§9.4.7** | Prior/concomitant | Part of treatments extract | Same LLM path | Therapy rules | Tied to §9.4 | Same as §9.4 |
| **§9.5.1** | SoA | Image render from protocol | Same | ~2.8M chars = **embedded page images**, not prose | Identical | **No LLM**; fix reporting label only |
| **§9.5.1** | Efficacy/safety assessments | Protocol §9.5 extract | Same | Assessment list | Identical | **No LLM** |
| **§9.5.2–3** | Appropriateness / variables | Partial / reuse §9.5 | Same | Short or reused | Identical | **No LLM** |
| **§9.6** | Data quality | Extract (+ optional LLM) | LLM when enabled | QA narrative | Identical in benchmark | Prefer **verbatim**; LLM optional |
| **§9.7.1** | Statistical methods | **SAP page lift** (not LLM body writer) | Same | SAP headings list; **foreign SAP** on mixed package | Identical | **SAP lift** + identity gate; no results from foreign SAP |
| **§9.8** | Amendments | Not fully wired in build | Same | Placeholder | Identical | Deterministic amendment log |
| **§10** | Study population (plan) | `extract_study_population` regex | **LLM JSON** when enabled | Disposition/eligibility plan text | **Different** (screening N narrative) | **LLM** with protocol evidence only |
| **§10.x** | **Planned context** (each leaf) | `csr_context_synth` **FALLBACK** (retrieval + template prose) | **LLM synthesis** (`ctxsynth_llm` / export) | Protocol+SAP methodology paragraph + TLF transition | **All 22 rows differ** between models; both use banned “evaluates” phrasing often | **LLM** + v3 scrub; **TLF coverage** pre-check (new) |
| **§10.1–2** | **Observed results** | Gated placeholder unless TLF routed | Same unless export bundles + matching TLF | `[to be entered — TLF]` on mixed package | Identical gated | **Deterministic TLF coverage** → G4 if pending |
| **§11** | Efficacy plan narrative | Protocol extract | Same | §11 intro from protocol | Identical | **No LLM** |
| **§11.1–2, 11.5** | Results tables | Empty in build; export uses routing/bundles | Same + optional **semantic bundles** (UI) | “—” until TLF placed | Identical empty | **Router + coverage**; not full-body LLM |
| **§12** | Safety preamble | Minimal in build | Same | Placeholder | Identical | Protocol + TLF routing |
| **§12.1** | Exposure (protocol evidence) | `section12_evidence` extract | Same (+ LLM on related extracts) | Long protocol/SAP exposure text | **Different** (wording) | **Deterministic evidence**; gate foreign SAP |
| **§12.2.1** | AE framework | Protocol extract | Same | AE definitions | Identical | **No LLM** |
| **§12.2–12.6** | Planned context | FALLBACK | LLM | Same pattern as §10 | All differ model-to-model | LLM + coverage |
| **§12.3–6** | SAE/deaths/labs/vitals | Protocol section extracts | Same | Substantive protocol text | SAE/deaths differ slightly | **Verbatim** preferred for framework |
| **§12.7** | Safety conclusions | Not synthesized in build | Not in build | Empty | Identical | **LLM §13-style** after results exist |
| **§13** | Discussion | Not run in build | Optional `section13` / `run_phase` only | Empty | — | **LLM phase C** only from §10–12 |
| **§14** | TLF inventory | **Deterministic** compose + dedupe | Same | 27 items listed | Identical count | **No LLM** for inventory |
| **§14 / body** | Per-table **summary** | Empty (no model) | **`summarize_table` LLM** per table | Purpose/content paragraph before table | **27/27 differ**; wrong section refs common | **LLM summaries** after **identity gate** + no “Section X” in prompt compliance |
| **§4–14 full body** | All ICH sub-subsections | Not populated | **`run_phase` only** (not wired to UI build) | — | — | Wire later if you want one-shot LLM CSR body |

---

## Subsection detail — §10 / §11 / §12 planned context leaves

These are the **Protocol+SAP methodology paragraphs** inserted at Word export (`contexts` → `fill_template`). They are **not** the same as observed TLF results.

| Subsection ID | Topic | No LLM | LLM (gemma / gpt) | TLF transition on mixed package |
| --- | --- | --- | --- | --- |
| 10 | Study patients (parent) | Retrieval snippets + fallback template | AI paragraph (~1k chars) | Often “no validated TLF” for parent |
| 10.1 | Disposition | Fallback | AI (wording differs) | No COPD disposition table → **no validated TLF** |
| 10.2 | Protocol deviations | Fallback | AI (wording differs) | No matching TLF → **no validated TLF** |
| 11 | Efficacy (parent) | Fallback | AI | Foreign efficacy TLF not mapped in benchmark contexts |
| 11.1 | Analysis sets | Fallback | AI | Usually no TLF |
| 11.2 | Demographics/baseline | Fallback | AI | Foreign baseline tables exist in package but **not linked** in benchmark (`tlf_by_section={}`) |
| 11.4 | (template leaf) | Fallback | AI | — |
| 11.5 | Efficacy results | Fallback | AI | No routed primary endpoint table in build |
| 12 | Safety (parent) | Fallback | AI | — |
| 12.1 | Exposure | Fallback | AI | Mixed foreign SAP phrases possible |
| 12.2 | AE overview | Fallback | AI | — |
| 12.2.1–4 | AE sub-leaves | Fallback | AI | — |
| 12.3–12.7 | SAE / deaths / labs / vitals / conclusions | Fallback | AI | — |

**After recent change:** `_build_contexts` merges **`csr_subsection_tlf_coverage`** into `tlf_by_section`, so export-time contexts can show **placed** TLF titles where deterministic domain match succeeds (benchmark file predates this).

---

## Decision matrix — pick an approach

| Goal | Best approach | Why |
| --- | --- | --- |
| Fastest, auditable **§5–§9 protocol body** | **No LLM** | 20/24 rows identical even with LLM; ethics/personnel/objectives/design are already deterministic extracts. |
| Complete **§1–§2** for sponsors | **LLM** (either model) | Metadata alone leaves gaps; both models fill title/synopsis; differences are minor wording except drug string. |
| **§10–§12 methodology paragraphs** | **LLM contexts** + enforce v3 register scrub + **TLF coverage block** | Fallback is usable but rough; models diverge on every leaf; coverage prevents fake results. |
| **§14 table narratives** | **LLM summarize_table** only when `CSR_ENFORCE_TLF_IDENTITY=1` or canonical TLF | On mixed package, both models summarize all 27 foreign tables today (advisory gate). |
| **Full CSR §4–14 prose in one shot** | **`run_phase`** (not wired) + same gates | Current UI never calls it; use when you want field-level JSON population engine. |
| **Choosing gemma4:31b vs gpt-oss:20b** | **Neither alone until gates pass** | 61/126 rows differ but **same failure modes**; gpt-oss ~15% faster on benchmark. Prefer **gpt-oss:20b for routing/reasoning** (evidence router) and **either for title/synopsis/context** once foreign TLF blocked and meta-narrative scrubbed. |

### Recommended hybrid pipeline (production-oriented)

1. **Deterministic:** §5–§8, §9.1–9.3 verbatim, §9.5 SoA images, §9.7 SAP lift (identity-gated), §14 inventory.  
2. **LLM:** §1 title, §2 synopsis gaps, §9.4/§10 plan extracts (with “verify” flags), §4 abbr AI fill (optional).  
3. **LLM + pre-check:** §10–§12 `build_section_contexts` with **`TOOL TLF SUBSECTION COVERAGE`** in user prompt when using `run_phase`; export contexts use merged TLF map.  
4. **LLM last:** `summarize_table` only for **identity-valid** TLFs; skip or stub foreign tables.  
5. **Optional:** Semantic **evidence_router** bundles auto-built at export (future) for §11.5 / §12 table placement.  
6. **Repair:** `csr_section_integrity` on export (unchanged).

---

## Related artifacts

| File | Contents |
| --- | --- |
| `CSR_MODEL_CONSOLIDATED_TABLE.md` | Row-level status/chars/same-preview for gemma vs gpt |
| `CSR_MODEL_CONSOLIDATED_DETAILS.md` | Verbatim diffs |
| `CSR_MODEL_CONSOLIDATED.json` | Machine-readable 126 rows |
| `COPD_mixed_package_sections_export.md` | Full export snapshot |
| `csr_subsection_tlf_coverage.py` | Deterministic TLF ↔ subsection pre-check (wired to contexts + `run_phase`) |

*Generated for approach selection — re-run `benchmark_csr_models_consolidated.py` after gate/scrub/coverage changes to refresh model columns.*
