# CSR section API probe

- Route: **NVIDIA** / `nvidia/nemotron-3.5-super-vl-120b-a12b`
- Passed: **28/28** in **159.73s**
- Live API checks: **6**

| Section | OK | API | sec | Detail |
|---|:---:|:---:|---:|---|
| API NVIDIA gateway JSON | ✓ | yes | 1.1 | {'section_probe': True, 'route': 'nvidia'} |
| Intake extract_pdf | ✓ | — | 2.66 | pages=267 |
| API build_csr_title_page (§1+§7–§12) | ✓ | yes | 33.86 | mode=fast filled=4 llm_used=False err= |
| §1 study_title | ✓ | yes | 0.0 | POPULATED |
| §1 sponsors | ✓ | yes | 0.0 | POPULATED |
| §1 protocol | ✓ | yes | 0.0 | POPULATED |
| §7 introduction | ✓ | — | 0.01 | POPULATED |
| §7 introduction_source | ✓ | — | 0.0 | POPULATED |
| §7.1 therapeutic_area | ✓ | — | 0.0 | POPULATED |
| §9.1 study_design | ✓ | — | 0.0 | POPULATED |
| §9.1.1 study_timing | ✓ | — | 0.0 | POPULATED |
| §9.3 inclusion | ✓ | — | 0.0 | POPULATED |
| §9.3 exclusion | ✓ | — | 0.0 | POPULATED |
| §9.4 treatments | ✓ | — | 0.0 | POPULATED |
| §10 study_population_10 | ✓ | — | 0.0 | POPULATED |
| §11 section11 | ✓ | — | 0.0 | POPULATED |
| §12 section12_evidence | ✓ | — | 0.0 | POPULATED |
| §12.5 section12_labs | ✓ | — | 0.0 | POPULATED |
| §9.5 section95 | ✓ | — | 0.0 | POPULATED |
| §2 Synopsis export HTML | ✓ | — | 5.95 | rows=15 region=22454 |
| §8 Objectives | ✓ | — | 0.29 | chars=684 |
| §9.1 SoA | ✓ | — | 45.12 | chars=4268 |
| §4 Abbreviations | ✓ | — | 3.26 | count=88 teae_col_ok=True bad_keys=0 |
| §5 Ethics subs | ✓ | — | 43.49 | subs=4 |
| §6 Personnel | ✓ | — | 0 | roles=1 |
| §10–§14 TLF collect | ✓ | — | 23.66 | tables=56 dropped=[{'name': 'Table 3:', 'key': 'tlf_146_0', 'duplicate_of': 'Table 3:'}, {'name': 'Table 5:', 'key': 'tl |
| API summarize_table (TLF) | ✓ | yes | 0.04 | words=178 |
| Section validation register | ✓ | — | 0.08 | {"POPULATED": 19, "EMPTY": 22, "MANUAL_REQUIRED": 3, "REVIEW_REQUIRED": 1, "BLOCKED": 1, "FAILED_VALIDATION": 3} |