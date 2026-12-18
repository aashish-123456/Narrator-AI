# RAPIDE-3 CSR — Section-by-section reconciliation (26 Nov 2026 vs 13 Nov 2026)

**Inputs**

| Role | File |
|------|------|
| Document A (latest, defects) | `A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cro_CSR_20261126_131420.pdf` (165 pp) |
| Document B (structural benchmark) | `A_Phase_3_Randomized_…_20261113_133744.pdf` (152 pp) |
| Source package | `A Phase 3, Randomized, Double-blind, Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf` (protocol + amendment + SAP + TLF composite) |
| ICH E3 | `E3-Structure-and-Content-of-Clinical-Study-Reports_As per FDA.pdf` |
| Template | `Clinical_Study_Report_template_Version 2.0.docx` |

**How each section should be built (tool path)**

| § | Expected source | Builder module | Export slot |
|---|-----------------|----------------|-------------|
| 1 | Protocol title page labels + `study_context` / synopsis identity | `csr_builder.build_csr_title_page` | `csr_export` §1 placeholders |
| 2 | Protocol synopsis region verbatim + planned efficacy/safety table | `csr_synopsis`, `csr_export._synopsis_*` | §2 |
| 4 | Protocol abbreviation/definition grids + TEAE | `csr_assembly.abbreviations_table` | §4 |
| 5 | Ethics committee listing (protocol) | `csr_sections_56`, `csr_export._fill_ethics_table` | §5.1 Table I + country table |
| 6 | Investigators / sites | Protocol + TLF site tables | §6 |
| 7 | Protocol Introduction (full, split 7.1/7.2) | `csr_builder` + `csr_section_integrity` | §7 |
| 8 | Synopsis “Objectives” block (not endpoints table alone) | `csr_assembly.objectives_content` | §8 |
| 9 | Protocol investigational plan + SoA image/table | `csr_builder`, `csr_section95`, `schedule_of_assessments` | §9.x |
| 10 | TLF disposition / deviations (actual N) | `csr_builder.extract_study_population` + TLF | §10 |
| 11 | TLF efficacy + protocol §11 narrative | `csr_section11` + selected TLF | §11 |
| 12 | TLF safety + protocol §12 evidence | `csr_section12_evidence`, TLF routing | §12 |
| 13–16 | Discussion, §14 index, refs, appendices | assembly + template | §13–16 |

---

## Global comparison (A vs B)

| Signal | Document A (26 Nov) | Document B (13 Nov) | Assessment |
|--------|---------------------|---------------------|------------|
| Page count | 165 | 152 | A is longer; extra TLF/summary bulk and mis-ordered blocks |
| §1 title page (p.3) | Protocol, Sponsors, Investigators `[to be entered]` | Similar gaps on some rows in B (p.4+) | **A worse on identity rows** — fix `csr_builder` (done in code; needs rebuild) |
| Section order / TOC | Major sections first detected p.19+; §11 hit p.4 (false) | Coherent block from p.10 | **A structure polluted** — duplicated or early-inserted content |
| SoA (p.125 A) | X-only cells + long bogus summary | (check B) SoA as table/image with footnotes | **CRITICAL extraction + summary** |
| Ethics/sites (p.142 A) | Lab-analyte language in ethics summary | B had fewer lab false-positives on governance tables | **Summary family bug** (fix in `csr_table_intelligence`) |
| Failed grid flag (p.114 A) | `[Table could not be extracted…]` in §14 | B: none | Partial fix working; upstream table still broken |
| Lab summary hits | Pages 53, 108–111, 142 | 66, 109–110 | Both have some lab-term summaries; A has extra ethics false positive |

---

## §1 — Title page

**Should be:** All template rows populated from protocol; protocol **PHA022121-C306** (not amendment label alone); sponsor **Pharvaris** (or as stated); report date = CSR build date; study dates = **planned** period from §9.1.1 unless actual FPI/LPO in results.

**A (p.3):** Study title, drug, indication, phase OK; **Protocol, Sponsors, Investigators, Medical Officer, Sponsor signatory, Study dates** = `[to be entered]`.

**B:** More complete on several rows but not perfect.

**Correction status:** Code — placeholder rejection + second `\_apply_deterministic_identity` pass. **Action:** Rebuild CSR and verify p.3.

