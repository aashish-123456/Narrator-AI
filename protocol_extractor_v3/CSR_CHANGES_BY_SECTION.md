# CSR Builder — Changes by Section

A record of the fixes and features applied to the CSR build path (the **Build CSR** button →
`csr_export.fill_template` and the shared modules it calls). Organised by CSR section, then the
app/tooling changes. Each item notes the problem, the fix, and where it lives.

All changes are on the deterministic build path and were verified against the Deucrictibant
Phase 3 test document; the regression suite (`tests_regression.py`) was kept at **137/137** throughout.

---

## §5 — Ethics and Regulatory Approval

**§5.4 placeholders stopped filling (SPONSOR / EudraCT / [insert] / [regulatory authorities]).**
- Cause: a Word/pywin32 behaviour change — `f.Replacement.Text = …; f.Execute(Replace=2)` now
  reports success but does **not** replace.
- Fix: pass ReplaceWith + Replace **positionally** to `Execute(...)`. Applied to `_para_replace`,
  the doc-wide `SPONSOR` fill, `_fix_footer_template`, and `_collapse_blank_paragraphs`.
- Also fixed the footer reading "Clinical Study Report **Template**" → "Clinical Study Report".
- File: `csr_export.py` (`_para_replace`, `_fix_footer_template`).

**§5.1 Ethics committees table (Table I) layout.**
- Template Table I was `label | value | (stray empty 3rd column)`. Merged the value cell with the
  empty one row-by-row → **2 columns** at full width.
- Page break: content-dependent — a short table is kept together on one page
  (`KeepWithNext` + `KeepTogether`); a long per-country list lets the table flow naturally across
  pages (`AllowBreakAcrossPages`), instead of forcing a bad break.
- Long cell values laid out **one item per line** (`_ethics_cell_lines`, `_normalize_sec5_lines`).
- **Chairman** row now lists a named chair when the protocol states one (`_ethics_chair`), else the
  placeholder.
- **Population** fixed: the full per-country ethics-committee/IRB + approval-number list is no longer
  truncated (cap raised), and it is rendered as a **clean 3-column table after Table I**:
  `Country | Ethics Committee / IRB | Approval No.`, with a one-line lead in the Table I cell.
- Build stability: the committee table is built as an **HTML fragment and imported** (not
  `doc.Tables.Add`) to avoid a Word COM crash (`RPC_S_CALL_FAILED`).
- File: `csr_export.py` (`_fill_ethics_table`, `_parse_committee_lines`,
  `_insert_committee_table_after`); source list from `csr_sections_56.ethics_committee_table_english`.
- Status: **user-approved — do not change further unless asked.**

---

## §8 — Study Objectives

**§8 is OBJECTIVES ONLY, each point on its own line.**
- 8.1 Primary / 8.2 Secondary / 8.3 Exploratory (only when present). Endpoints are not carried
  into §8.
- Source priority (final): the objectives are lifted **verbatim from the protocol SYNOPSIS section's
  "Objectives:" block** (Primary/Secondary/Exploratory bullets, exactly as written, flat — no
  sub-category labels). Falls back to a deterministic Table-3 parser, then the LLM synopsis cells.
- This fixed the earlier "secondary objectives missing" problem — the LLM synopsis *cells* were
  dropping the Safety / PK secondary objectives; the verbatim block lift captures them all.
- Robustness: also catches objectives written on the category line ("Primary Objective: …"),
  objectives not phrased "To …", and multiple objectives under one category.
- Files: `csr_assembly.py` (`objectives_from_synopsis_section`, `parse_protocol_objectives`,
  `objectives_from_result`, `objectives_content`); `csr_hierarchical_mapper.py`
  (`merge_synopsis_objectives_markdown` — prefers the complete/verbatim source).

---

## §9.1 / §9.1.1 — Overall Study Design & Study Timing

**Flattened Schedule-of-Events text wall removed from the §9.1 narrative.**
- The Investigational-Plan lift dragged in the "Table 4: Schedule of Events" grid + abbreviations
  legend + footnotes a.–y. as a text wall. `_strip_soe_block` removes that apparatus.
- File: `csr_builder.py` (`_strip_soe_block`), wired in `csr_export.py` §9.1 block.

