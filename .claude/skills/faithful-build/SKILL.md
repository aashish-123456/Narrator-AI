---
name: faithful-build
description: Run the Narrator AI CSR build / re-export with the exact faithful setup (uv app interpreter, venv PYTHONPATH, correct working dir and env flags). Use when the user asks to build, re-export, or regenerate the CSR DOCX, or when a build fails with import/interpreter/Pillow errors.
disable-model-invocation: true
---

# faithful-build

Launch the CSR build/export for `protocol_extractor_v2` using the one setup that works.
This project does **not** run with a plain `python` — the repo venv Python is broken and the
pickle snapshot imports `pip_bridge`, so the interpreter, `PYTHONPATH`, and working directory
must all be exact. This skill encodes that recipe. It has side effects (launches a ~20 min build
and drives Word via COM), so it is user-invoked only.

## The fixed invocation (do not substitute)

- **Interpreter (UVPY):**
  `C:/Users/aashish/AppData/Roaming/uv/python/cpython-3.12-windows-x86_64-none/python.exe`
- **PYTHONPATH:** `C:/Users/aashish/Downloads/AI-Tool-Stack/venv/Lib/site-packages;.`
  (Use the `venv` site-packages — **never** `.venv-1` / `.venv-312`; those have a broken Pillow
  that spuriously fails ~17 image tests and can break the build.)
- **Working directory:** `C:/Users/aashish/Downloads/AI-Tool-Stack/protocol_extractor_v2`
  (the snapshot references `pip_bridge`, which only resolves from here).
- **Entry script:** `csr_tool/build_reference_csr.py`
- **Encoding:** set `PYTHONIOENCODING=utf-8` (output has non-ASCII; avoids a UnicodeEncodeError).
- **Output DOCX:** `C:/Users/aashish/Downloads/Deucrictibant_CSR_openrouter.docx`

## Required environment flags

| Flag | Value | Why |
|------|-------|-----|
| `CSR_EXPORT_ONLY` | `1` for a re-export from the snapshot (~20 min, skips extraction); unset/`0` for a full cold build | Re-export reuses `csr_tool/_last_export_package.pkl` |
| `CSR_TLF_EMBEDDED` | `1` | The real TLF is embedded in the combined protocol; prevents pulling a foreign study's TLF |
| `CSR_OPTIMIZED_BUILD` | `0` | Keeps worker count low — avoids the free-tier 429 storm |
| `CSR_ABBREV_HIDE_AI_MARKER` | `1` | Hides the AI `†` marker in the abbreviations table |
| `PYTHONIOENCODING` | `utf-8` | Unicode-safe stdout |

## Procedure

1. **Close Word first.** The output DOCX must not be open or the export can't write it.
   Check: `Get-Process WINWORD -ErrorAction SilentlyContinue`.
   - If a **visible** Word window is open (`MainWindowHandle -ne 0`), ask the user to close it.
     **Do NOT force-kill WINWORD** — a pending crash-recovery dialog will hang the next build.
   - Invisible orphan instances are handled by the script's `_preflight_word_cleanup()`.
2. **Run the build** from the working directory above, in the **background** (export-only is ~20 min),
   logging to the scratchpad:

   ```bash
   cd "C:/Users/aashish/Downloads/AI-Tool-Stack/protocol_extractor_v2" && \
   UVPY="C:/Users/aashish/AppData/Roaming/uv/python/cpython-3.12-windows-x86_64-none/python.exe" && \
   CSR_EXPORT_ONLY=1 CSR_TLF_EMBEDDED=1 CSR_OPTIMIZED_BUILD=0 \
   CSR_ABBREV_HIDE_AI_MARKER=1 PYTHONIOENCODING=utf-8 \
   PYTHONPATH="C:/Users/aashish/Downloads/AI-Tool-Stack/venv/Lib/site-packages;." \
   "$UVPY" csr_tool/build_reference_csr.py
   ```

   - For a **full cold build** (re-extract from the source PDFs), drop `CSR_EXPORT_ONLY=1`.
   - Do not use `-I`/isolated mode — it ignores `PYTHONPATH`. This is project code, so no `-I`.
3. **On completion**, confirm the output DOCX timestamp advanced and hand off to the
   `csr-verify` skill to check the result.

## Gotchas (learned the hard way)

- `No module named 'pip_bridge'` → you are not in `protocol_extractor_v2/` (or used `-I`).
- Blank summaries / image-test failures → wrong venv on `PYTHONPATH` (`.venv-1` instead of `venv`).
- Build hangs at `Documents.Open` → Word has a crash-recovery dialog; close it manually, never kill.
- RPC "server unavailable" mid-build is transient and auto-retried; let it run.
