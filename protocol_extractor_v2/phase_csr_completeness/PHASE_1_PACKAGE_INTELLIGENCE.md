# Phase 1 — Document package intelligence

**Canonical study:** PHA022121-C306 (RAPIDe-3 / Deucrictibant)

## Package gate

| Item | Value |
|------|-------|
| package_status | VALID |
| present_types | protocol, sap, tlf |
| logical_sources | 4 |
| quarantined | 1 |

## Inventory summary

- Components inventoried: **21**
- Included for CSR evidence: **20**
- Version relationships recorded: **3**

## Rules applied

- Combined PDF split into logical components (protocol / amendments / SAP / TLF / supplement).
- Separate `Tables_and_figures.pdf` classified as **TLF package** (PRIMARY when uploaded separately).
- SAP protocol basis taken only from **stated** "based on amendment" text — not auto-linked to latest amendment.
- Amendment **4** and **4.1** kept distinct when detected in version labels or regional flags.

## Phase 1 status

**PASS_WITH_WARNINGS** if any component is REVIEW or EU-only language unverified; otherwise **PASS**.

## Next phase

**Phase 2 — Reconstruct and validate Sections 1–9** (`SECTION_1_9_RECONCILIATION.csv` and related deliverables).

