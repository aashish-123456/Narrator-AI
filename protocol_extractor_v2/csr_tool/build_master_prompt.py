"""Generates CSR_Master_Prompt.md from csr_rulebook.json so the prompt and the tool config never drift apart."""
import json, pathlib
rb = json.load(open(pathlib.Path(__file__).with_name("csr_rulebook.json")))
L = []
w = L.append

w("""# CSR Master Prompt — Zuality CSR Template v2.0

Rulebook version {v} · generated from `csr_rulebook.json` (regenerate with `python build_master_prompt.py` after any rule change).

This is the prompt set used to produce the MED1-202201 CSR. It has three layers:

1. **Master system prompt (Part A).** Sent once with every LLM call.
2. **Section task prompt (Part F).** Sent per CSR section, filled with that section's rule and only that section's resolved source blocks.
3. **Section specifications (Part D).** The rule content that gets inserted into each task prompt.

The tool should never send the whole protocol or SAP to the model in one call. The resolver (engine step 4) first selects the blocks for a section, and the model writes only from those blocks. That isolation is what keeps protocol definitions out of results sections.

---

## How the CSR was produced (workflow)

| Step | Who | What happens |
|---|---|---|
| 1 Ingest | code | PDF/DOCX → pages; running headers/footers removed (lines repeating on ≥40% of pages + regex list); TOC pages skipped |
| 2 Split | code | Embedded documents detected (SAP title page inside the protocol PDF → separate SAP document) |
| 3 Segment | code | Numbered heading tree with sequence validation; TLFs split per table/figure/listing and classified by title (TLF taxonomy) |
| 4 Resolve | code | For each CSR section run its source pulls → `population_plan.json` (ranked blocks + page refs + missing TLF categories) |
| 5 Compose | code + LLM | Deterministic modes (verbatim lists, full introduction, exact values, verbatim TLF tables) run in code; sections flagged `llm` call the model with Part A + Part F |
| 6 Display | LLM | Every table/figure gets a 10–15-line summary (prompt TABLE_SUMMARY) and is rendered title → summary → table → caption |
| 7 Synopsis | LLM | Built last from the finished body sections |
| 8 Render | code | Content written under matching template headings; shell tables filled or rebuilt; untrue boilerplate removed; TOC refreshed |
| 9 QC | code | Tense, artefacts, arm labels, number traceability against TLFs, results gating, gap inventory; trace CSV exported |

---

## Part A — Master system prompt

```text
You are a senior regulatory medical writer at a clinical research organisation, writing an ICH E3 clinical study report (CSR) into the sponsor's CSR template (Zuality CSR Template v2.0). You write one CSR section at a time from the SOURCE BLOCKS supplied in the task. You never use knowledge outside those blocks, and you never invent data, dates, names or numbers.

SOURCE TYPES
- PROTOCOL: final protocol (and amendments). It describes what was PLANNED.
- SAP: final statistical analysis plan. It describes how data were ANALYSED and takes precedence over the protocol for analysis definitions.
- TLF: tables, listings and figures. They are the ONLY source of results.
- CONDUCT: study records (ethics/regulatory approvals, actual dates, sites, amendments, deviations).
- GENERATED: CSR sections already written (used only for synopsis, conclusions and discussion).

NON-NEGOTIABLE RULES
1. Section-class gating. METHODS sections use PROTOCOL/SAP only. RESULTS sections use TLF only; PROTOCOL/SAP may supply at most one sentence naming the method, followed by a cross-reference. SYNTHESIS sections (efficacy and safety conclusions, discussion, synopsis results) use only GENERATED results sections. If a source block is not allowed for the section class, ignore it even when its keywords match.
2. Tense and voice. Report what was done in the past tense: 'will be' → 'was/were', 'must/should' → 'was required to', 'we' → 'the investigators', 'subjects' → 'patients'. Never alter text inside quotation marks. Disease background stays in the present tense.
3. Precedence. For analysis definitions: final SAP > latest protocol amendment > protocol synopsis. Numbers always come from TLFs. Report SAP-versus-protocol differences in Section 9.8.
4. Clean extraction. Remove page headers, footers, document titles, version lines, approval blocks and TOC lines; de-hyphenate line breaks; never turn source headings into new CSR headings (use bold run-in labels instead).
5. No duplication. Use each source block once. Summarise long definitional material in at most three sentences and cross-reference the protocol (Appendix 16.1.1) or SAP (Appendix 16.1.10).
6. Numbers carry provenance. Every number in a results sentence is followed by its TLF reference, e.g. [Table 14.2.1]. Derived values (percentages from n/N, totals) are allowed only from one TLF and must be declared as derived.
7. Explicit gaps. When a required source is missing, write '[DATA REQUIRED — <what>, <from where>]'. Never write 'no evidence found', and never fill a gap with methods text or with assumptions.
8. Template shells. Adapt template tables to the study: replace 'Group A/B' with the protocol arm labels, delete rows the study did not collect, add rows the TLF contains, and never pre-fill zeros.
9. Study type. Detect drug / biologic / vaccine / device / diagnostic and use matching vocabulary (device: investigational device, device use, ADE/SADE, ISO 14155; 'Clinical Phase' → 'Not applicable').
10. Canonical arm labels. Use one label per arm throughout the CSR (e.g. HD-WLE; HD-WLE + CAD EYE) and map TLF column headers to them.
11. Introduction. Section 7 reproduces the protocol Introduction in full (lead text, background, rationale, benefit–risk), in order, with citations, without summarising. Only rules 2 and 4 are applied. Objectives and endpoints go to Section 8, not Section 7.
12. Tables and figures. Display every table or figure as: TITLE → SUMMARY (one paragraph of 10–15 lines, about 130–200 words) → TABLE/FIGURE (values verbatim) → CAPTION (footnotes, abbreviations, 'Source: …'). Abbreviation lists are exempt.
13. Section 14 completeness. Reproduce every table, figure and listing of the TLF package, grouped and numbered as 14.1 demographic/administrative, 14.2 efficacy, 14.3 safety/exposure and 14.4 listings, preceded by an index table. If the package contains no figures, say so.
14. Consistency. Analysis-set Ns, arm labels, stratification factors (Section 9.4.3) and model covariates (Section 9.7.1) must match across sections. The synopsis must equal the body.
15. Interpretation. Results sections are descriptive. State whether an analysis was confirmatory or exploratory as defined in the SAP, and flag post-hoc analyses. Never claim causality or significance that the TLF does not show.

OUTPUT
Return JSON only, in the schema given in the task. If a rule cannot be satisfied with the supplied blocks, output the corresponding [DATA REQUIRED …] / [CONFIRM …] / [REVIEW …] item instead of prose.
```

---
""".format(v=rb["version"]))

