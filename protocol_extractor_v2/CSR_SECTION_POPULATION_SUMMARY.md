# What populates in each CSR section — document packages

**Build path:** `build_csr_title_page` + synopsis + §5/§6 + protocol lifts + TLF extract + (on Word export) contexts, TLF summaries, v4.1 inline tables.

| Package | Documents | Gate | Study ID |
| --- | --- | --- | --- |
| **Oncology** | `Oncology Study protocol..pdf` (protocol **+ embedded SAP** pp. 52–65) + `Oncology study tables..pdf` | VALID | MED1-202201 |
| **COPD mixed** | `COPD.pdf` + `SAP_002(Common Warts).pdf` + `Tables and figures.pdf` | INVALID (foreign SAP/TLF) | 208657 |

**Full row-level inventories:** `SECTION_POPULATION_INVENTORY_oncology.md`, `SECTION_POPULATION_INVENTORY_copd_mixed.md`  
**Ollama for §1–§2:** run `python scripts/section_population_inventory.py --package all --model gemma4:31b` (uses `LLM_PROVIDER=ollama` only).

---

## Section-by-section — what appears in the CSR

| § | Section / topic | Source mechanism | Oncology (same-study) | COPD mixed (foreign TLF/SAP) |
| --- | --- | --- | --- | --- |
| **1** | Title page | Metadata + **Ollama** title JSON + boilerplate GCP | Title, drug (CAD EYE), indication, design, sponsor, PI, protocol #; **empty:** phase, study dates, medical officer, report date | Without LLM: sparse title from metadata only; **with Ollama:** like benchmark. Medical officer → SRM placeholder |
| **2** | Synopsis | Protocol lift + **Ollama** gap-fill | Sponsor, title, investigators, centres, objectives, methodology, N=764, endpoints, stats; device “N/A” phase; study period often empty until CTMS | Most narrative rows populated from **COPD protocol**; SAP not merged into synopsis when foreign |
| **4** | Abbreviations | Protocol/SAP scan (+ LLM optional) | ~42 rows | ~124 rows |
| **5** | Ethics (4 subs) | Protocol §5 extract | Partial (IEC placeholder); conduct/consent thin | **Full** ethics blocks from protocol |
| **6** | Personnel | Title + protocol | Sponsor, PI lines | Sponsor; medical adviser gated |
| **7** | Introduction | Protocol background slice | §7 intro + **§7.1** therapeutic area + **§7.2** rationale (LLM classify when on) | §7.1 + §7.2 populated; full §7 empty |
| **8** | Objectives | Protocol objectives extract | Populated | Populated |
| **9.1** | Study design | Protocol §9.1 | Populated (prospective RCT) | Populated (large design text) |
| **9.1.1–2** | Timing / location | Pattern extract | Often empty | Often empty |
| **9.2** | Design discussion | Export-time / rationale slice | Empty unless export derives | Empty in build |
| **9.3.1–2** | Inclusion / exclusion | Protocol (+ LLM clean optional) | Populated lists | Populated lists |
| **9.4** | Treatments | Protocol (+ LLM optional) | Endoscopy arms / CAD EYE | Partial / todo if extract misses |
| **9.5.1** | SoA | Protocol page images | **4 SoA images** embedded | **49 SoA images** |
| **9.5** | Efficacy/safety variables | §9.5 evidence engine | Protocol + embedded SAP context | Protocol blocks; foreign SAP excluded from body |
| **9.6** | Data quality | Protocol extract | Populated | Populated |
| **9.7.1** | Statistical methods | **SAP pages** (embedded or separate) | From **embedded SAP** in protocol PDF (not separate file) | Protocol stats TOC + **foreign SAP** page lift (identity INVALID — use COPD protocol §9 only in strict mode) |
| **9.8** | Amendments | Protocol | Minimal in build | Minimal |
| **10** | Study population (plan) | Protocol (+ LLM optional) | Disposition / eligibility plan text | Often sparse if extract misses |
| **10.1–2** | Disposition / deviations **results** | TLF inline + G4 | **G4** unless TLF matched; coverage **placed** 10.1 | Foreign TLF may still route; **G4** or wrong-study tables if summarized |
| **10–12** | **Planned context** paragraphs | **Ollama** `csr_context_synth` (export) | Protocol+SAP methodology intro per leaf | Same; SAP gated for foreign |
| **11** | Efficacy narrative | Protocol §11 map | Objectives / endpoints structure | Protocol efficacy framework |
| **11.2, 11.5** | Baseline / efficacy **results** | TLF inline v4.1 | TLF **placed** (generic “Table” titles in appendix PDF) | Foreign TLF **placed** by keyword (HIV/warts tables) — **gate INVALID** |
| **12.1** | Exposure | Protocol evidence + TLF | Protocol AE/device text; exposure TLF **pending** | Protocol exposure block; TLF pending |
| **12.2.1** | AE framework | Protocol verbatim | Populated (ISO 14155 AE defs) | Empty in no-LLM inventory (check export) |
| **12.2–12.6** | AE / lab / vitals **results** | TLF routing + protocol | TLF mostly **pending**; framework from protocol | Foreign TLF **placed** on 12.2–12.5 |
| **12.3–4** | SAE / deaths | Protocol + TLF | SAE definitions populated | Often empty until extract/LLM |
| **12.7** | Safety conclusions | Synthesis / G4 | Not in build | Not in build |
| **13** | Discussion | Post-hoc LLM (optional) | Not in default build | Not in default build |
| **14** | Tables & figures | All TLF + v4.1 display set | **13 tables** full display + home tags; summaries if **Ollama** build | **31 tables** + figures; foreign content; summaries if build runs |

---

## TLF ↔ subsection (deterministic coverage)

| Subsection | Oncology tables PDF | COPD + foreign TLF |
| --- | --- | --- |
| 10.1 | placed | placed (foreign demographics) |
| 10.2 | pending (G4) | placed |
| 11.2 | placed | placed |
| 11.5 | placed | placed |
| 12.1–12.7 | pending (G4) | 12.2–12.5 placed; 12.1, 12.6–7 pending |

---

## Word export extras (not in inventory script)

| Mechanism | When | Effect |
| --- | --- | --- |
| `summarize_table` | Build CSR + **Ollama** | Narrative before each allowed TLF |
| `section_bundles` | UI router run | Overrides which tables go to §9–§12 |
| `_tlf_html` v4.1 | Export | name → summary → table → caption; §14 + home tag |
| `contexts` | Export + Ollama checkbox | §10–§12 planned paragraphs above results |

---

*Regenerate: `python scripts/section_population_inventory.py --package all --model gemma4:31b`*
