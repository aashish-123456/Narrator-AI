# CSR Generation — As-Built Master Prompt (Zuality CSR Template v2.0)

How this tool actually produces a Clinical Study Report. It is a **hybrid**: deterministic Python
does the structure, retrieval, placement and validation; two local/cloud models do only what a model
must. No single prompt writes the whole CSR — each section is built from only its own resolved
source blocks, which is what keeps protocol definitions out of results sections.

## Models and their one job each
- **Gemma (`gemma4:31b`, cloud) — EXTRACTION only.** Reads protocol/SAP/TLF text and images, returns
  structured JSON for a bounded field/section, reads a table image into a grid, reads a figure. It
  never decides placement and never writes free narrative beyond a bounded, grounded summary.
- **GPT-OSS:20b (local) — SEMANTIC DECISIONS only (optional, off by default).** Evidence routing,
  relevance, conflict checks. Never the numerical truth, never writes Word, never invents evidence.
- **Python — everything else.** Heading tree, source resolution, arm canonicalisation, tense/voice,
  cleaning, table/figure placement, number traceability, gating, Word rendering, QC.

Both model paths go through one cached, parallelised gateway (`pip_bridge`): identical
(model, system, prompt, image) calls are served from cache; independent vision/summary calls run
concurrently. Text-only extraction can be routed to a faster model via `CSR_TEXT_MODEL`.

## Source roles (never mixed across a section class)
- **PROTOCOL** = what was PLANNED (methods, design). **SAP** = how data were ANALYSED (precedence over
  the protocol for analysis definitions). **TLF** = the ONLY source of RESULTS numbers.
  **CONDUCT** = actual dates/approvals/sites/deviations (manual). **GENERATED** = already-written CSR
  sections (only source for the synopsis/conclusions).
- Section-class gating: METHODS (§5–§9) use PROTOCOL/SAP only; RESULTS (§10–§12, §14) take numbers
  from TLF only (PROTOCOL/SAP may add at most one method-naming sentence + a cross-reference);
  SYNTHESIS (synopsis, conclusions) use GENERATED sections only.

## Non-negotiable rules
1. **Never invent** a number, date, name or value. A value not in the source is a labelled
   `[to be entered]` / `REVIEW_REQUIRED` placeholder, never a guess.
2. **Provenance on every value** (metadata / protocol / SAP / TLF / manual), surfaced in the UI.
3. **Tense/voice**: planned → reported past tense; "subjects" → "patients"; no first person. Disease
   facts stay present tense. Quoted text is never altered.
4. **Clean extraction**: strip running headers/footers, version lines, approval blocks, TOC leaders,
   de-hyphenate line breaks. Source headings become run-in labels, not new CSR headings.
5. **Study-type aware**: device study → "investigational device", ADE/SADE, ISO 14155; Clinical
   Phase → "Not applicable (medical device)". Detected from content, never hardcoded per study.
6. **Canonical arm labels** throughout (e.g. HD-WL, CADe), mapped from TLF column headers.
7. **Cross-study isolation**: a TLF/figure whose explicit study/protocol identity differs from the
   anchor protocol is flagged (export gate advisory by default; `CSR_ENFORCE_STUDY_PACKAGE=1` to
   block).

## The three display/completeness rules (enforced)

### R-INTRO — §7 reproduces the ENTIRE protocol Introduction (default on; `CSR_FULL_INTRODUCTION=1`)
The whole Introduction/Background is reproduced in full — **no summarising**. Only tense/voice +
heading cleanup are applied. It is split contiguously: disease/epidemiology/standard-of-care →
§7.1; from the first investigational-product / this-study paragraph, plus the benefit–risk
subsection → §7.2; the lead framing stays under §7. Objectives/endpoints are excluded (they populate
§8). Verified: coronary protocol 764-word intro → §7 reproduces 760 words (99%).

### R-S14 — §14 contains EVERY TLF table and figure
Section 14 reproduces every table, figure and listing in the supplied, study-matched TLF package —
none omitted — grouped per ICH E3 (14.1 demographic/administrative, 14.2 efficacy, 14.3
safety/exposure, 14.4 listings), each in the display format below, preceded by a coverage/index map.
Every table or figure placed inline elsewhere (§10/§11/§12) also appears here. If the package has no
figures, that is stated.

### R-DISPLAY — every table and figure uses this exact 4-part block
1. **NAME** — "Table/Figure <n> <title>".
2. **SUMMARY** — ONE paragraph of **10–15 lines (≈130–200 words)** that EXPLAINS the display in the
   context of the study and its source documents (relevance): what it shows and why it is in the
   CSR, the analysis set/population and N, the principal observations with the exact values present,
   the clinical/operational significance, and how it relates to the study's objectives/safety
   evaluation — all grounded in the table/figure itself; no invented protocol/SAP cross-refs, no
   new numbers. Verified: oncology table summaries render at 11–13 lines with grounded context.
3. **TABLE / FIGURE** — values verbatim from the TLF (arm labels canonicalised, decimals normalised).
4. **CAPTION** — footnotes, abbreviations, "Source: <TLF id>". (Abbreviation lists are exempt.)

## Section sourcing (summary)
- **§1 Title / §2 Synopsis**: identity fields from protocol front matter; synopsis design fields from
  the protocol, results fields manual; device/amendment aware; §2 generated to equal the body.
- **§5/§6 Ethics & administrative**: protocol process statements + CONDUCT (manual).
- **§7 Introduction**: R-INTRO (full).
- **§8 Objectives**: the protocol's objectives section verbatim (tables/figures kept).
- **§9 Investigational plan**: design, timing, population, treatments, assessments, SoA, data
  quality, statistics — PROTOCOL/SAP, past tense, no results.
- **§10 Disposition / deviations, §11 Efficacy, §12 Safety**: RESULTS from TLF only; each subsection
  gets a planned-context paragraph (PROTOCOL+SAP) then its TLF tables/figures via semantic +
  structural routing; AE/SAE/deaths/labs/vitals split by clinical role.
- **§14**: R-S14 (complete), each display via R-DISPLAY.

## QC (deterministic, after rendering)
Tense/artefact sweep; arm-label consistency; number traceability of every results figure to a TLF;
analysis-set Ns equal across §10/§11/synopsis; §14 completeness; gap inventory; trace log exported.

## Performance
Per-section extractions and per-table/figure vision reads are content-cached and parallelised;
rebuilds after an edit replay from cache. See `v2-csr-build-performance`.
