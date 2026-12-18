---
name: csr-verify
description: Verify a freshly exported CSR DOCX against the known QA checklist (synopsis header, TLF header repeat, abbreviations, protocol refs, embedded images, sample size, table structure, figure disclaimers, and Section 10/11/12 placement). Use after a CSR build/export, or when asked to check/QA the CSR output document.
---

# csr-verify

Read-only structural QA of the exported CSR DOCX. Confirms the fixes this project has landed are
still present and no regression crept back in (a recurring risk when "revised" copies silently
revert prior fixes). This does NOT rebuild and does NOT modify the document.

## Inputs

- **DOCX to check:** default `C:/Users/aashish/Downloads/Deucrictibant_CSR_openrouter.docx`
  (or the path the user names).
- **Interpreter/PYTHONPATH:** same as the `faithful-build` skill — the uv app Python with
  `PYTHONPATH="C:/Users/aashish/Downloads/AI-Tool-Stack/venv/Lib/site-packages;."` run from
  `protocol_extractor_v2/` (python-docx + fitz live in that `venv`). Do not use `-I`.

## Checklist (report PASS/FAIL per item)

| # | Item | PASS condition | How to check |
|---|------|----------------|--------------|
| 1 | Synopsis header not repeated | The synopsis table (contains "Name of Sponsor") has `w:tblHeader` **absent** on row 1 | iterate `doc.tables`, inspect row-1 `trPr/tblHeader` |
| 2 | TLF data-table headers repeat | Multi-page data tables (≥2 cols, ≥6 rows) **do** have row-1 `w:tblHeader` | same, count repeating vs total |
| 3 | Abbreviations clean | No `†` AI markers; no junk rows (empty, "see Table N", multi-word acronym); real acronyms like PHA-022121 kept | scan the abbreviations table cells |
| 4 | Deep protocol refs scrubbed | 0 occurrences of `Section \d+\.\d+\.\d+\.\d+` (4+ levels) and 0 flattened `\d+\.\d+\.\d+\.\d+\.` heading numbers; 0 leaked `###` | regex over all paragraph text |
| 5 | Images embedded (not linked) | 0 external image relationships (`TargetMode="External"` to media); media parts present in the package | inspect `word/_rels/document.xml.rels` + `word/media/` via zipfile |
| 6 | §9.7.2 sample size populated | Text under the Determination of Sample Size heading is **not** "Not Applicable" and mentions the planned N / power | locate heading, read following paras |
| 7 | §9.4.2 proper table | The §9.4.2 content renders as a real `w:tbl` with no literal `|` pipe characters in prose | find heading, check next block is a table |
| 8 | Figure disclaimers removed | No sentence matching "No numeric results … cannot be drawn from this source alone" in any figure explanation | regex over figure caption/explanation paras |
| 9 | §11.5.2.1 missing-data populated | Text under "Handling of Dropouts / Missing Data" is **not** "Not Applicable" (mentions imputation / intercurrent event / treatment failure) | locate heading, read paras |
| 10 | §12.6 no criterion leak | No inclusion-criterion text ("body weight ≥40 kg", "childbearing potential", "pregnancy test") under §12.6 Vital Signs | locate §12.6, scan paras |
| 11 | §11.2 / §11.3 figure placement | The efficacy-results figure (Figure 3) is **not** placed under Demographics (11.2) or Compliance (11.3) | map figures to section headings |
| 12 | Table S11 placement | Table S11 appears under §12.2.2 Incidence (not §12.2.3 Treatment-related) | find S11 caption, read nearest heading |

## Procedure

1. Open the DOCX with `python-docx` (`from docx import Document`) for paragraphs/tables, and with
   `zipfile` for the raw `.rels`/`media` checks (items 5). Use the faithful interpreter above.
2. Walk the body in order so each table/figure can be attributed to the heading above it
   (needed for items 7, 9, 10, 11, 12).
3. Write the probe as a scratch script under the session scratchpad (not into the repo), run it,
   and print one line per checklist item: `PASS`/`FAIL` + a short evidence snippet.
4. Summarize: list any FAILs first with the offending text, then confirm the PASSes.

## Optional existing audits

These repo scripts can supplement (some may hardcode stale source paths — prefer the inline
checklist above as the source of truth):
- `csr_tool/_audit_openrouter_docx.py` — section/placement audit of the exported DOCX
- `csr_tool/_e2e_verify_outputs.py` — end-to-end output verification
- `csr_tool/phase38_1_synopsis_word_smoke.py` — §2 synopsis Word smoke test

## Notes

- Read-only: never edit the DOCX here. If a FAIL is found, report it; fixing is a separate step.
- Items 1/2 together confirm the synopsis fix did not disable legitimate TLF header repetition.
- A 1-column SoA strip table legitimately has no repeating header (<2 cols is skipped) — not a FAIL.