**SoA now shown as a real table (not stripped, not image) in §9.1 AND §9.1.1.**
- Both §9.1 Overall Study Design and §9.1.1 Study Timing render the Schedule of Assessments as a
  **table with caption + footnotes** (always, not gated). §9.2 Discussion of Study Design keeps a
  **cross-reference** (it is the rationale section, not the schedule). §9.5.1 keeps the canonical SoA.
- The SoA footnotes (Abbreviations + a.–y.) are captured in the §9.1 block and attached to the SoA
  item, so every SoA placement shows them.
- Fixed an indentation bug (IDE auto-indent) in the §9.1 `elif page.study_design.filled` branch
  where `tmp_files.append/_insert_after/placed.append` were dedented out of the branch — that
  double-inserted §9.1 when the lift was present and could `NameError` when neither branch ran.
- File: `csr_export.py` (§9.1, §9.1.1, §9.2 blocks). Note: the `_soa_duplicate_sections_enabled()`
  env gate (`CSR_SOA_DUPLICATE_SECTIONS`) no longer gates §9.1/§9.1.1 — they always show the table.

---

## §9.3 — Selection of Study Population (Inclusion / Exclusion Criteria)

**Verbatim, complete criteria.**
- 9.3.1 Inclusion and 9.3.2 Exclusion are lifted verbatim and complete (all numbered items + their
  sub-points), reflowed so each criterion is intact.
- File: `csr_builder.py` (`_extract_criteria`, `_eligibility_verbatim`, `_reflow_criteria`).

**Hierarchical indentation (alignment).**
- Each point on its own line, indented by level: `1./2.` (L0), `a./b.` (L1), `•` (L2), `−`/`-`/`o`
  (L3); OR/AND/Note/Either connectors align with the items they join.
- File: `csr_export.py` (`_criteria_html`, `_criteria_level`).

