# Document Classification — Test Report

**Engine:** `doc_identifier.py` (Narrator intake, `protocol_extractor_v2`)
**Types (3 only):** `protocol` · `sap` · `tlf` (+ `unknown` when evidence is insufficient)
**Date:** 2026-09-15

## Method
Each document is scored on three layers and one reasoning layer:
1. **Section-heading fingerprint** — weighted signals (VERY_STRONG / STRONG / MEDIUM); a category scores once.
2. **Purpose distribution** — fraction of pages carrying study-conduct vs analysis-methodology vs output content, plus the "Statistical Analysis Plan" running-header frequency. This is the decisive Protocol-vs-SAP signal: a protocol's statistics is ONE concentrated section (SAP content on a few % of pages), an SAP carries methodology throughout.
3. **Structural / layout** — real table density (`find_tables`), output numbering, result cells, subject listings, treatment columns.
4. **Semantic intent (LLM)** — "what is the document doing?", accepted only when the deterministic evidence supports it (cannot invent a purpose); fails open.

Positive + **negative** evidence (a distributed SAP or an output package counts against Protocol), a dominant-purpose decision, a **review gate** (never forces a label), and a full audit trail (scores, evidence, rules fired, rationale, competing-rejection).

## Benchmark (11 library documents)

| Document | Expected | Predicted (LLM) | Conf | Predicted (deterministic-only) |
|---|---|---|---|---|
| coronary artery disease.pdf | protocol | **protocol** | 96% | protocol |
| oncology-hematologic.pdf | protocol | **protocol** | 93% | protocol |
| Heart failure.pdf | protocol | **protocol** | 96% | protocol |
| COPD.pdf | protocol | **protocol** | 96% | protocol |
| Prot_000 (Common Warts).pdf | protocol | **protocol** | 92% | protocol |
| Type 2 Diabetes.pdf | protocol | **protocol** | 96% | protocol |
| sample_protocol.pdf | protocol | **protocol** | 96% | protocol |
| SAP_002 (Common Warts).pdf | sap | **sap** | 84% | sap |
| SAP_XYZ-1001_DEIDENTIFIED.pdf | sap | **sap** | 79% | sap |
| Tables and figures.pdf | tlf | **tlf** | 85% | tlf |
| Prot_SAP_000 (Diabetes).pdf | protocol/sap (combined) | protocol | 60% | sap |

**Accuracy:** 10/10 with the semantic layer AND 10/10 deterministic-only. The combined Protocol+SAP resolves to a single dominant type (as designed for a 3-type scheme).

## TLF Object Inventory (benchmark C — "Tables and figures.pdf")
The TLF analyzer counts actual output OBJECTS by declared number (including lettered/sectioned numbering like "Table S13" that a bare `table \d+` misses), de-duplicated to distinct objects:

| Component | Count | Series |
|---|---|---|
| Tables | 30 | S1–S27 (sequential run of 27) |
| Figures | 5 | S1–S3 |
| Listings | 0 | — |
| **Total** | **35** | |

**Result:** document_type **TLF**, components `[TABLE, FIGURE]`, confidence **85% (HIGH)**. Rules fired: `TLF-016` (object inventory), `TLF-017`/`TLF-018` (dedicated sequential series), `TLF-019` (multi-component package), `TLF-021` (populated results), `TLF-020`/`TLF-025` (supporting statistical narrative does not disqualify — an output package, not an analysis plan). SAP was rejected as *"statistical text supports the displayed outputs; not an analysis plan"* — its narrative is NOT treated as contradictory. Before this fix the same document scored TLF 60% (deterministically SAP) because only ~6 textual `table \d+` references were counted instead of the 35 real objects.

**SAP-with-shells distinction:** SAP_XYZ contains 99 shell references (61 tables, 38 listings) yet stays **SAP** — its "Statistical Analysis Plan" running header appears on 100% of pages (`sap_plan_frac=1.0`), so it is a distributed analysis plan, not an output package (`tlf_is_package` requires `sap_plan_frac < 0.25`).

## Confusion matrix (semantic layer, 10 single-purpose docs)

| actual \ predicted | protocol | sap | tlf |
|---|---|---|---|
| **protocol** (7) | 7 | 0 | 0 |
| **sap** (2) | 0 | 2 | 0 |
| **tlf** (1) | 0 | 0 | 1 |

- False SAP classifications of pure Protocols: **0**
- False TLF classifications of Protocols: **0**
- False Protocol classifications of pure SAPs: **0**
- False Protocol/SAP classifications of the TLF: **0**

## Key guarantee — "Statistical Analysis" section ≠ SAP
COPD is a protocol with a large statistical-analysis section (10 SAP-term categories present). Distribution analysis finds SAP content on only **5% of pages** (one concentrated section), so `strong_sap` is false, the SAP score is driven to **0**, rules **DOC-002 / DOC-006 / DOC-013** fire, and it classifies **protocol (96%)**. All seven protocols score SAP = 0.

## Rule catalog (fired in audit)
`DOC-001` strong Protocol conduct structure → Protocol · `DOC-002` a "Statistical Analysis" section alone ≠ SAP · `DOC-003` distributed statistical methodology → SAP · `DOC-004` strong TLF output structure → TLF · `DOC-006` Protocol + incidental stats section → Protocol · `DOC-010` insufficient/conflicting → review · `DOC-011` content overrides title · `DOC-012` generic keywords never decide · `DOC-013` statistics inside a Protocol is not SAP evidence · `DOC-014` table/figure terms inside Protocol/SAP is not TLF evidence.

## Determinism & audit
The deterministic layers replay identically. Every classification records: per-class scores, page distribution, evidence-for (with strength), evidence-against / negative evidence, rules fired, plain-language rationale, competing-purpose rejection, and `review_required`. No evidence is invented — the semantic layer's choice is accepted only when deterministic evidence supports it.
