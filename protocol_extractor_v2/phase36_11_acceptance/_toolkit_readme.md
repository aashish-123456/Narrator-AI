# CSR Population Rulebook & Reference Engine (Zuality CSR Template v2.0)

Generic, study-agnostic rules that tell the CSR tool **which content belongs in each section,
subsection and sub-subsection** of the template, and **where to find it** in the protocol, the SAP
and the TLFs. A reference engine implements the rules end-to-end. A worked example (MED1-202201 / CADLY II)
shows the output.

## Package contents

| File | Purpose |
|---|---|
| `csr_rulebook.json` | **The configuration your tool loads.** 79 template sections × source pulls, 22 TLF categories, 12 global rules, 6 LLM prompts, study-metadata schema |
| `build_rulebook.py` | Source of the rulebook (edit here, regenerate JSON) |
| `CSR_Section_Source_Matrix.xlsx` | Same rulebook as a review matrix for medical writers/biostats (one row per section) |
| `csr_engine.py` | Reference engine: ingest → split → segment → resolve → compose → render → trace |
| `CSR_Master_Prompt.md` | Master prompt set (system prompt, per-section task prompt, table-summary / introduction / synopsis / Section 14 prompts, full section specs) — generated from the rulebook by `build_master_prompt.py` |
| `tlf_layout.py` | Column-position TLF parser for PDF layouts; production should ingest RTF/datasets into the `--tlf-structured` JSON |
| `csr_qc.py` | Automated QC checks (tense, artefacts, arm labels, number traceability, results gating, gap inventory) |
| `studies/MED1-202201/` | Worked example: LLM-step outputs, derived values, generated CSR, trace log, population plan, QC report |

## Why the current draft fails, and the rule that fixes each failure

| Observed in `MED1-202201_draft_csr` | Root cause | Rule |
|---|---|---|
| Protocol AE/SAE definitions and causality scale pasted into 12.2.x–12.4 | Keyword retrieval with no notion of *methods* vs *results* sections | **G1 section-class gating**: RESULTS sections accept TLF only |
| Whole SAP (title page, approval block, TOC, page headers) dumped into 9.7.1 | Chapter-level extraction, no cleaning | **G4** minimal block + header/footer stripping; 9.7.1 has a fixed sub-label structure and 700-word cap |
| "will be analysed", "must", "should" throughout (185 occurrences) | No tense conversion | **G3** tense rules |
| Synopsis "Duration of treatment" filled with the SoA grid; "Methodology" = "Trial Objectives" | Synopsis built from raw protocol | **G11** synopsis generated last, from the finished body |
| Disposition/demographics shells left with "injection", "Height/BMI" rows; zeros in deviations | Template shells treated as fixed | **G8** shell adaptation; never pre-fill zeros |
| TLFs ignored (0 TLF citations, 0 results numbers) | No TLF classifier | **TLF taxonomy** + `tlf_categories` per section |
| "No directly matching source evidence was identified" | No gap model | **G7**: explicit `[DATA REQUIRED — what, from where]` |

Measured on the same inputs: existing draft vs rulebook output → future/modal verbs 185 → 0; header artefacts 38 → 0;
definitional text in results 8 → 0; TLF citations in results 0 → 37; n/N results values 0 → 42.

## Display and completeness rules (v1.1)

* **G13 Table/figure display**: every table or figure renders as TITLE → 10–15-line contextual SUMMARY → TABLE → CAPTION (footnotes, abbreviations, source). Abbreviation lists are exempt.
* **G14 Full introduction**: Section 7 = the protocol Introduction verbatim (lead, background, rationale, benefit–risk), split 7.1/7.2 at the first paragraph about the product/pilot/this study; quotations never tense-shifted.
* **G15 Section 14 completeness**: every TLF in the package, ICH-numbered 14.1–14.4, preceded by an index; absence of figures is stated.

## How the rules work

Each section in `csr_rulebook.json` has:

```json
{ "id": "9.4.3", "template_heading": "METHOD OF ASSIGNING PATIENTS TO TREATMENT GROUPS",
  "content_class": "METHODS", "ich_e3": "9.4.3",
  "purpose": "Randomisation method, ratio, stratification factors, system, ...",
  "sources": [{ "doc": "PROTOCOL", "headings": ["randomi[sz]ation", "treatment assignment", "allocation"],
                "m11_hint": "6.6", "keywords": ["ratio","stratif","minimi"], "extract": "tense_shift", "priority": 1 }],
  "prohibited_sources": [], "tlf_categories": [], "template_objects": [], "output": {...},
  "fallback": "...", "qc": ["stratification factors identical to 9.7.1 primary-model covariates"] }
```

