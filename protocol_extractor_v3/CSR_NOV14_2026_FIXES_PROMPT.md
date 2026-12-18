# CSR FIXES — 14 NOVEMBER 2026 ONLY (Copy-Ready Prompt)

**Scope:** Changes made in the 14 Nov 2026 session (Deucrictibant CSR / Composer stability / hybrid LLM / §9.8.1 versioning). **Not** earlier October prompts, generic integrity patches, or §9.1.2 per-version work (that was tried and **reverted** same evening).

**Use as:** Repair/population instructions when validating a build from this session’s code path.

---

## ROLE

You are checking or repairing a CSR produced by the Composer on/after 14 Nov 2026. Apply only the rules below. Do not reintroduce removed Composer experiments (env-only build modes, production-pipeline UI, Ollama 402 banner).

---

## §11 EFFICACY EVALUATIONS (Deucrictibant run — primary 14 Nov content fix)

### §11.3 Measurements of Treatment Compliance

| Issue | Rule |
|-------|------|
| Empty or wrong tables | Route **compliance / dosing / exposure / TEAEs leading to discontinuation** TLFs to **11.3** via `efficacy_tlf_routing` (compliance regexes), not §11.5. |
| Narrative | If compliance tables are placed and no narrative exists, insert **`compliance_narrative_lead`**: prefer the table’s CSR **summary** when >60 chars; else short lead-in + “summarised in the table(s) below.” |
| Fallback | If **no** compliance table routed: single statement cross-ref **§9.4.8** — no invented accountability counts. |

### §11.4 Study Duration

| Issue | Rule |
|-------|------|
| Missing protocol heading | If no “Study Duration” heading match, use **`_duration_fallback`**: scan full protocol for planned timeline (narrative duration sentence preferred; else bullet list of screening/treatment/follow-up/FPFV/LPLV fields). |
| TLF + protocol | Place **duration TLFs** under 11.4 when routed; narrative lead from table summaries when present. |
| Fallback prose | Protocol blocks in `section11["11.4"]` without duration TLF: planned-duration explanation + pointer to duration TLF when available (export default lead). |

### §11.5.6 Efficacy Conclusions

| Issue | Rule |
|-------|------|
| Meta / template junk | **No** long “how conclusions should be written” boilerplate when real efficacy TLFs exist. |
| With validated efficacy result tables | Build **`efficacy_conclusions_from_tlf`**: opening sentence referencing §11.5.1; then up to **4** ranked TLF summaries (primary → secondary → sensitivity → attack characteristics). **No invented statistics** — only TLF summary text. |
| Without primary/result efficacy tables | Use **`_EFF_CONCL_NOT_STATED`** / pending sentence: conclusions cannot be stated until validated results appear in §11.5.1. |
| Protocol preview | `build_section11` still supplies the NOT_STATED protocol note for workspace; **export** prefers TLF-grounded synthesis when `has_efficacy_result_tables`. |

### §11.5.1 (supporting fix same day)

| Issue | Rule |
|-------|------|
| Duplication | When efficacy **tables** are present, **do not** stack auto-generated per-endpoint SAP prose above real TLF tables (narrative only when no tables). |
| Figures | Efficacy figures (not design/disposition/safety) route to **11.5.1** as well as §14. |
| Validation | `audit_section11_placement` JSON written beside export; wrong-study tables dropped. |

### §11 drug-name render (export HTML)

- OCR variants **Deucentirumab / Deucentirucab** → **Deucrictibant** in rendered HTML (`_sanitize_rendered_html`).

---

## §9.8.1 PROTOCOL AMENDMENTS (14 Nov evening)