---

## §2 — Synopsis

**Should be:** Table 1 = protocol synopsis **verbatim**; Table 2 = planned objectives/endpoints/safety from protocol (not generic ICH fill-only for results).

**A/B:** Wired per `CSR_CHANGES_BY_SECTION.md` (2026-11-26). Verify after rebuild that synopsis is not replaced by SAP text.

---

## §4 — Abbreviations

**Should be:** Two columns **Abbreviation | Definition** with TEAE, SAE, HAE, etc. from protocol List of Abbreviations.

**A:** Probe failures on TEAE; grid parser added (`_collect_abbreviations_from_grids`).

**Action:** Rebuild; if TEAE empty, confirm amendment LOA page extracts in protocol PDF.

---

## §5 — Ethics

**Should be:** Table I + per-country committee table; no laboratory narrative.

**A (p.142 area):** Ethics/site grid present; **summary incorrectly discusses lab parameters** (even when negating them).

**Action:** Rebuild with `summary_contradicts_family`; optional manual trim in review prompt.

---

## §8 — Study objectives

**Should be:** 8.1 / 8.2 / 8.3 bullets only; verbatim from synopsis Objectives block; objectives/endpoints **table** in §9.5 or §8 only if faithful (borderless → image).

**A (p.34+):** Section headers present; verify no flattened X-marker objective table.

---

## §9 — Investigational plan

**Should be:** §9.1 design without SoA text wall; **SoA as faithful table OR high-res image** in §9.1.1 / §9.5.1 with footnotes a.–y.; SAP concise in §9.7.1.

**A (p.125) — CRITICAL:** Schedule rendered as sparse **X / Xⁱⁱ / X (if necessary)⁰** cells plus LLM summary inventing “four rows five columns”. This is failed `find_tables` reconstruction treated as real data.

**Root cause:** `CSR_SOA_AS_TABLE=1` accepted weak `_soa_table_md` output; `summarize_table` still ran on non-faithful grid.

**Fix (implemented):** `_soa_markdown_faithful` + image fallback in `schedule_of_assessments`; no summary when SoA grid fails faithfulness check; `SUMMARY_VERSION` → 11.

---

## §10–§12 — Results sections

**Should be:** Actual TLF counts; analysis sets distinct (PEAS vs all-treated vs randomized); no SAP-as-results.

**A:** Extra length vs B; verify TLF routing (AE aggregate vs patient listings).

---

## §14 — Tables, figures, graphs

**Should be:** Index + referenced TLFs with **name → summary → table → footnotes**; no broken grids without review flag.

**A (p.114):** At least one table shows extraction failure flag (good); still need source re-extract for that TLF.

---

## Implementation queue (one-by-one)

| ID | Section | Issue | Code / action | Status |
|----|---------|-------|---------------|--------|
| C-01 | §9.5.1 / §125 | SoA X-grid + bogus summary | `_soa_markdown_faithful`, SUMMARY v11 | **DONE — rebuild** |
| C-02 | §1 | Protocol/sponsor `[to be entered]` | `csr_builder` identity pass | **DONE — rebuild** |
| C-03 | §5 / §142 | Lab language on ethics summary | `csr_table_intelligence` | **DONE — rebuild** |
| C-04 | §4 | TEAE abbreviation | `_collect_abbreviations_from_grids` | **DONE — rebuild** |
| C-05 | §14 | ICE table broken grid | Re-extract TLF + placement gate | **TODO** |
| C-06 | Global | Section order / duplication | Audit `csr_export` insert order vs 13 Nov | **TODO** |
| C-07 | §6 | Investigators | Personnel extract + TLF site table | **TODO** |
| C-08 | §10–11 | Planned vs actual N | TLF-backed population | **VERIFY** |
| C-09 | §14 | Duplicate Table S2 captions | Dedup in `csr_tlf_render_v4` / export | **TODO** |

---

## Acceptance for next build

1. §1: Protocol Number and Sponsors **not** `[to be entered]`.
2. §9.5.1 SoA: **image stack** (or full visit-column table), **no** X-only markdown table, **no** long LLM summary on broken grid.
3. Ethics table: summary **without** haemoglobin/creatinine/ALT list.
4. Page count and § order within ~±10 pp of B (152), with all major ICH sections present once.