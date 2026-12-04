# Phase 36.9 test results

Working directory: `protocol_extractor_v2`. A passing count is not extraction correctness and is not clinical validation.

| Command | Exit | Passed | Failed | Skipped | Runtime | What it exercised | Files modified |
|---|---:|---:|---:|---:|---:|---|---|
| `python tests_phase36_9_worker.py` | 0 | 5 | 0 | 0 | 30.5 s | Fake workers, package text, read-only ELCA sqlite | Disposable job directories under this acceptance folder |
| `python tests_phase36_9_security.py` | 0 | 4 | 0 | 0 | included in the 43.7 s combined run | Live host stays blocked; disposable claim checks | No `secrets.toml` |
| `python tests_phase36_5_review.py` | 0 | 4 | 0 | 0 | included in the 43.7 s combined run | In-memory review ledger | None |
| `python tests_phase36_7_package.py` | 0 | 5 | 0 | 0 | included in the 43.7 s combined run | Real three PDFs by text layer; isolated library listing | Read-only |
| `python oncology_phase36_9_acceptance/_synthetic_csr.py` | 0 | n/a | n/a | n/a | 51.2 s | Word render of a VALID synthetic package | `synthetic_csr/*.docx` and `*.pdf`. Template bytes unchanged |
| `python oncology_phase36_9_acceptance/_native_extract.py` | 0 | n/a | n/a | n/a | 40.9 s | Real `extract_pdf` of one native page through the supervisor | Isolated sqlite under `native_extract/jobs` |

`map_evidence` was executed once for a synthetic row and a foreign row. Outcomes: `SUPPORTED_MAPPING` and `SOURCE_NOT_PROVIDED`.

## Not run

Full `tests_regression.py`, and the historical acceptance suites from Phases 17 through 36.8, were not run. They can rewrite artifacts. No second CSR render was run. The 60-page ELCA protocol was not submitted to `extract_pdf`. The Review page was not opened in a browser after the library panel change.