* **Locators are semantic, not positional.** Heading regex alternatives work for legacy, TransCelerate CPT and ICH M11
  protocols; `exclude_headings` stops false hits (e.g. "Trial site **file**" for 9.1.2); `keywords` rank paragraphs.
* **Content classes** decide which sources are even allowed: ADMIN, BOILERPLATE, METHODS, RESULTS, SYNTHESIS, CONDUCT, INDEX.
* **Source precedence (G2)**: final SAP > latest protocol amendment > protocol synopsis for analysis definitions; TLF wins for numbers;
  SAP-vs-protocol differences go to 9.8.
* **CONDUCT** = facts no protocol/SAP contains (ethics approvals, actual FPFV/LPLV, enrolling sites, amendments, deviations, audits).
  Supply them as `study_metadata` (schema in the rulebook); otherwise the tool flags them.
* **TLF taxonomy** classifies every table/figure/listing by title (multi-pattern, ordered so "ADR by centre" → SUBGROUP, not PRIMARY)
  and routes it to CSR sections.

## Wiring it into your tool

1. **Ingest & segment**: PDF/DOCX → pages → strip running headers (lines repeating on ≥40% of pages + regex list) → numbered-heading
   tree with sequence validation (rejects table rows like "2  One or two episodes…") → detect embedded SAP title page.
   For DOCX sources use Word heading styles directly.
2. **Resolve**: for each section run its pulls → `population_plan.json` (section → ranked source blocks with page refs, missing TLF categories).
   This is the step that makes "what goes where" deterministic and auditable.
3. **Compose**: deterministic modes (`verbatim_list`, `exact_value`, `table_rebuild`, `one_line_pointer`, `tense_shift`) run in code;
   sections flagged `output.llm` call your LLM with the section's `prompt_id` + only that section's resolved blocks
   (never the whole document — this is what prevents cross-section leakage).
4. **Render**: insert under the matched template heading; fill or rebuild shell tables; delete untrue boilerplate; refresh TOC.
5. **QC & trace**: run `csr_qc.py`; export trace CSV (section, source, page, mode) for medical-writer review.

```bash
python build_rulebook.py
python csr_engine.py --rulebook csr_rulebook.json --template template.docx \
  --protocol protocol.pdf [--sap sap.pdf] --tlf tlfs.pdf [--metadata study.json] \
  --llm-outputs llm_outputs.json --out out --name CSR
python csr_qc.py --csr out/CSR.docx --rulebook csr_rulebook.json --tlf tlfs.pdf --out out/qc.json
```

In the worked example the LLM step was performed by Claude from the engine's resolved blocks
(`studies/MED1-202201/llm_outputs.py`); in production replace that file with your LLM call per section.

## Competitor benchmark (what to match)

| Capability | Clinion CSR Automation | Yseop Copilot | Certara CoAuthor | Narrativa / TriloDocs | TransCelerate CPT/SAP/CSR | **This rulebook** |
|---|---|---|---|---|---|---|
| Ingest protocol + SAP + TLF | Yes ("intelligent mapping") | Structured + narrative sources | User-permitted sources | TLF-focused (TriloDocs: TFL+SAP+protocol) | Template reuse | Yes, incl. embedded SAP detection |
| Section-level mapping | AI maps content to sections; manual override | Locked sections, reuse in Word/Vault | Structured content reuse | Not public | Mapped CPT↔SAP↔CSR headings, eTemplate variable reuse map | Explicit per-section locators, gating, precedence |
| Methods vs results separation | Not described | Data-to-text for results | Not described | Data-to-text for TLFs | Template structure | **Hard rule G1** |
| Number traceability | Not described | "Full traceability" | Source panel | Traces data points to sources | n/a | Trace CSV + QC4 numeric check |
| Gap handling | Human review/regenerate | Conflicts flagged | Review | Unresolved issues flagged | n/a | `[DATA REQUIRED — what/where]` inventory |
| Custom template | Yes (ICH E3 default + upload) | Automation packs | Templates | n/a | Is the template | Your template v2.0, heading-matched |

Gaps to close next to reach parity: section status/version history and reviewer approval workflow (Clinion, CoAuthor);
source-change re-validation — re-run resolve when a TLF/SAP version changes and diff affected sections (Yseop);
Word add-in authoring (CoAuthor); patient narratives from listings (Narrativa).