**Continuation sentence no longer orphaned.**
- A second sentence of a numbered criterion (e.g. criterion 9's "There are no contraceptive
  requirements for male participants.") now joins its criterion instead of sitting on its own line.
  Marker-less lists still keep each sentence separate.
- File: `csr_builder.py` (`_reflow_criteria`).

---

## §9 (general) — Bullet points

**Bullets render one per line (were collapsing into one continuous paragraph).**
- A block of bullets was passed whole to the renderer, which stripped only the first marker. Now each
  bullet is split onto its own line; a wrapped continuation line re-joins its bullet; an intro line
  before the first bullet stays prose.
- Covers §9.1, §9.2, §9.4, §9.5.x, §9.7.1 (SAP), §9.8 and §12.
- File: `csr_export.py` (`_split_bullets`, `_render_md_block`, `_sap_html`).

---

## §9.5.1 — Schedule of Assessments (SoA)

**SoA as a real table, with its footnotes under it.**
- Rendered as a table (not image) when the grid parses faithfully (image only as a last-resort
  fallback for a pathological grid).
- The SoA's footnotes (Abbreviations legend + lettered a.–y.) are extracted from the protocol and
  listed **under the table** as "Table footnotes:", one per line. The splitter recovers the sequence
  a,b,c,… even where the flattened text ran one footnote into the next.
- Files: `csr_assembly.py` (`schedule_of_assessments`, SoA-as-table path);
  `csr_export.py` (`_soe_footnotes_from_md`, `_soa_html`).

---

## Document-wide — Terminology

**"Not available" → "Not Applicable".**
- Two layers (both case-sensitive on the exact placeholder forms, so lowercase prose is untouched):
  the HTML sanitiser (`_sanitize_rendered_html`) for all rendered fragments, and a doc-wide Word
  find/replace at the end of `fill_template`.
- File: `csr_export.py`.

---

## App / tooling (not a CSR section)

**Startup and screen-load speed.**
- Sidebar no longer runs an 8-second Ollama probe on every render (`vision_available()` reads
  settings directly; cached). File: `pip_bridge.py`, `pdf_extractor_ui.py`.
- Library landing no longer re-parses every saved PDF on each boot: a light scan (no `find_tables`)
  + an on-disk verdict cache (`var-v2/lib_type_cache.json`) — ~122 s → ~0.7 s on a warm boot.
  File: `pip_bridge.py` (`_effective_doc_type`, `_lib_cache`), `doc_identifier.py` (page/table caps).
- `init_db()` guarded to run once per process. File: `pip_bridge.py` (`_ensure_db`).

**Intake / uploads.**
- Per-file upload classification is deterministic-first (no blocking per-file LLM call).
  File: `pdf_extractor_ui.py` (`_classify_upload`).
- Default 200 MB upload cap raised to 2 GB. File: `run_v2.cmd` (`--server.maxUploadSize=2048`).

**Build stability.**
- §5.1 committee table built via HTML import instead of `doc.Tables.Add` to avoid a Word COM crash
  (`RPC_S_CALL_FAILED`). File: `csr_export.py` (`_insert_committee_table_after`).
- Known recovery step: if a build crashes Word, close any leftover WINWORD / dismiss the
  Document-Recovery pane before rebuilding.

---

## Build performance

**The slow part was document EXTRACTION, not CSR assembly.** Timing of a full build: total ~96 min,
of which `extract_package` (vision extraction) = **95 min** and the CSR assembly = **54 s**.
Extraction read every table/figure/diagram with a ~31B gemma vision model **one call at a time**.

**Fix:** the per-region vision calls now run **concurrently (bounded)**. Added `gather_regions()` +
`vision_concurrency()` (env `PIP_VISION_CONCURRENCY`, default 6) and parallelized the vision agents:
`VisualExtractor` (figures), `DiagramInterpreter` (diagrams), `TableIntelligence` (ruled tables +
vision escalation) and its `_recover_borderless` (borderless/TLF tables). Expected ~95 min → ~15 min.
- Files: `pip-platform/apps/api/pip_api/agents/base.py`, `visual.py`, `textable.py` (the extraction
  backend — outside `protocol_extractor_v2/`).
- Tuning: lower `PIP_VISION_CONCURRENCY` to 3–4 if the hosted model pool rate-limits (429s) and
  coverage drops; set to 1 to restore the old serial behaviour.

## 2026-11-26 session — additional fixes

**Build crash fixed: `NameError: _trim_summary_redundancy is not defined`.**
- `csr_tlf_render_v4.render_table_block_v4` had a DUPLICATED/spliced body (two merged copies; the
  newer called a helper that was never defined) — crashed every build. Collapsed to one clean body
  and defined `_trim_summary_redundancy` (strips a leading echo of the caption / "Table N:" from the
  summary, since the caption already prints as the bold title). File: `csr_tlf_render_v4.py`.

**Tables that fail extraction no longer print as "col2 X col3 X …" garbage with a bogus summary.**
- A header-only grid, or one with generic `col1|col2|…` placeholder headers, is a FAILED extraction.
  `summarize_table` now emits NO summary for it (was writing "the table contains N columns but no
  data rows …"), and the v4 renderer replaces the broken grid with a clear review flag
  (`[Table could not be extracted … re-extract]`). Real tables (SoA, demographics) are unaffected.
- Files: `csr_assembly.py` (`_grid_is_degenerate`, `summarize_table`), `csr_tlf_render_v4.py`.
- Root extraction fix for a specific SoA still needs the live grid; this stops the garbage output.

**List-of-Tables / TOC line can no longer be used as a table caption.**
- `is_valid_table_caption` rejects a caption ending in dotted leaders + a page number
  ("Table 6: … ............ 59"). File: `csr_assembly.py`.

**§2 Synopsis taken AS A WHOLE verbatim from the protocol.**
- When label parsing finds < 4 rows, the whole protocol synopsis region is reproduced verbatim
  (bounded), instead of falling back to the ICH field-fill form. Region end-boundary made robust.
- Files: `csr_export.py` (`_synopsis_verbatim_html`), `csr_synopsis.py` (`_synopsis_region_text`).

**§4 Abbreviations: AI-supplied full form grounded (TEAE etc.).**
- The model's expansion is kept only if it genuinely expands the acronym (initials in order); a
  leading echo of the key is stripped; junk is dropped to empty. File: `csr_assembly.py`
  (`_abbr_ai_fill_map`).

**Figures EMBED in the .docx (no longer blank out).**
- Linked pictures (`r:link` to temp PNGs) are embedded (`SavePictureWithDocument=True` + `BreakLink`)
  before save, so figures survive temp cleanup. Figure captions also strip a doubled `Figure N:`
  prefix and running-header/footer artifacts. Files: `csr_export.py`, `csr_figures.py`.

**§9.1 duplication fixed (9.1(a)…(ae) → 9.1(a)…(s)).**
- Same de-indent corruption as §9.1.1: the insert/append trio was dedented out of the
  `elif page.study_design.filled` branch → double-insert. Verified: bad build had exactly 2× the
  content. File: `csr_export.py`.

**One left edge for everything (alignment).**
- `_align_left_edge` (final pass before save) pulls every heading, nested sub-heading, paragraph,
  table title/summary/caption/footnote AND every table to the left text margin; keeps bullet + TOC
  indents. File: `csr_export.py`.

**Table summaries describe purpose + the table's own numbers (v9).**
- `summarize_table` prompt now requires opening with the table's purpose and citing its headline
  numbers (counts, %, group comparison, effect estimates + CIs); `SUMMARY_VERSION` 8→9 so cached
  summaries regenerate. Figure explanations already read the image for axes/values. File:
  `csr_assembly.py`.

---

## Notes

- All of the above are on the shared `fill_template` build path, so they apply to the app's
  **Build CSR** button.
- Visible table rule applied throughout: **name/title → table → caption → footnotes**, as a real
  table (not an image) wherever the grid can be parsed faithfully.
- If a previously-fixed item reappears, check whether a newer revised copy of the file reverted it,
  then re-apply from here.

## 2026-11-26 — doc-wide **bold** net + interpreter note
- `_docwide_text_fixup` (csr_export.py): added a final doc-wide pass that converts any surviving
  markdown `**bold**` into a REAL Word bold run (Word wildcard `\*\*([!\*]@)\*\*` → `\1` with
  Replacement.Font.Bold), then strips orphan `**` markers. This is belt-and-suspenders behind the
  four existing HTML-path converters (cell L144, `_md` L747, escape helper L1096, and the
  `_sanitize_rendered_html` net L1555) — it catches `**` set as a plain Word run that never passed
  through the HTML sanitizer. Closes the BAD-vs-GOOD divergence (11 `**` leaks in the 25 Nov build
  vs 2 in the 13 Nov reference); the leaks were the reverted copy lacking the HTML-path converters.
- The other scan divergences (1 running-header-as-caption, 1 no-data-rows summary) are already
  covered by current code: `FigureItem.caption` guard + `is_valid_table_caption` TOC/leak guards +
  `_LEAK_PATTERNS` running-header strip; and `_grid_is_degenerate` + `summarize_table` early-return.
- TEST/ENV TRAP: run the suite with the APP interpreter, not `.venv-1`. `.venv-1` has a broken
  Pillow 12.3.0 (`SystemError: module PIL._imaging uses unknown slot ID 85` — ABI mismatch), which
  fails 17 image-touching tests spuriously. Correct run:
  `UVPY=...\uv\python\cpython-3.12-...\python.exe` with
  `PYTHONPATH=...\AI-Tool-Stack\venv\Lib\site-packages` (Pillow 12.2.0, healthy) — 165 pass.

## 2026-11-26 — blank-summary warning accuracy + stronger retry
- `_build_csr_content` warning (pdf_extractor_ui.py ~L2122): the "N of M TLF tables have empty LLM
  summaries — fix API credits" warning now counts ONLY tables that should have a summary (a real,
  parseable grid). Degenerate grids have their summary suppressed BY DESIGN (they render as a
  "[Table could not be extracted…]" placeholder, not a summarized table), so counting them as failed
  LLM summaries was a false alarm that misdirected the user to "fix API credits." Degenerate blanks
  now log an INFO line instead; the ⚠️ warning fires only for genuine API failures.
- Summary retry pass (pdf_extractor_ui.py ~L1921): now SKIPS degenerate grids (re-calling them burns
  an API call and always returns "") and gives each genuine blank TWO serial attempts with a 1.5 s
  backoff, so a transient rate-limit during the parallel burst resolves in one build.
- Confirmed fast/draft mode is NOT forced: run_v2.cmd sets no CSR_FAST_BUILD / CSR_SKIP_TABLE_SUMMARY,
  and the UI summary path always attempts summaries. So a surviving ⚠️ warning after rebuild = genuine
  OpenRouter credits/rate-limit, not a mode flag.

## 2026-11-26 — NVIDIA for all builds + title page no-blank-rows (synopsis already 2-table)
- PROVIDER (run_v2.cmd): active build switched OpenRouter → NVIDIA. CSR_LLM_PROVIDER=nvidia,
  NVIDIA_MODEL=nvidia/nemotron-3.5-super-vl-120b-a12b (both also in .env; the launcher no longer
  overrides .env to openrouter). Verified LIVE: the provider (_openai_complete) already sends
  enable_thinking=False + max_tokens>=6144 for integrate.api.nvidia.com, so nemotron (a reasoning
  model) returns clean JSON content with 0 reasoning-token waste (~18 s/call). Concurrency lowered to
  6 table / 3 figure / 6 LLM for the free tier; the summary retry (1.5 s backoff + 2nd attempt)
  absorbs transient 429s. OpenRouter block kept commented for one-line rollback.
- §1 TITLE PAGE (csr_builder._apply_deterministic_identity): the page now leaves NO row as a bare
  "[to be entered]". date_of_report auto-fills with the CSR generation date (that IS a report date);
  study_dates fills from the protocol's PLANNED Study Duration/Timing (_extract_study_timing), clearly
  labelled as planned. Actual first/last-patient dates are still NEVER invented — if the protocol
  states no planned period, study_dates stays labelled for the writer. gcp_statement was already
  seeded; the 10 protocol fields are LLM+metadata driven.
- §2 SYNOPSIS (already implemented, verified wired end-to-end, no change needed): Table 1 =
  _synopsis_verbatim_html = the protocol's OWN synopsis table AS-IS (CSR_SYNOPSIS_VERBATIM_TABLE=1,
  ICH-form fallback only when absent). Table 2 = _synopsis_summary_conclusions_html = content SEARCHED
  from the protocol via extract_synopsis_summary_from_protocol (planned efficacy/safety; actual
  results/conclusion = [to be entered]). Both source from syn.verbatim_region (csr_synopsis.py:1691).

