# CSR LLM model comparison (COPD protocol package)

Package: COPD protocol + foreign SAP/TLF (identity gate stress test). §1/§2 use `GENERIC_CSR_POPULATION_ENGINE_PROMPT`; other rows sample §4 / TLF / §10 context with v3 population rules.

| Metric | gemma4:31b | gpt-oss:20b |
| --- | --- | --- |
| Run OK | Yes | Yes |
| Wall time (s) | 18.7 | 14.7 |
| §1 LLM used | Yes | Yes |
| §1 fields filled (/10) | 8/10 | 8/10 |
| §1 COPD identity OK | Yes | Yes |
| §1 error | — | — |
| §1 study title (snippet) | A multi-center, randomized, double-blind, parallel-group, placebocontr | A multi-center, randomized, double-blind, parallel-group, placebocontr |
| §2 auto fields filled | 15/15 | 15/15 |
| §2 methodology (snippet) | A multi-center, randomized, double-blind, parallel-group, placebo-cont | A multi-center, randomized, double-blind, parallel-group, placebo-cont |
| §2 statistical methods (snippet) | Blinded sample size re-evaluations will be conducted to ensure adequac | [to be entered — per SAP/Protocol Section 9] |
| §4 abbr AI expansions (sample 18) | 10 | 10 |
| §10.1 context status | GENERATED | GENERATED |
| §10.1 context length | 917 | 884 |
| TLF summary OK | Yes | Yes |
| TLF summary length | 886 | 826 |
| Fatal error | — | — |

**How to choose:** prefer the model with §1 LLM used, §1 identity OK, higher §2 auto fill, GENERATED §10 context, and non-empty TLF summary — without §1 JSON errors.