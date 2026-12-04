# CSR content parity

**Status:** No end-to-end DOCX diff run in this session.

Phase 37 changes are limited to:

- Timing / telemetry wrappers
- Optional LLM concurrency cap (env)
- PDF text-layer memoisation (`_dq_body_lines`, `_running_lines`, `_repeated_lines`)

None of these alter `fill_template` placement, numbering, or clinical assembly rules.

**Required before claiming parity:** cold vs optimized build on the same study package with `CSR_PARITY_DIFF=1` (future script) comparing placed[] and section hashes.