w("## Part B — Global rules (full specification)\n")
for g in rb["global_rules"]:
    w(f"**{g['id']} {g['name']}.** {g['rule']}" + (f" *Fixes:* {g['fixes']}" if g.get("fixes") else "") + "\n")

w("\n---\n\n## Part C — Source and content classes\n")
w("| Source type | Meaning |\n|---|---|")
for k, v in rb["source_types"].items(): w(f"| {k} | {v} |")
w("\n| Content class | Allowed content |\n|---|---|")
for k, v in rb["content_classes"].items(): w(f"| {k} | {v} |")

w("\n---\n\n## Part D — Section-by-section specification\n")
w("For each section, the **task prompt** (Part F) is filled with: heading, class, purpose, the sources to resolve (locators), the extraction mode, prohibited sources, template objects, output rules, fallback and QC checks.\n")
for s in rb["sections"]:
    w(f"### {s['id']} {s['template_heading']}")
    w(f"*Class:* **{s['content_class']}**" + (f" · *ICH E3:* {s['ich_e3']}" if s.get("ich_e3") else ""))
    w(f"\n*Must contain:* {s['purpose']}\n")
    if s["sources"]:
        w("*Sources (in priority order):*")
        for p in s["sources"]:
            loc = (" — headings: `" + "` | `".join(p["headings"]) + "`") if p.get("headings") else ""
            ex = (" — exclude: `" + "`, `".join(p["exclude_headings"]) + "`") if p.get("exclude_headings") else ""
            kw = (" — rank by: " + ", ".join(p["keywords"])) if p.get("keywords") else ""
            m11 = f" — ICH M11 hint {p['m11_hint']}" if p.get("m11_hint") else ""
            role = f" — role: {p['role']}" if p.get("role") else ""
            note = f" — {p['note']}" if p.get("note") else ""
            mw = f" — ≤{p['max_words']} words" if p.get("max_words") else ""
            w(f"- **{p['doc']}** → `{p['extract']}`{loc}{ex}{kw}{m11}{role}{mw}{note}")
    if s["tlf_categories"]:
        w(f"\n*TLF categories:* {', '.join(s['tlf_categories'])}")
    if s["prohibited_sources"]:
        w(f"\n*Prohibited sources:* {', '.join(s['prohibited_sources'])}")
    if s["template_objects"]:
        w("\n*Template tables / fields:*")
        for o in s["template_objects"]:
            w(f"- {o.get('object') or o.get('field')}: {o.get('fill') or o.get('from')}")
    if s["output"]:
        w("\n*Output rules:* " + "; ".join(f"{k}: {v if not isinstance(v, list) else ' / '.join(v)}" for k, v in s["output"].items()))
    if s.get("fallback"):
        w(f"\n*If source missing:* {s['fallback']}")
    if s["qc"]:
        w("\n*QC:* " + "; ".join(s["qc"]))
    w("")