| Item | Rule |
|------|------|
| Extract | `extract_sec981_protocol_text`: conduct identity from **title page / cover**; **Summary of Changes** from amendment chain appendix; appendix **16.1.1** pointer. |
| Multi-version package | `csr_sec981_by_doc[document_id]`; active protocol **`_sync_active_protocol_freetext`** in Composer. |
| Build | On **Build — Protocol…**, refresh extract per active `document_id`; stash via `_stash_protocol_freetext`. |
| Save | Manual §9.8.1 save updates current protocol’s doc slot only. |
| Multi-CSR | `csr_multi_build`: per slice **`extract_sec981_protocol_text`**, then `amendment_statement` fallback. |
| Empty export | Planned statement fallback — **not** raw “16.4 Notification of General Amendments” procedure lift. |

**Explicitly out of scope (reverted 14 Nov):** §9.1.2 per-version `csr_sec912_by_doc` — **do not apply**.

---

## BUILD / EXPORT RUNTIME (14 Nov — not CSR body text)

| Fix | Behaviour |
|-----|-----------|
| **`csr_export.py` syntax/indent** | Export completes; §11 block order (11.1–11.5.6) and SAP inserts before heavy TLF pass to avoid hang. |
| **Hybrid LLM** | `CSR_LLM_PROVIDER=hybrid`, **`CSR_FAST_HYBRID=0`**: Ollama drafts + table/figure reads; **Sonnet QC** only (`CSR_CLAUDE_REVIEW=1`, `CSR_REVIEW_MODEL=claude-sonnet-5-5`). |
| **Escalation** | **`CSR_HYBRID_ESCALATE_TEXT=1`**, **`CSR_HYBRID_ESCALATE_VISION=1`**: failed Ollama text/vision → Claude (not Sonnet authoring all drafts). |
| **Vision** | **`CSR_HYBRID_VISION=ollama`** — tables/figures read by Ollama first. |
| **Timeouts** | `CSR_OLLAMA_ATTEMPT_TIMEOUT=120`, `CSR_RUN_SYNC_TIMEOUT=360`, table/figure workers unchanged. |
| **Ollama Cloud 402** | Silent switch to **local** (`CSR_OLLAMA_CLOUD_FALLBACK`); **no** Streamlit 402 banner. |
| **Empty hybrid JSON** | CSR `json` calls route through **`_ORIG_JSON` / `_cached_json` / `_hybrid_resp`** so TLF summaries are not blank in hybrid mode. |
| **`scripts/csr_llm_endpoint_smoke.py`** | 5-check smoke (population status, Ollama text, Sonnet QC, hybrid gateway, title page). |

---

## CSR COMPOSER UI (14 Nov evening revert)

| Restored | Removed |
|----------|---------|
| Single **Build — Protocol · TLF · SAP · Abbreviations** | `CSR_PROTOCOL_BUILD_USE_LLM` / full-light UI |
| §1/§2 **`use_llm=True`** always on protocol build | “Production pipeline” captions |
| **Explain figures in §14** checkbox (default on) | Post-build “fast mode” messaging |
| Simple §1/§2 LLM caption + offline warning | Ollama Cloud **402 info banner** |

**Kept from same period:** §11 export logic, §9.8.1 wiring, hybrid backend, `csr_export` fixes.

---

## SELF-AUDIT (14 Nov acceptance)

1. **11.3:** Compliance/dosing tables under correct heading + lead or §9.4.8 fallback — not misplaced under 11.5 only.
2. **11.4:** Planned duration text or duration TLF + lead; not blank.
3. **11.5.6:** TLF-summary synthesis **or** single pending statement — not duplicate template guidance.
4. **11.5.1:** Real efficacy tables without duplicated SAP prose above them.
5. **9.8.1:** Identity + Summary of Changes (or version statement) — not amendment number as study ID; not procedure garbage.
6. **Build:** Hybrid smoke 5/5; export `py_compile` OK; Composer matches restored UX above.
7. **9.1.2:** Unchanged manual/global behaviour (no per-doc 9.1.2 map).

---

*Code anchors: `csr_section11.py`, `csr_export.py` (§11 block ~5988–6246), `csr_builder.extract_sec981_protocol_text`, `pdf_extractor_ui.py` (`_sync_active_protocol_freetext`, `_build_protocol`), `csr_multi_build.py`, `pip_bridge.py`.*