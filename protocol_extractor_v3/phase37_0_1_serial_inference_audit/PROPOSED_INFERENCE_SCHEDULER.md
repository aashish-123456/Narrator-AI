# Proposed Gemma inference scheduler (local, 16 GB-safe)

A single gateway that serialises 31B inference, keeps the model warm, dedups, and checkpoints.
**Design only — not implemented in this audit.** It wraps the existing `OllamaProvider`; it does not
change `extract_pdf`, `pip_bridge`, the template, `fill_template`, auth, or POPULATED rules.

## Goals
1. Never more than **one active 31B request** (prevents the 16 GB OOM).
2. **No model reload** between calls (`keep_alive`), which is the cheapest big win.
3. Request **dedup** (identical prompt+image → one inference).
4. **Priority** scheduling (coverage-critical tables before decorative figures).
5. **Completeness check** (reject truncated/`finish_reason=length` responses, retry once larger).
6. **Checkpoint** each completed region so a crash/stop resumes, not restarts.

## Shape
```
InferenceQueue (asyncio, maxsize unbounded)
  submit(task) -> future
  task = { key(sha of prompt+image), priority, prompt, image?, max_tokens, section }

single worker loop (concurrency = 1 for 31B):
  - dedup: if key in results_cache -> return cached
  - ensure_warm(): first use sends a 1-token ping with keep_alive; model stays resident
  - infer via OllamaProvider.complete(..., keep_alive=KEEP_ALIVE)
  - verify_complete(resp): finish_reason != 'length' AND content non-empty
        (gemma4 reasoning quirk: read 'content'; if empty but 'reasoning' present, retry with
         reasoning disabled / higher budget)
  - on fail: ONE retry at min(max_tokens*1.5, ctx_limit); else mark region NEEDS_REVIEW (graceful)
  - checkpoint: persist {key -> response} to disk cache (reuse CSR_JSON_CACHE / phase37_cache)
```

## Keep-alive (the highest-value, lowest-risk change)
`OllamaProvider._native_complete` / `_openai_complete` currently send **no `keep_alive`**. Add a
configurable `keep_alive` (default `-1` = resident until evicted, or `30m`) on the local path:
- native `/api/chat` payload: add `"keep_alive": KEEP_ALIVE`.
- Effect: the 31B is loaded once and stays; the ~100 serial calls stop paying reload cost.
- Safe: single-request discipline means only one model resident at a time (still within RAM budget *if
  the model fits*; if it does not fit, keep-alive cannot fix swap — it only removes reloads).

## Priority order (so partial runs still yield a usable CSR)
1. Ruled/structured tables already deterministic → **0 LLM** (skip the queue).
2. Hard tables feeding §12/§11/§14 (clinical numbers).
3. Diagrams feeding §9.1 (study design).
4. Figures feeding §14 narratives.
5. OCR of scanned pages (rare here; text-layer PDF).

## Warm-up & cancellation
- `ensure_warm()` on build start: one tiny call with `keep_alive` to pre-load; subsequent calls are hot.
- Cancellation: a stop flag checked between tasks; in-flight call honoured (Ollama has no mid-call abort),
  queued tasks dropped; completed checkpoints preserved.

## Token tracking
Record `prompt_eval_count`/`eval_count` (already returned by `_native_complete`) into the existing
`AgentRun` rows so a real per-build token report exists (today those are NOT_MEASURED).

## What this scheduler does NOT do
- It does not make 31B fit 16 GB. If the model swaps, only fewer/cheaper calls help.
- It does not batch regions (that is strategy C, a separate change with accuracy risk).