## 2026-11-27 — Phase 38 Table Intelligence Contract + population/attacks + SAP-version
- `csr_table_intelligence.py` extended (additive): `AnalysisPopulation` (PEAS/SEAS/PPAS/Safety/PK/FAS/
  ITT/Randomized/Enrolled) + `detect_analysis_population`; `CountUnit` (participants/treated_attacks/
  events/sites) + `detect_count_unit`; `population_prompt_clause`; `summary_misstates_population`
  post-check; `TableContract` + `build_contract` + `make_table_id` (stable source_component_id+caption
  +grid association key per spec §5.4).
- `classify_table_family` refined: an endpoint table that ALSO carries an analysis set (PEAS/…) or
  result markers (hazard ratio / 95% CI / p-value / placebo) now classifies as EFFICACY_RESULTS (routes
  to §11.4/§11.5), not OBJECTIVES_ENDPOINTS — so a results table is no longer treated as a definitions table.
- `csr_assembly.summarize_table`: detects population + unit, injects `population_prompt_clause` into the
  prompt (state the set; attacks are not participants), and adds `summary_misstates_population` to BOTH
  post-checks → a summary that calls a PEAS result a 'safety set' result is rejected (SUMMARY_INCOMPLETE).
- NEW `csr_version_reconcile.py`: deterministic SAP-vs-protocol amendment reconciliation (RAPIDe-3: SAP
  cites Amendment 4 / 15 Jan; protocol is 4.1 / 17 Jan) → MATCH/MISMATCH/UNKNOWN + a review note; invents nothing.