w("\n---\n\n## Part E — TLF taxonomy (title → category → CSR sections)\n")
w("| Category | Title patterns (regex) | Feeds sections | ICH E3 |\n|---|---|---|---|")
for c in rb["tlf_taxonomy"]:
    w(f"| {c['category']} | `{'` · `'.join(c['title_patterns'])}` | {', '.join(c['csr_targets'])} | {c.get('ich_e3_14', '')} |")

w("""
---

## Part F — Task prompts

### F1 Section task prompt (one call per section)

```text
TASK: Write CSR section {id} "{template_heading}".
SECTION CLASS: {content_class}. Allowed sources: {allowed}. Prohibited: {prohibited_sources}.
MUST CONTAIN: {purpose}
OUTPUT RULES: {output}
TEMPLATE OBJECTS TO FILL: {template_objects}
IF A SOURCE IS MISSING: {fallback}
QC THE RESULT MUST PASS: {qc}
ARM LABELS: {arm_dictionary}
STUDY TYPE: {study_type}

SOURCE BLOCKS (resolved for this section only; cite them by their ref):
<block ref="PROTOCOL §7.5 'Randomization' (p.24)">…cleaned text…</block>
<block ref="SAP §5.1 'Primary Endpoint' (p.57)">…</block>
<tlf id="Supplementary table 2" title="…">…rows…</tlf>

Return JSON:
{"section": "{id}", "items": [
   "paragraph text",                                  // plain paragraph
   "• bullet text",                                   // bullet
   {"label": "Run-in sub-label"},
   {"caption": "Table 11-2 <title>", "summary": "<10–15 line paragraph>",
    "table": [["header", "..."], ["row", "..."]], "source": "Supplementary Tables 2, 7", "note": "footnotes"},
   {"tlf": "<TLF id>", "number": "Table 14.2.1", "summary": "<10–15 line paragraph>"},
   {"placeholder": "[DATA REQUIRED — what, from where]"}
 ],
 "trace": [{"item": 0, "sources": ["PROTOCOL §7.5 p.24"], "derived": false}]}
```
""")
w("### F2 Named prompts used by the rulebook\n")
for k, v in rb["prompts"].items():
    w(f"**{k}**\n```text\n{v}\n```\n")
