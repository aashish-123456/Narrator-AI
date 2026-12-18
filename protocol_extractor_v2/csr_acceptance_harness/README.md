# CSR Acceptance Harness (P0)

Isolated acceptance framework for the **T01–T15 document-set-independence matrix**
and the **legacy-baseline regression guard**. Nothing here is imported by the
production CSR pipeline — it only *reads* production modules to exercise them.

## What P0 is (and is not)

P0 establishes a **trustworthy acceptance framework** before any change to CSR
generation. It does **not** change generation behaviour, and it does **not**
activate any orchestration engine. `legacy` is the unconditional pipeline default.

## Run

From `protocol_extractor_v2`, with the faithful interpreter (venv PYTHONPATH, **not**
`.venv-1`):

```bash
UVPY="C:/Users/aashish/AppData/Roaming/uv/python/cpython-3.12-windows-x86_64-none/python.exe"
PYTHONPATH="C:/Users/aashish/Downloads/AI-Tool-Stack/venv/Lib/site-packages;." PYTHONIOENCODING=utf-8 \
  "$UVPY" -m csr_acceptance_harness.run_harness
```

Offline: no Word/COM, no network, no LLM. Exit code is non-zero only on a genuine
`FAIL` or a flag-contract failure (`BLOCKED` / `NOT_VALIDATED` are expected in P0).

## Files

| File | Purpose |
|---|---|
| `fixture_builder.py` | Deterministic synthetic PDFs (fitz) for an invented psoriasis study `SYN-1024`, plus an oncology protocol `ONC-5540` and a foreign `ELCA-1016` TLF. Fixed bytes → reproducible hashes (needed by T15). |
| `docx_compare.py` | DOCX comparison: `binary_sha256` (exact) + `structural_digest` (content XML with volatile rsids/whitespace normalised out) + `compare`. |
| `test_t01_t15.py` | The 15 checks. Each returns a four-way verdict and separates *validated* / *not-validated* / *risks*. |
| `run_harness.py` | Builds fixtures, captures the legacy baseline to `baseline/`, exercises the `CSR_PIPELINE` flag contract, runs T01–T15, prints the four-way summary, writes `last_run.json`. |
| `baseline/baseline_manifest.json` | Captured binary + structural digests of the RAPIDe-3 reference docx. |

## Verdict scheme

- **PASS** — asserted P0-scope behaviour observed and correct.
- **FAIL** — an in-scope behaviour that should hold did not.
- **BLOCKED** — depends on a known stub (amendment / cross-source reconciliation).
- **NOT_VALIDATED** — needs something out of P0 scope (a ~46-min Word/COM build, a
  live LLM, or activating a forbidden engine). Recorded, never counted as a pass.

A check never passes merely because code ran; every PASS lists the concrete
observation that justifies it.

## The `CSR_PIPELINE` seam

`../csr_pipeline_config.py` is the single, inert selector (`legacy` | `composite` |
`compare`, default `legacy`). It is imported by nothing in production, so it changes
zero behaviour today; it is the designated P1 integration point.
