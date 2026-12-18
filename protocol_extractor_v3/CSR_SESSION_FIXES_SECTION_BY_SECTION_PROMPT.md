# CSR SESSION FIXES — SECTION-BY-SECTION (Copy-Ready Prompt)

Use this as a **governing repair and population prompt** for the Clinical Study Report (ICH E3). It records the fixes implemented in the CSR Composer build + Word export path for this project. Rules are **study-agnostic** unless a field names a concrete source (Protocol, SAP, TLF, trial records). Supplements `CSR_SECTION_REPAIR_PROMPT.md`, `CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT.md`, and `GENERIC_CSR_POPULATION_ENGINE_PROMPT.md`.

---

## ROLE

You are a CSR population and repair engine. Given the CSR template, Protocol (± SAP, TLF), and any reviewer manual text, populate or correct **each subsection** below. Content must match the **anchor study identity** (protocol number, sponsor, product, indication). Remove foreign-study material entirely.

**Placeholder grammar (one of):**

- `[to be entered — <what> from <where>]`
- `[not available — pending <source>]`
- `[DATA REQUIRED — <what>, <from where>]` (title/synopsis conduct fields)

**Never in CSR body text:** pipeline IDs (`tlf_*`), build status, template guidance questions, meta-narrative (“this subsection evaluates…”), shredded OCR table rows, internal export notes.

---

## §1 TITLE PAGE & §2 SYNOPSIS

### Fixes applied

| Field / issue | Rule |
|---------------|------|
| Protocol / study number | Use the **protocol identifier** from the protocol title page (e.g. `PHA…`, `208657/…`, `…-C306`). **Never** use amendment labels alone as the study number (`amendment 4.1` alone is rejected). |
| Registry IDs | **NCT / EudraCT / IND / etc.** live in their own fields or synopsis rows — **never concatenated** onto the protocol number line. |
| Protocol date vs CSR date | **Approval / version date** on the protocol cover → protocol identity. **CSR issue date** → conduct metadata or placeholder — do not invent. |
| Sponsor signatory date | If the PDF says the signed page is separate → `[DATA REQUIRED — sponsor signatory date]`; do not guess. |
| Synopsis | LLM fill when hybrid LLM is up; deterministic/metadata always. Gating: no conduct results without TLF. |
| Study period | Pull from cover + synopsis; do not merge planned methodology with observed conduct. |

### Expected behaviour

- §1/§2 build uses `use_llm=True` in Composer when the LLM check passes.
- Empty conduct-only fields stay placeholders — **never invented**.

---

## §4 LIST OF ABBREVIATIONS

- Scan all uploaded package documents; dedupe; no foreign-study abbreviations.
- Table format per template; no internal IDs in cells.

---

## §5 ETHICS AND REGULATORY APPROVAL

### Fixes applied

| Subsection | Rule |
|------------|------|
| **5.1** | EC/IRB process only (submission, approval before start, amendments, ongoing oversight). End with Table I placeholder if site dates missing. |
| **5.2** | **2–4 sentences**: Declaration of Helsinki / ICH-GCP / applicable law. **Zero overlap** with 5.1 sentences. |
| **5.3** | Consent process prose only. **Strip SoA / consent-matrix OCR shards** (`Informed Consent X`, visit-column soups, `\| X \| \| \|`). |
| **5.4** | Regulatory identifiers labeled; gated without eTMF. |
| **Dedup** | §5.1 and §5.2 sentence-level dedupe at build (`csr_section_integrity`). |

---

## §6 INVESTIGATORS AND ADMINISTRATIVE STRUCTURE

- Personnel from title page + protocol signatory blocks when present.
- Multicentre: investigator row may point to **§9.1.2** site roster when roster exists.
- Signature pages: reviewer data or placeholder.

---

## §7 INTRODUCTION (7.1 / 7.2)

### Fixes applied

| Issue | Rule |
|-------|------|
| Source order | **7.1 Therapeutic area first**, then **7.2 Rationale** — not “Background” before “Rationale” in source order. |
| Classification | Disease / epidemiology / treatment landscape → **7.1**. Product, mechanism, prior studies, why this trial → **7.2**. |
| Headings | Template titles with CSR numbers; strip erroneous auto-numbers like `7.0.1`; remove `[THERAPEUTIC AREA]` bracket placeholder in export. |
| Duplication | When 7.1 and 7.2 are populated from split, **do not** also dump full §7 parent body (`csr_section_integrity` / export skip). |
| Provenance tags | No inline “[Background p.15]” tags in final text. |

---

## §8 STUDY OBJECTIVES (incl. 8.1)

### Fixes applied

