# §2 / §4 / §5 / §6 — DOCX diff (baseline vs rebuild)

**Compared**

| | File |
|---|------|
| **Before** | `CORRECTED_CSR_baseline_before_rebuild.docx` (snapshot before 2026-10-30 rebuild) |
| **After** | `CORRECTED_CSR.docx` (full `run_phase36_15_end_to_end_acceptance.py`, `PHASE36_15_USE_LLM=1`) |

**Note:** `CORRECTED_CSR.docx` and `PHASE36_15_RAPIDE3.docx` were **byte-identical** before this rebuild (same SHA-256). There was no separate “pre–§7-fix” export on disk; the baseline snapshot is the prior accepted artifact.

**Tools:** `compare_sec246_docx.py`, `compare_sec246_pdf_pages.py`  
**Full diff:** `SECTION_246_DOCX_DIFF.txt`, `SECTION_246_PDF_PAGE_DIFF.txt`

---

## Verdict (structure vs content)

| Section | Block count | Structure | Content vs baseline |
|---------|-------------|-----------|---------------------|
| **§2 Synopsis** | 3 / 3 (heading + ICH table + footnote) | **Same** | **Changed** — LLM synopsis fields (see below) |
| **§4 Abbreviations** | 3 / 3 (heading + table + AI footnote) | **Same** | **Changed** — abbr count/expansions/casing (AI fill) |
| **§5 Ethics** | 10 / 10 | **Same** | **Minor** — §5.4 value; §5.3 consent text unchanged |
| **§6 Personnel** | 4 / 4 (heading + lead + Table II) | **Same** | **Minor** — Sponsor rows `Pharvaris` vs `Not available` |

**§7–§9 code changes did not alter the §2/§4/§5/§6 Word insertion paths** (`_synopsis_html`, `_abbrev_html`, `_fill_ethics_table`, `_fill_personnel_table`). Differences between the two exports come from **re-running the build with LLM enabled** (synopsis + abbreviation AI), plus normal title-page/sponsor resolution on export.

---

## §2 Synopsis (PDF pages ~4–5)

| Field | Before (baseline) | After (rebuild) |
|-------|-------------------|-----------------|
| Active ingredient | `[to be entered]` | `deucrictibant` |
| Study centre(s) | Ethics-approval bullet fragment | Full multicountry site summary |
| Methodology | Long protocol paste (truncated mid-sentence) | Shorter LLM summary |
| Inclusion (synopsis row) | Full numbered criteria paste | One-line summary |
| Test product row | Wrong cell (endpoint fragment) | `Oral deucrictibant (capsule)` |
| Statistical methods | Supplement figure/table list | Wilcoxon / GEE narrative |

Page count: **61 → 60** (synopsis shorter).

---

## §4 Abbreviations

- Same **138-row** class table; **wording differs** (e.g. AMRA definition, new AMRA-3/AMRA-5 rows, HAE-1/2, casing on EPRO).
- Typical **non-deterministic AI expansion** pass — not introduced by hierarchical §7 mapper.

---

## §5 Ethics

- **§5.1** EC text: unchanged in diff.
- **§5.2**: still `Not available`.
- **§5.3**: long consent paragraph **unchanged**.
- **§5.4**: `Not available` → `Protocol: PHA022121-C306 v4.1`.

---

## §6 Personnel

- Table II layout and PI wording **unchanged**.
- **Sponsor** (two rows): `Not available` → `Pharvaris` (export/sponsor field fill).

---

## How to get a stable §2–§6 comparison

Re-run export twice with **`PHASE36_15_USE_LLM=0`** and diff again; deterministic extract paths should match unless non-LLM extract code changed (it did not for §5/§6 modules in Phase 36.15).

```powershell
cd protocol_extractor_v2
$env:PHASE36_15_USE_LLM="0"
python scripts/run_phase36_15_end_to_end_acceptance.py
```

Then run `compare_sec246_docx.py` between two LLM-off exports.