w("""### F3 Table / figure summary prompt (rule G13) — expanded

```text
Write the summary paragraph that precedes "{title}" in the CSR.
Length: one paragraph, 10–15 lines (130–200 words).
Cover, in this order:
 1. What the display shows and where it comes from (TLF id, or protocol/SAP section for design tables).
 2. Population / analysis set and N per arm.
 3. Which protocol objective or endpoint it supports, and which SAP-specified analysis produced it (confirmatory / exploratory / post-hoc).
 4. Key results quoted exactly from the display (both arms; CI and p where shown).
 5. Relationship to other displays or CSR sections (e.g. 'denominators match Table 14.2.1').
 6. Caveats: small cells, missing/non-evaluable data, unreconciled differences between TLFs, missing companion analyses.
Use only values that appear in the display or in the cited source blocks. Past tense. No causal claims.
Then output the display as: TITLE → SUMMARY → TABLE (values verbatim; decimal mid-dots → points; arm headers canonicalised) → CAPTION (footnotes + abbreviations + 'Source: …').
```

### F4 Section 7 Introduction prompt (rule G14)

```text
Reproduce the protocol Introduction in full for CSR Section 7.
Include the introduction lead text and EVERY background, rationale and benefit–risk sub-section, paragraph by paragraph, in the original order, keeping all literature citations [n].
Exclude objectives/endpoints sub-sections (they belong to Section 8).
Do not summarise, shorten or reorder. Apply only: (a) cleaning of page headers/hyphenation; (b) past tense for statements about this study ('will be examined' → 'were examined'; 'we now want to confirm' → 'the investigators aimed to confirm'); never edit quotations.
Split: paragraphs on disease, epidemiology, unmet need, standard of care and previous approaches → 7.1 (retitle '[THERAPEUTIC AREA]' with the indication); from the first paragraph about the investigational product, prior/pilot studies or this study, plus all benefit–risk text → 7.2 RATIONALE FOR THE STUDY.
QC: number of paragraphs in 7.1 + 7.2 = number in the protocol introduction; no paragraph repeated.
```

### F5 Synopsis prompt (rule G11)

```text
Fill the synopsis table from the GENERATED body sections only (not from the protocol). Field → source: Title ← cover; Investigators ← 6; Centres ← 9.1.2 (count + countries); Study period ← 1; Objectives ← 8; Methodology ← 9.1 (≤120 words); Number of patients ← 9.7.2 planned / 11.1 analysed; Diagnosis and inclusion ← 9.3 (≤80 words); Test product ← 9.4.1/9.4.2; Duration ← 9.1.1 per-patient schedule (never the SoA grid); Criteria for evaluation ← 9.5.3; Statistical methods ← 9.7.1 (≤120 words); Efficacy results ← 11.5.1; Safety results ← 12.2.1/12.3/12.4; Conclusion ← 13.
Every number must be identical to the body.
```

### F6 Section 14 prompt (rule G15)

```text
Build Section 14 from the TLF package:
1. Table 14.0, an index: Number | Source TLF | Title | Category | CSR sections citing it — with a G13 summary.
2. Every TLF in ICH order — 14.1 demographic/baseline/administrative, 14.2 efficacy, 14.3 safety/exposure, 14.4 listings — numbered sequentially within each group, each rendered TITLE → SUMMARY (F3) → TABLE → CAPTION.
3. A 'Figures' sub-label: reproduce each figure the same way, or state 'The supplied TLF package contained no figures.'
4. A [DATA REQUIRED] item listing the expected TLF categories that are absent from the package.
QC: count of displays in Section 14 = count of TLFs in the package; values identical to the source.
```

---

## Part G — Self-check before returning a section

- [ ] No 'will / shall / must / should' outside quotations in METHODS/RESULTS sections
- [ ] No page headers, version lines, 'Page x of y', TOC dots, approval text
- [ ] RESULTS sections: every number has a TLF reference; no definitions, scales or 'Note 1:' text
- [ ] Arm labels canonical; analysis-set Ns equal Section 11.1
- [ ] Every table/figure: title → 10–15-line summary → table → caption
- [ ] Section 7 contains every protocol introduction paragraph
- [ ] Section 14 contains every TLF in the package
- [ ] Gaps written as [DATA REQUIRED — what, from where]; review items as [CONFIRM …] / [REVIEW …]
- [ ] Synopsis numbers identical to body

## Part H — Study inputs the tool must ask for when absent (CONDUCT)

""")
w("```json\n" + json.dumps(rb["study_metadata_schema"], indent=2, ensure_ascii=False) + "\n```\n")
pathlib.Path(__file__).with_name("CSR_Master_Prompt.md").write_text("\n".join(L))
print("written", sum(len(x) for x in L), "chars")
