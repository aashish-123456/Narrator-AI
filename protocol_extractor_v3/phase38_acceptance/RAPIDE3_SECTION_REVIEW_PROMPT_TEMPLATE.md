# Section review prompt template (paste into CSR Composer / agent chat)

Use **one prompt per section** (or per table). This is **single-shot, evidence-constrained** — no chain-of-thought in the output; the agent should plan internally only.

---

## Master template

```text
ROLE: Senior ICH E3 CSR editor. Correct ONE scope item in the RAPIDE-3 (PHA022121-C306 Deucrictibant) CSR build.

STUDY: PHA022121-C306 | Oral deucrictibant | HAE Phase 3 crossover
TEMPLATE: Clinical_Study_Report_template_Version 2.0.docx (preserve numbering and headings)
BENCHMARK CSR: A_Phase_3_Randomized_…_20261113_133744.pdf (structure/completeness only — not clinical truth)
CURRENT CSR: A_Phase_3__…_20261126_131420.pdf (defect source)
SOURCE PACKAGE: A Phase 3, Randomized, Double-blind, Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf
  → Treat as: protocol + amendment + SAP + TLF (do not merge versions without precedence)

REVIEW ID: <uuid or increment>
SECTION: <e.g. 9.5.1 Schedule of Assessments>
TARGET OBJECT: <table_id / paragraph / CSRItem key / PDF page in Document A>
CURRENT BEHAVIOUR: <what the PDF shows — quote briefly>
EXPECTED BEHAVIOUR: <what ICH E3 + template require>
USER CORRECTION: <your plain-language instruction>
SOURCE EVIDENCE: <protocol page / SAP section / TLF table number — be specific>
ALLOWED CHANGES: <files/modules — e.g. csr_assembly.schedule_of_assessments only>
PROTECTED (DO NOT MODIFY): pip_bridge.py, extract_pdf core, original .doc template file
CONSTRAINTS:
- No invented clinical values, N, p-values, or lab results
- Table summary must match table family (ethics ≠ laboratory; SoA ≠ efficacy results)
- Failed extraction → image fallback OR review flag, never "col2 X col3" markdown + fabricated summary
- If evidence missing → keep [to be entered] or manual-review flag

TASK:
1. Locate the builder code path for SECTION.
2. Verify source evidence supports USER CORRECTION.
3. Implement minimal code change in ALLOWED CHANGES.
4. Add or update regression test (cite TEST-TBL-00x if table-related).
5. State what to re-run: Step 1 extract (if needed) → Rebuild CSR → verify PDF page(s).

OUTPUT FORMAT (JSON + short human summary):
{
  "review_id": "...",
  "section": "...",
  "status": "implemented|blocked|verified-only",
  "files_changed": [],
  "tests_added": [],
  "rebuild_required": true,
  "verify_pages": [3, 125],
  "unresolved": []
}
```

---

## Example prompts (copy-paste)

### §9.5.1 — SoA broken grid (your reported defect)

```text
SECTION: 9.5.1 Schedule of Assessments
TARGET OBJECT: CSR PDF p.~125 — X-only cells and narrative summary describing "four rows five columns"
CURRENT BEHAVIOUR: Partial markdown grid (X, Xⁱⁱ, X (if necessary)⁰) with long LLM summary; no real visit headers or procedure labels
EXPECTED BEHAVIOUR: Full-width protocol Schedule of Assessments as high-resolution image (or faithful multi-column table) with footnotes a.–y. below; NO summary on failed extraction
USER CORRECTION: Never emit text table when _soa_markdown_faithful is false; use schedule_of_assessments image bands; suppress summarize_table for SoA unless grid is faithful
SOURCE EVIDENCE: Protocol Table 4 / Schedule of Events (composite PDF)
ALLOWED CHANGES: csr_assembly.py (schedule_of_assessments, _soa_markdown_faithful, summarize_table), csr_export._soa_html
```

### §1 — Title page

```text
SECTION: 1 TITLE PAGE
TARGET OBJECT: PDF p.3 — Protocol Number and Sponsors [to be entered]
EXPECTED BEHAVIOUR: Protocol Number PHA022121-C306; Sponsors from labeled protocol front matter (Pharvaris or as stated)
USER CORRECTION: Fill from study_context after LLM; reject [to be entered] as LLM output
ALLOWED CHANGES: csr_builder.py only
```

### §5 — Ethics summary

```text
SECTION: 5.1 Ethics / admin table (~p.142)
CURRENT BEHAVIOUR: Summary mentions haemoglobin, WBC, creatinine, ALT, glucose
EXPECTED BEHAVIOUR: Describe committees, countries, approval numbers only
USER CORRECTION: Drop summary if summary_contradicts_family(ETHICS_APPROVAL)
ALLOWED CHANGES: csr_table_intelligence.py, csr_assembly.summarize_table
```

---

## Pipeline prompt (full rebuild — use sparingly)

```text
Execute Phase 38 Stage F–H for RAPIDE-3 only:
- Freeze source: Deucrictibant composite PDF
- Run tests_phase38_table_summary.py + tests_regression.py
- Rebuild CSR via fill_template
- Compare output to 13 Nov CSR section list (§1–16) and Document A defect register
- Produce: updated CSR_DEFECT_REGISTER.csv + page-level VISUAL_QA for §1, §2, §4, §5, §9.5.1, §14
Do not modify pip_bridge.py. If identity gate fails, output incomplete draft label.
```