# Provider request report

**Measured provider call counts:** unavailable until a full build runs with `CSR_PHASE37_LLM_HOOK=1`.

Telemetry columns (when populated): `LLM_CALL_AUDIT.csv`, `TOKEN_CONSUMPTION.csv` under `builds/<build_id>/`.

OpenRouter / Ollama routing remains inside existing `pip_bridge` configuration (`CSR_LLM_PROVIDER`, `.env`). Phase 37 does not enable external providers without existing env authorization.