| Issue | Rule |
|-------|------|
| Table form | **Labeled lists**, not two-column Objective\|Endpoint tables with fragments. |
| Orphans | Trim dangling “Primary Objective” / “Secondary Objective” headings with no body. |
| Numbering | Primary → secondary → PK sub-study clearly labeled; endpoints verbatim from protocol. |

---

## §9 INVESTIGATIONAL PLAN

### §9.1 Overall study design / §9.1.1 Study timing

- **9.1**: Full study design lift (semantic patterns: study design, experimental design).
- **9.1.1**: Duration/timing only; optional **study schema figure** (vector flow diagram) under timing when protocol has Figure N: Study Design.
- Template **9.1.1 / 9.1.2 numbers stay Word-generated** — content inserted without renumbering template headings.

### §9.1.2 Study location

- **Manual text** (`csr_sec912`) **wins** over auto-extract when provided.
- Auto-extract only if a **clean, short** location section exists (≤ ~700 chars); otherwise manual / placeholder.
- **Enrolling-centres table** from TLF (Table S1 style) below location prose when available.

### §9.2 Discussion of study design

- May receive the **same design narrative** as §9.1 where the template expects discussion content.

### §9.3 Inclusion / exclusion / withdrawal (9.3.1–9.3.3)

- **One protocol criterion = one numbered point**; preserve protocol numbering.
- Composite criteria (eosinophil AND historical count, etc.) stay **one bullet**.
- Reflow wrapped OCR lines; strip sponsor header/footer noise in criteria lifts.

### §9.4 Treatments

- Semantic lift into 9.4.1–9.4.6; 9.4.5 dosing timing may remain manual.
- Protocol figures for design/disposition routed under correct §9 headings.

### §9.5 Efficacy and safety variables / SoA

- **SoA**: extract **all** visit-schedule tables (multi-page stitch; exclude risk/lab grids without visit headers).
- Place stitched SoA images in **§9.5.1**; width-fit on export.
- **§9.5.3**: This study’s variables only; delete foreign SAP analysis text and truncated fragments (`Patient Globa.**`).

### §9.6 Data quality assurance

- Prose paragraphs; **omit redundant 9.6.1 sub-heading** in body when it duplicates parent.

### §9.7 Statistical methods & sample size

| Subsection | Rule |
|------------|------|
| **9.7.1** | Protocol §9 statistical section + SAP pointer. **Foreign/mixed SAP not inlined** when package gate flags FOREIGN. |
| **9.7.2** | Sample-size / power text from protocol or SAP lift — not left as methods-only filler. |
| Integrity | No foreign study SAP schedules in 9.7.1. |

### §9.8 Changes in conduct / planned analyses

| Subsection | Rule |
|------------|------|
| **9.8 parent** | Planned boilerplate: conduct per final protocol/SAP; changes summarized here; amendment history in **9.8.1**. |
| **9.8.1** | See dedicated block below. |
| **9.8.2** | This study’s conduct/analysis changes only — **no foreign SAP amendment text**. |

### §9.8.1 Protocol amendments — **session fix (critical)**

**Population order:**

1. Reviewer manual text (`csr_sec981`) if saved.
2. Else **`extract_sec981_protocol_text(protocol, title_page)`**:
   - Opening identity: *“This clinical study report reflects the final protocol used for study conduct (Protocol …, Amendment …, dated …).”* from **title page fields** or cover scan — **not** amendment number alone as study ID.
   - **Summary of Changes** from protocol appendix / amendment chain (lift stops before SAP bleed).
   - Closing pointer: Appendix **16.1.1**.
3. Multi-version protocol package: per-version statement via **`amendment_statement`** (which version CSR reflects vs superseded) stored **`csr_sec981_by_doc[document_id]`**; active protocol syncs in Composer.
4. Multi-CSR export: per-slice **`extract_sec981_protocol_text`** then version statement fallback.
5. If still empty: **planned procedural statement** only — **never** lift raw “16.4 Notification of General Amendments…” procedure text.

**Do not:** confuse amendment label with protocol number; paste full amendment-procedure sections; duplicate Word’s existing 9.8.1 heading text in the insert.

---

## §10 STUDY POPULATION

### Fixes applied

| Issue | Rule |
|-------|------|
| Table routing | **Disposition / flow** tables (e.g. 10.1 subject disposition) → **10.1** — **not** country/location summary tables. |
| Content | 10.1 disposition, 10.2 deviations — protocol planned text + TLF when validated; else gated placeholders. |

---

## §11 EFFICACY EVALUATIONS

### Fixes applied (routing & form)

