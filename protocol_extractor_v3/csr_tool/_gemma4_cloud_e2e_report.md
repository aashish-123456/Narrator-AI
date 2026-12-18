# OpenRouter google/gemma-4-31b-it E2E vs reference CSR
- Provider: `{'provider': 'ollama', 'model': 'google/gemma-4-31b-it', 'vision_available': True, 'population_ready': True}`
- CSR_LLM_ROUTE_STATUS: `OPENROUTER`

## Reference CSR (`A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf`)
- Pages: 152, table caption tokens: 89, figure tokens: 3
- §9.8.1 signals: True, §11.5.1: True

## Extraction
  build 100%: Vision-reading Table 6…
  build 100%: Vision-reading S2 (1/1)…
  build 50%: Vision-reading protocol tables… 1/2
  build 100%: Vision-reading protocol tables… 2/2
- Documents extracted: 2
- Title page protocol field: 'PHA022121-C306'
- TLF tables: 56 (dropped 2), S-tables: ['S1', 'S10', 'S11', 'S12', 'S13', 'S14', 'S15', 'S16', 'S17', 'S18', 'S19', 'S2', 'S20', 'S21', 'S22', 'S23', 'S24', 'S25', 'S26', 'S27', 'S3', 'S4', 'S5', 'S6', 'S7', 'S8', 'S9']
- Figures: 8 numbers=['S1', 'S2', 'S3', 'S4', 'S1', 'S2', 'S3', '1']
- §11 audit status: OK tables=34 issues=0

## Word export
- Build time: 885.1s
- Placed blocks: 67, missing headings: 0
- DOCX: C:\Users\aashish\AppData\Local\Temp\openrouter_e2e_1xs_klh_\Deucrictibant_openrouter_e2e.docx (135504 bytes)
- New DOCX table tokens: 15, figure tokens: 0

## Parity checklist (reference vs new)
- FAIL — Table caption density (±30%) (ref=89, new=15)
- FAIL — Figure caption density (±30%) (ref=3, new=0)
- PASS — §11.5.1 / Analysis of Efficacy populated (ref=True, new=True)
- PASS — §12.2.2 anchor present (ref=True, new=True)
- PASS — No OCR drug typo in export (ref=False, new=True)
- PASS — TLF count ≥ 10 (ref=10, new=56)
- PASS — §11 placement audit clean (ref=0, new=0)

## Overall: **DIVERGED** (5/7 checks)