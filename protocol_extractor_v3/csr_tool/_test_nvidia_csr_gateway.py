"""CSR pip_bridge smoke test via CSR_LLM_PROVIDER=nvidia."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

os.environ["CSR_LLM_PROVIDER"] = "nvidia"
os.environ["CSR_LLM_ROUTING"] = "hosted"
os.environ["NVIDIA_MODEL"] = os.getenv("NVIDIA_MODEL", "google/gemma-4-31b-it").strip()
if not os.getenv("NVIDIA_API_KEY"):
    print("FAIL: NVIDIA_API_KEY missing")
    raise SystemExit(1)


async def main() -> int:
    import pip_bridge  # noqa: F401 — sets routing
    from pip_bridge import _REAL_JSON, _text_gateway, population_llm_status, provider_info

    print("CSR_LLM_ROUTE_STATUS:", os.environ.get("CSR_LLM_ROUTE_STATUS"))
    print("OLLAMA_BASE_URL:", os.environ.get("OLLAMA_BASE_URL"))
    print("OLLAMA_MODEL:", os.environ.get("OLLAMA_MODEL"))
    ok, detail = population_llm_status()
    print("population_llm_status:", ok, "—", detail)
    print("provider_info:", json.dumps(provider_info(), indent=2))

    model = os.environ["OLLAMA_MODEL"]
    gw = _text_gateway(model)
    t0 = time.time()
    res = await _REAL_JSON(
        gw,
        system="Reply with one JSON object only.",
        prompt='Return exactly: {"csr_test": true}',
        max_tokens=128,
    )
    dt = time.time() - t0
    print(f"gateway_json: sec={dt:.1f} data={getattr(res, 'data', None)!r} text={(getattr(res, 'text', '') or '')[:120]!r}")
    passed = getattr(res, "data", None) is not None
    print("RESULT:", "PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))