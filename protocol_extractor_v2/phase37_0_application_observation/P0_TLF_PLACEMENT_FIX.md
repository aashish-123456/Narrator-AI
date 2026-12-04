# P0 — TLF Word placement fixes

## Root causes addressed

1. **Early TLF false skip** — `early_tlf["11.5.1"]` / `["14"]` were set from *candidate counts*, not actual Word inserts. Late §11.5.1 and §14 passes were skipped even when inserts failed.
2. **§14 late pass crash** — coverage HTML used undefined `p` when the coverage map was empty, aborting the late §14 insert path.
3. **Silent TLF quarantine** — package gate could zero `tlf_items` before `fill_template` with only a package warning.
4. **No parity metric** — no count of HTML TLF blocks inserted vs Step 1 collection.

## Changes

| File | Change |
|------|--------|
| `csr_export.py` | Early TLF sets flags only when `_insert_tlf_items_after` returns > 0; `result=result` tracks `tlf_insert_count`; quarantine metadata on export result; §14 late `p_cov` fix |
| `csr_tlf_placement_audit.py` | Preflight quarantine + post-export audit |
| `csr_composer_export.py` | Block export by default (`CSR_BLOCK_TLF_QUARANTINE=1`) if quarantine would drop tables; audit after fill |
| `pdf_extractor_ui.py` | **TLF placement audit (P0)** expander on Step 4 |

## Operator checklist

1. Intake: confirm **Study Package Integrity** shows TLF **MATCH** or accept for package.
2. Step 1: ensure TLF count > 0 and no empty-summary warning.
3. Build CSR: watch live log for `TLF audit:` lines.
4. Step 4: open **TLF placement audit** — expect `n_inserted` close to `n_collected`.

To allow export despite quarantine (not recommended): `CSR_BLOCK_TLF_QUARANTINE=0`.

## Next P0 work

- Diagnose remaining low insert ratio when audit is WARN (routing vs Word COM).
- Automated DOCX `w:tbl` count vs `tlf_insert_count` (optional script).