- Tests: `tests_phase38_table_summary.py` +10 (population, attacks, contract id, SAP version). Suite 182 pass
  (165 regression + 17 Phase 38) on the app interpreter.
- STILL PENDING (needs the '(4)' source file + a full build to verify): §10 planned->ACTUAL disposition
  synthesis from routed TLF tables; S1–S11 explicit section routing with population checks; wiring the
  TableContract/population into the §11/§12 ROUTERS (not just summaries); surfacing the version-reconcile
  warning in the build/UI. These are behavioral/rendering changes, not verifiable without the package + build.

## 2026-11-27 — Phase 38 Stage B: composite source decomposed + version-reconcile hardened
- Composite Document C verified = on-disk "...Deucrictibant.pdf" (267 pages, sha256 e9dbe02e), matching
  the pasted "(4)" content. Four components at clean boundaries (physical pages): Lancet supplementary
  appendix 1-36 (results publication, S1-S11 + figures S1-S4), Protocol v1.0 37-117, Protocol Amendment
  4.1 (17 Jan 2025) 118-209, SAP v1.0 (23 Sep 2025) 211-267. Recorded in phase38_audit/
  SOURCE_COMPONENT_REGISTER.csv + S1_S11_ROUTING_MAP.csv + VERSION_RECONCILIATION.txt.