| Area | Rule |
|------|------|
| **11.1–11.4** | Demographics → **11.2**; treatment compliance → **11.3**; study duration → **11.4** (protocol synopsis timing fallback when needed). |
| **11.5 routing** | Efficacy TLF tables → **11.5** subsections; **endpoint-definition summary tables** skipped as duplicate of §9; **CONSORT/ACE checklists → §14**, not 11.5. |
| **11.5 lead** | Short planned-analysis framework then **one** consolidated gating sentence if no validated TLFs. |
| **11.5.1** | Per-endpoint methodology + gated results — no foreign Cox/KM from wrong study. |
| **11.5.2 / 11.5.2.1** | Missing-data / dropout rules from **this SAP** — delete template questions (“How if any dropouts were handled…”). |
| **11.5.6** | One gated conclusion sentence or synthesis from placed results — no meta “how to write conclusions.” |
| **Drug name OCR** | Rendered HTML corrects systematic misspellings (e.g. **Deucentirumab → Deucrictibant**) in export. |

---

## §12 SAFETY EVALUATIONS

### Fixes applied

| Area | Rule |
|------|------|
| **12.2** | **Prose paragraphs** for definitions, windows, AESI, MedDRA/SOC rules — not bullet soup. |
| **Device boilerplate** | Remove medical-device deficiency subtrees for **drug** studies. |
| **IDs** | Strip `tlf_*` and pipeline labels from narrative. |
| **12.4 Deaths** | Mortality tables routed here; not mixed with AE incidence. |
| **12.7** | Register-style framework + evidence status + gated verdict — **no** “Status: REVIEW_REQUIRED” or draft-framing meta-text. |
| Table routing | Labs → 12.5; vitals/ECG/PE → 12.6; AE incidence → 12.2.x. |

---

## §14 TABLES AND FIGURES NOT INCLUDED IN THE TEXT

- **Figures**: Collected from protocol + TLF; optional AI narratives when Composer checkbox on / `CSR_EXPLAIN_FIGURES` not off.
- **Routing**: CONSORT, checklists, unplaced TLF tables per composition / deterministic router + optional RAG bundles.
- Width-fit passes for oversized images in export.

---

## GLOBAL INTEGRITY (`csr_section_integrity` at build/export)

Apply on every build/export unless `CSR_ALLOW_MIXED_PACKAGE` forces mixed content:

1. Scrub shredded SoA/consent OCR, dot leaders, TOC junk, truncated `.**` fragments.
2. Drop foreign-study SAP/TLF lifts when package identity fails gate.
3. §5.1/5.2 dedupe; §5.3 shard removal; §8 objectives listification; §9.6 prose; §9.7 gating; §9.8.1 auto-fill when empty.
4. §7 split/classify mixed introduction; §12.7 register prose enforcement.
5. Zero duplicated subsection bodies; zero shared sentences between 5.1 and 5.2.

---

## STUDY PACKAGE & COMPOSER (not in CSR body)

These fixes affect **how** the CSR is built, not section wording:

| Topic | Behaviour |
|-------|-----------|
| **Composer UI** | Single **Build — Protocol · TLF · SAP · Abbreviations**; §1/§2 LLM on; **Explain figures in §14** checkbox; no env-only protocol build mode toggles. |
| **Hybrid LLM** | `CSR_LLM_PROVIDER=hybrid`, `CSR_FAST_HYBRID=0`: **Ollama** drafts + table/figure reads; **Sonnet** QC (`CSR_CLAUDE_REVIEW`); escalate on failure; vision **`CSR_HYBRID_VISION=ollama`**. |
| **Ollama Cloud 402** | Silent fallback to local (`CSR_OLLAMA_CLOUD_FALLBACK`); no Composer banner. |
| **JSON / table calls** | Hybrid routes CSR `json` calls through cached real gateway so summaries are not empty. |
| **Multi-protocol file** | One extraction per version; §9.8.1 per `document_id`; Build CSR can emit multiple CSRs (`csr_multi_build`). |
| **Build CSR export** | `csr_export.fill_template` — syntax-correct placement path; manual fill + composition + integrity normalization before insert. |

---

## SELF-AUDIT (after population or repair)

1. Protocol number and registry IDs are separate and correct; no “amendment only” study number.
2. §9.8.1 has identity + Summary of Changes or explicit multi-version statement — not empty and not procedure garbage.
3. No foreign SAP/TLF paragraphs in §9.7, §9.8.2, §11.5, §12.2.
4. §11.5 has no CONSORT checklist; §10.1 has no country table mislabeled as disposition.
5. Criteria numbering matches protocol; objectives are lists not broken tables.
6. No meta/build/pipeline text in any section body.
7. Every required subsection has content, `Not applicable.`, or a single correct placeholder.

---

*Generated for the AI-Tool-Stack CSR Composer session (§11/§12 routing, export integrity, §9.8.1 versioning, hybrid LLM, Composer UX revert). Align code behaviour with `csr_export.py`, `csr_section_integrity.py`, `csr_section11.py`, `csr_builder.extract_sec981_protocol_text`, `pdf_extractor_ui.py`, `pip_bridge.py`.*