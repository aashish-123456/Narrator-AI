# Phase 36 gap analysis

| Requirement | Existing implementation | Evidence of implementation | Gap | Proposed change | Regression risk | Acceptance test |
|---|---|---|---|---|---|---|
| Protected extraction | IMPLEMENTED_AND_VERIFIED | extract_pdf fixture matched direct PDF markers/page count | None in tested text PDF | No protected change | High | extraction_equivalence |
| Dynamic hierarchy | IMPLEMENTED_AND_VERIFIED | 75 unique Word headings | Template-specific content contracts remain partly heuristic | Retain hierarchy parser; review low-confidence contracts | Medium | hierarchy |
| Study metadata | IMPLEMENTED_AND_VERIFIED | Labelled PDF/DOCX/XLSX/CSV packages across 3 areas | Unlabelled prose requires review | Provenance-preserving discovery | Medium | study_isolation |
| Title page | PARTIALLY_IMPLEMENTED | Verified fields rendered for all studies | Mandatory sponsor missing in NEURO remains review-required; visual branding not clinically reviewed | Keep unsupported fields blank | High | title_pages |
| Synopsis | PARTIALLY_IMPLEMENTED | Verified fields rendered and cross-checked | Incomplete NEURO results block completeness | Keep missing fields explicit | High | synopses |
| Abbreviations | IMPLEMENTED_AND_VERIFIED | Existing engine filtered to used same-study terms | First-use prose transformation not applied automatically | Review unresolved/undefined terms | Medium | abbreviations |
| Tables | PARTIALLY_IMPLEMENTED | Two validated tables rendered; one missing-results table was blocked | Arbitrary production spreadsheets and merged cells not universally validated | Retain reproducible adapters | High | tables |
| Figures | IMPLEMENTED_AND_VERIFIED | One source-derived and one record-generated figure mapped, inserted and reopened | Arbitrary production figures remain format-dependent | Block unsupported charts | Medium | figures |
| Cross-section consistency | IMPLEMENTED_AND_VERIFIED | Title/synopsis, foreign claim, zero event, percentage checks | Semantic equivalence beyond configured rules needs review | Extend deterministic rules | High | gates |
| Production authentication | BLOCKED | OIDC status remains unconfigured | No authenticated production review | Configure and verify OIDC externally | High | BLOCKED |
| Clinical review | BLOCKED | Synthetic engineering checks only | No qualified clinical reviewer assessment | Obtain independent clinical review | High | NOT_RUN |