- csr_version_reconcile.py HARDENED against real documents: now reads the DOCUMENT'S OWN amendment
  self-identifier (most-frequent "Protocol Amendment X.Y" running header) instead of a one-off
  amendment-history row; ties the date to that specific amendment across a short cross-line span (table
  cells); and reads the SAP's DECLARED basis date ("...amendment 4, dated 15 January 2025") rather than
  the SAP's own issue date. Verified live on the composite: protocol Amendment 4.1 (17 Jan 2025) vs SAP
  basis Amendment 4 (15 Jan 2025) => MISMATCH. 163 tests pass.
- VERSION findings flagged for the CSR: (1) SAP written against Amendment 4, but applicable protocol is
  4.1 (adds HAE type 3; adult-only laryngeal) -> reconcile before trusting SAP for 4.1-changed items;
  (2) SEAS naming drift ("Sensitivity" v1.0 -> "Supportive" 4.1/SAP) -> use "Supportive"; (3) secondary-
  endpoint ORDER reordered in 4.1 -> §8 must use the applicable order.

---

## Phase 38 — §11 appendix S-table wiring (S1–S11 precise placement)

**Problem.** The published supplementary appendix (Table S1 … Table S11) is a RESULTS source in the
composite input. The §11 placer (`csr_section11.tlf_home_subsection`) had only a generic
`Table S\d+` fallback that dumped EVERY S-table into §11.5 (efficacy results) — so PEAS baseline
(S3) and attack-baseline (S5) did not reach §11.2, capsule/rescue compliance (S6) did not reach
§11.3, and §10/§12 S-tables leaked in (S4 "Important protocol deviations" was mis-placed in §11.5).

**Fix.** Added an explicit-id S-table override at the top of `tlf_home_subsection`
(`_s_table_section11_leaf`, backed by the new `csr_s_table_router`):
- S3, S5 → §11.2 (demographics / attack-baseline, PEAS participants vs TREATED ATTACKS tagged)
- S6 → §11.3 (treatment compliance — capsule/rescue counts are ATTACKS)
- S7, S8, S9, S10 → §11.5 efficacy results. NOTE: the router labels these "11.4" (ICH-E3 /
  user-spec numbering where 11.4 = efficacy results); this tool numbers §11.4 = study DURATION and
  §11.5 = efficacy results, so `_S_DEST_TO_S11_LEAF` maps router-"11.4" → tool-"11.5".
- S1 (endpoint DEFINITIONS), S2 (country distribution), S4 (deviations), S11 (AEs) → excluded from
  §11 ("" → None), so the §10/§12 routers place them instead.
- Explicit `Table S<n>` id only (never keyword), so a real sponsor TLF (numbered 14.x) is never
  hijacked. Additive + graceful (try/except); non-S tables fall through to the unchanged family routing.

**§10 / §12 — no change needed (verified).**
- §10.2: S4 "Important protocol deviations" already routes via `_SEC10_TABLE_NAME_RE` (csr_export).
- §10.1: S2 "Participant location by country" is DELIBERATELY kept out of §10.1 by the existing
  `_SEC10_10_1_EXCLUDE` (country/site distribution ≠ disposition). The S-table map note now records
  this reconciliation rather than forcing S2 into §10.1.
- §12.2: S11 "Adverse events within 3 days (safety analysis set)" is already caught by the existing
  `_AE_GATE_RE` and routed into §12.2.

**New engine modules / tests (all deterministic, no LLM/network):**
- `csr_s_table_router.py` — S1–S11 router: destination + verified AnalysisPopulation + CountUnit
  (participants vs treated-attacks) + data_class + `SOURCE_PUBLICATION` provenance (user rule 9).
- `csr_table_intelligence.build_contract` — now populates `TableContract.destination_section` and
  overrides population/count_unit from the router when an S-table matches.
- Tests: `tests_phase38_s_table_routing.py` (router, 9) + `tests_phase38_s11_wiring.py` (§11
  placement, 4). Regression set 195/195 (191 prior + 4).

**Honest boundary.** Full planned→actual §10/§11/§12 synthesis and the rendered CSR verified against
the 13 Nov reference still require a full ~70-min build; this change is the deterministic routing
layer, verified by unit tests, not an end-to-end build verification.
