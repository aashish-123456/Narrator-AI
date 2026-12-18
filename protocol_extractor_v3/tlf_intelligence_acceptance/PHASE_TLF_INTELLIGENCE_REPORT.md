# Phase — Advanced TLF Intelligence Acceptance

**Status:** `PASS_WITH_WARNINGS` (local multi-signal engine; manual F1 not computed — no labelled ground truth)
**UTC:** 2026-10-30T06:05:10.700880+00:00

## Summary

{
  "total_detected_tables": 47,
  "results_tlf_candidates": 26,
  "protocol_design_tables": 2,
  "sap_methodology_tables": 3,
  "supplementary_results_tables": 9,
  "unresolved_tables": 12,
  "continuation_groups": 2,
  "review_required": 0,
  "all_table_pages_count": 47,
  "results_tlf_pages_count": 26
}

## Examples

### Correct-looking classifications

### Likely misclassifications / review
- `TBL-0003-00-0000` → OTHER (semantic=0.35)
- `TBL-0004-00-0001` → OTHER (semantic=0.35)
- `TBL-0005-00-0002` → OTHER (semantic=0.35)
- `TBL-0006-00-0003` → OTHER (semantic=0.35)
- `TBL-0007-00-0004` → OTHER (semantic=0.35)
- `TBL-0008-00-0005` → OTHER (semantic=0.35)
- `TBL-0009-00-0006` → OTHER (semantic=0.35)
- `TBL-0010-00-0007` → OTHER (semantic=0.35)

## Protected artifacts
- pip_bridge match baseline: False
- template match baseline: True

## Tests
- tests run: 6, failures: 0, errors: 0

## Principle
Detected table ≠ results TLF ≠ verified study result.