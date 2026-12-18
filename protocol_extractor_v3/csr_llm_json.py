"""Shared JSON LLM calls for CSR population (§1–§2, synopsis, contexts, TLF summaries).

Uses pip_bridge's ungated ``_ORIG_JSON`` path and local JSON salvage + retries so cloud
models that wrap JSON in prose still populate fields.
"""
from __future__ import annotations

import json
import re
from typing import Any
from csr_exc import swallow

_MAX_SECTIONS_12_SYSTEM = 14_000


def _coerce_json_dict(text: str) -> dict | None:
    if not (text or "").strip():
        return None
    try:
        from pip_api.adapters.llm import _coerce_json

        d = _coerce_json(text)
        if isinstance(d, dict):
            return d
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_llm_json")
    t = text.strip()
    t = t.replace("\u201c", '"').replace("\u201d", '"').replace("\u2019", "'")
    t = re.sub(r",\s*}", "}", t)
    t = re.sub(r",\s*]", "]", t)
    try:
        from pip_api.adapters.llm import _coerce_json

        d = _coerce_json(t)
        if isinstance(d, dict):
            return d
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_llm_json")
    return None


def sections_1_2_system(extra: str = "") -> str:
    try:
        from csr_population_engine_prompt import load_population_engine_prompt

        base = load_population_engine_prompt()[:_MAX_SECTIONS_12_SYSTEM]
    except Exception:
        base = (
            "You are a CSR population engine for Section 1 (Title Page) and Section 2 (Synopsis). "
            "Extract only from supplied source text; gate conduct/results fields."
        )
    tail = (
        "\n\nFor this API call you must respond with ONE valid JSON object only — "
        "no markdown fences, no commentary before or after the object."
    )
    if extra:
        return base + tail + "\n" + extra
    return base + tail


def sections_4_14_rules_excerpt(max_chars: int = 6000) -> str:
    try:
        from csr_population_engine_prompt import load_sections_4_14_population_prompt

        text = load_sections_4_14_population_prompt()
        end = text.find("## PART II — SECTION-BY-SECTION RULES")
        chunk = text[: end if end > 0 else max_chars]
        return chunk[:max_chars]
    except Exception:
        return ""


def ask_json(
    *,
    system: str,
    prompt: str,
    max_tokens: int = 2000,
    retries: int = 2,
) -> tuple[dict[str, Any] | None, str]:
    """Run one JSON-object LLM call; return ``(data, error)``."""
    try:
        import pip_bridge
        from pip_api.adapters.llm import LLMGateway, build_provider
        from pip_api.config import get_settings
    except Exception as e:
        return None, f"could not load the LLM bridge: {type(e).__name__}: {e}"

    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if orig is None:
        return None, "LLM gate not initialised (_ORIG_JSON missing)"

    settings = get_settings()
    gw = LLMGateway(build_provider(), settings.llm_max_calls_per_document)
    if not gw.available:
        return None, (
            f"no LLM configured (provider='{gw.provider.name}'). "
            "Set OLLAMA_API_KEY or other keys in .env."
        )

    last_err = ""
    p = prompt
    for attempt in range(retries + 1):
        if attempt:
            p = (
                prompt
                + "\n\nYour previous reply was not valid JSON. "
                "Return ONLY one JSON object. No ``` fences, no prose."
            )
        try:
            resp = pip_bridge.run_sync(
                orig(gw, system=system, prompt=p, images=None, max_tokens=max_tokens)
            )
        except Exception as e:
            return None, f"model call failed: {type(e).__name__}: {e}"

        if resp is None:
            last_err = "model returned nothing"
            continue
        data = getattr(resp, "data", None)
        if isinstance(data, dict):
            return data, ""
        text = getattr(resp, "text", "") or ""
        data = _coerce_json_dict(text)
        if isinstance(data, dict):
            return data, ""
        snippet = text[:160].replace("\n", " ")
        last_err = "model reply was not valid JSON" + (f" — started: '{snippet}'" if snippet else "")
    return None, last_err
