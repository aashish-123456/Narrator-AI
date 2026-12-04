"""Smoke test local Gemma3 for CSR (routing + direct Ollama + _REAL_JSON). Set OLLAMA_MODEL in .env."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

# Root .env may point Ollama Cloud; CSR local build must use localhost.
os.environ["CSR_LLM_ROUTING"] = "local"
os.environ["CSR_LLM_PROVIDER"] = "ollama"
os.environ.pop("OLLAMA_API_KEY", None)
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:11434"
for key in ("OLLAMA_MODEL", "OLLAMA_CHAT_MODEL", "OLLAMA_VISION_MODEL", "CSR_TEXT_MODEL"):
    os.environ[key] = "gemma3:27b"


async def main() -> int:
    import pip_bridge  # noqa: F401
    from pip_bridge import population_llm_status, provider_info

    print("CSR_LLM_ROUTE_STATUS:", os.environ.get("CSR_LLM_ROUTE_STATUS"))
    print("OLLAMA_BASE_URL:", os.environ.get("OLLAMA_BASE_URL"))
    ok, detail = population_llm_status()
    print("population_llm_status:", ok, "—", detail)
    print("provider_info:", json.dumps(provider_info(), indent=2))

    t0 = time.time()
    r = httpx.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": "gemma3:27b",
            "messages": [{"role": "user", "content": "Reply with exactly: LOCAL_OK"}],
            "stream": False,
            "keep_alive": -1,
            "options": {"num_predict": 32},
        },
        timeout=600.0,
    )
    dt = time.time() - t0
    reply = ""
    if r.status_code == 200:
        reply = (r.json().get("message") or {}).get("content", "") or ""
    print(f"direct_ollama: status={r.status_code} sec={dt:.1f} reply={reply.strip()!r}")

    # CSR builds call _REAL_JSON on routed gateways, not the patched LLMGateway.json
    # (text-only gateway().json is intentionally a no-op in pip_bridge).
    from pip_bridge import _REAL_JSON, _text_gateway

    gw = _text_gateway("gemma3:27b")
    t1 = time.time()
    res = await _REAL_JSON(
        gw,
        system="Reply with one JSON object only, no markdown.",
        prompt='Return exactly: {"csr_test": true}',
        max_tokens=128,
    )
    dt2 = time.time() - t1
    data = getattr(res, "data", None)
    text = (getattr(res, "text", "") or "")[:120]
    print(f"gateway_json: sec={dt2:.1f} data={data!r} text={text!r}")

    passed = r.status_code == 200 and "LOCAL_OK" in reply.upper()
    passed = passed and (data is not None or "ok" in text.lower())
    print("RESULT:", "PASS" if passed else "PARTIAL/FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))